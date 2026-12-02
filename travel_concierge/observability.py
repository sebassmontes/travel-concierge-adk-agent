"""Observability: Structured JSON Logging, Intent vs. Outcome, OpenTelemetry & PII Redaction."""

from __future__ import annotations

import json
import logging
import re
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, Iterator, Optional

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

from .config import CONFIG

try:
    from google.cloud import dlp_v2
except ImportError:  # pragma: no cover
    dlp_v2 = None


# Regex patterns for deterministic local PII scrubbing before logging or storage.
_PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "[REDACTED_EMAIL]"),
    (re.compile(r"\b(?:\+?1[-.\s]?)?(?:\(?\d{3}\)?[-.\s]?)\d{3}[-.\s]?\d{4}\b"), "[REDACTED_PHONE]"),
    (re.compile(r"\b\d{3}-\d{2}-\d{4}\b"), "[REDACTED_SSN]"),
    (re.compile(r"\b(?:\d[ -]*?){13,16}\b"), "[REDACTED_CARD]"),
    (re.compile(r"\b[A-Z]{1,2}\d{6,9}\b"), "[REDACTED_PASSPORT]"),
]


class PIIRedactor:
    """Scrubs sensitive PII prior to logging or persisting memory.

    Uses Google Cloud DLP when enabled and configured, and always applies
    local deterministic regex redaction as a defense-in-depth layer.
    """

    def __init__(self, use_cloud_dlp: bool = CONFIG.enable_cloud_dlp) -> None:
        self.use_cloud_dlp = use_cloud_dlp and bool(CONFIG.project_id) and dlp_v2 is not None
        self._dlp_client = None

    def redact_text(self, text: str) -> str:
        """Redact emails, phone numbers, SSNs, card numbers, and passport IDs."""
        if not text:
            return text

        sanitized = text
        if self.use_cloud_dlp:
            try:
                if self._dlp_client is None:
                    self._dlp_client = dlp_v2.DlpServiceClient()
                parent = f"projects/{CONFIG.project_id}/locations/global"
                inspect_config = {
                    "info_types": [
                        {"name": "EMAIL_ADDRESS"},
                        {"name": "PHONE_NUMBER"},
                        {"name": "CREDIT_CARD_NUMBER"},
                        {"name": "US_SOCIAL_SECURITY_NUMBER"},
                        {"name": "PASSPORT"},
                    ]
                }
                deidentify_config = {
                    "info_type_transformations": {
                        "transformations": [
                            {
                                "primitive_transformation": {
                                    "replace_with_info_type_config": {}
                                }
                            }
                        ]
                    }
                }
                response = self._dlp_client.deidentify_content(
                    request={
                        "parent": parent,
                        "inspect_config": inspect_config,
                        "deidentify_config": deidentify_config,
                        "item": {"value": sanitized},
                    }
                )
                sanitized = response.item.value
            except Exception:
                # Always fall back to deterministic local redaction.
                pass

        for pattern, replacement in _PII_PATTERNS:
            sanitized = pattern.sub(replacement, sanitized)
        return sanitized

    def redact_payload(self, payload: Any) -> Any:
        """Recursively redact PII across dicts, lists, and strings."""
        if isinstance(payload, str):
            return self.redact_text(payload)
        if isinstance(payload, dict):
            return {k: self.redact_payload(v) for k, v in payload.items()}
        if isinstance(payload, list):
            return [self.redact_payload(item) for item in payload]
        return payload


REDACTOR = PIIRedactor()


class StructuredJsonFormatter(logging.Formatter):
    """Emits structured JSON logs with trace correlation and PII scrubbing."""

    def format(self, record: logging.LogRecord) -> str:
        span = trace.get_current_span()
        span_ctx = span.get_span_context() if span else None
        trace_id = (
            format(span_ctx.trace_id, "032x")
            if span_ctx and span_ctx.is_valid
            else None
        )
        span_id = (
            format(span_ctx.span_id, "016x")
            if span_ctx and span_ctx.is_valid
            else None
        )

        entry: Dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": REDACTOR.redact_text(record.getMessage()),
            "trace_id": trace_id,
            "span_id": span_id,
        }
        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, dict):
            entry["fields"] = REDACTOR.redact_payload(extra_fields)

        return json.dumps(entry, default=str)


def get_logger(name: str = "travel_concierge") -> logging.Logger:
    """Return a structured JSON logger with PII scrubbing enabled."""
    logger = logging.getLogger(name)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        logger.propagate = False
    return logger


def init_tracing(service_name: str = "travel-concierge-adk-agent") -> trace.Tracer:
    """Configure OpenTelemetry distributed tracing for agent spans."""
    if not isinstance(trace.get_tracer_provider(), TracerProvider):
        provider = TracerProvider(
            resource=Resource.create({"service.name": service_name})
        )
        # Console exporter is safe for local/CI runs; swap for Cloud Trace in prod.
        provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
        trace.set_tracer_provider(provider)
    return trace.get_tracer(service_name)


LOGGER = get_logger()
TRACER = init_tracing()


def log_agent_intent(
    action: str,
    agent_name: str,
    intended_inputs: Dict[str, Any],
    session_id: Optional[str] = None,
) -> None:
    """Explicitly record the agent's intended action BEFORE execution."""
    LOGGER.info(
        "agent_intent",
        extra={
            "structured_fields": {
                "event_type": "INTENT",
                "agent_name": agent_name,
                "action": action,
                "session_id": session_id,
                "intended_inputs": intended_inputs,
            }
        },
    )


def log_agent_outcome(
    action: str,
    agent_name: str,
    status: str,
    actual_outcome: Dict[str, Any],
    session_id: Optional[str] = None,
) -> None:
    """Explicitly record the agent's actual outcome AFTER execution."""
    LOGGER.info(
        "agent_outcome",
        extra={
            "structured_fields": {
                "event_type": "OUTCOME",
                "agent_name": agent_name,
                "action": action,
                "status": status,
                "session_id": session_id,
                "actual_outcome": actual_outcome,
            }
        },
    )


@contextmanager
def traced_agent_action(
    action: str,
    agent_name: str,
    intended_inputs: Dict[str, Any],
    session_id: Optional[str] = None,
) -> Iterator[trace.Span]:
    """Open an OpenTelemetry span and log Intent before yielding."""
    with TRACER.start_as_current_span(f"{agent_name}.{action}") as span:
        span.set_attribute("agent.name", agent_name)
        span.set_attribute("agent.action", action)
        if session_id:
            span.set_attribute("session.id", session_id)
        log_agent_intent(action, agent_name, intended_inputs, session_id=session_id)
        yield span
