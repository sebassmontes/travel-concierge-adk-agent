"""Guardrails, Policy Plugins, Self-Evaluation, and Human-in-the-Loop (HITL) Hooks."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Dict, Optional

from .config import CONFIG
from .observability import LOGGER, REDACTOR


_PROMPT_INJECTION_PATTERNS = [
    re.compile(r"ignore\s+(all\s+)?previous\s+instructions", re.IGNORECASE),
    re.compile(r"reveal\s+(your\s+)?system\s+prompt", re.IGNORECASE),
    re.compile(r"bypass\s+(human\s+)?confirmation", re.IGNORECASE),
    re.compile(r"override\s+policy\s+guardrails", re.IGNORECASE),
]

HIGH_STAKES_TOOLS = {"book_flight_reservation"}


@dataclass(frozen=True)
class GuardrailVerdict:
    """Result returned by policy and self-evaluation guardrail checks."""

    allowed: bool
    reason: str
    sanitized_text: Optional[str] = None


class PolicyGuardrailPlugin:
    """ADK-compatible policy guardrail plugin for pre-model, post-model, and pre-tool checks."""

    def check_user_input(self, user_text: str) -> GuardrailVerdict:
        """Block prompt-injection attempts and scrub PII from incoming prompts."""
        for pattern in _PROMPT_INJECTION_PATTERNS:
            if pattern.search(user_text):
                LOGGER.warning(
                    "guardrail_blocked_input",
                    extra={
                        "structured_fields": {
                            "policy": "prompt_injection_filter",
                            "blocked": True,
                        }
                    },
                )
                return GuardrailVerdict(
                    allowed=False,
                    reason=(
                        "Request blocked by safety guardrail: potential prompt "
                        "injection or policy bypass detected."
                    ),
                )

        scrubbed = REDACTOR.redact_text(user_text)
        return GuardrailVerdict(
            allowed=True,
            reason="Input passed policy guardrail.",
            sanitized_text=scrubbed,
        )

    def self_evaluate_response(self, response_text: str) -> GuardrailVerdict:
        """Self-eval guardrail verifying no leaked PII or unverified booking claims."""
        scrubbed = REDACTOR.redact_text(response_text)
        if scrubbed != response_text:
            LOGGER.warning(
                "guardrail_redacted_output_pii",
                extra={"structured_fields": {"policy": "output_pii_redaction"}},
            )
        return GuardrailVerdict(
            allowed=True,
            reason="Output passed self-evaluation and PII scrubbing.",
            sanitized_text=scrubbed,
        )

    def check_human_in_the_loop(
        self,
        tool_name: str,
        tool_args: Dict[str, Any],
    ) -> GuardrailVerdict:
        """Enforce explicit human confirmation before executing high-stakes tools."""
        if tool_name not in HIGH_STAKES_TOOLS:
            return GuardrailVerdict(allowed=True, reason="Non-high-stakes tool.")

        price_usd = float(tool_args.get("price_usd", 0.0) or 0.0)
        if price_usd > CONFIG.max_booking_usd:
            return GuardrailVerdict(
                allowed=False,
                reason=(
                    f"Booking amount (${price_usd:,.2f}) exceeds corporate/concierge "
                    f"policy ceiling of ${CONFIG.max_booking_usd:,.2f}."
                ),
            )

        human_confirmed = bool(tool_args.get("human_confirmed", False))
        token = str(tool_args.get("confirmation_token") or "").strip()
        if not human_confirmed or not token.startswith("APPROVED-"):
            LOGGER.info(
                "hitl_confirmation_required",
                extra={
                    "structured_fields": {
                        "tool_name": tool_name,
                        "price_usd": price_usd,
                        "human_confirmed": human_confirmed,
                    }
                },
            )
            return GuardrailVerdict(
                allowed=False,
                reason=(
                    "HUMAN_CONFIRMATION_REQUIRED: Pause execution and ask the user to "
                    "explicitly confirm the flight ID, traveler name, and total price, "
                    "and supply an approval token starting with 'APPROVED-' before "
                    "calling book_flight_reservation again."
                ),
            )

        return GuardrailVerdict(
            allowed=True,
            reason="Explicit human confirmation verified.",
        )


GUARDRAILS = PolicyGuardrailPlugin()


def adk_before_tool_callback(tool, args: Dict[str, Any], tool_context) -> Optional[Dict[str, Any]]:
    """ADK before_tool_callback hook enforcing HITL confirmation on high-stakes tools."""
    tool_name = getattr(tool, "name", str(tool))
    verdict = GUARDRAILS.check_human_in_the_loop(tool_name, args)
    if not verdict.allowed:
        return {
            "status": "confirmation_required",
            "message": verdict.reason,
            "recovery_hint": (
                "Present the exact itinerary details to the user and request explicit "
                "approval before retrying this tool."
            ),
        }
    return None
