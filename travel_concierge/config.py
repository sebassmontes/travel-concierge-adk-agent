"""Configuration, Strategic Model Routing, and Secure Secret Management."""

from __future__ import annotations

import os
from dataclasses import dataclass
from enum import Enum
from typing import Optional

try:
    from google.cloud import secretmanager
except ImportError:  # pragma: no cover - optional in offline test environments
    secretmanager = None


class TaskComplexity(str, Enum):
    """Task complexity tiers used for strategic model routing."""

    FAST = "fast"          # Search, triage, summarization, formatting
    PLANNING = "planning"  # Multi-constraint itinerary synthesis & reasoning


@dataclass(frozen=True)
class ModelRoutingConfig:
    """Routes tasks to the most cost- and latency-appropriate Gemini model."""

    fast_model: str = os.getenv("FAST_MODEL_NAME", "gemini-2.5-flash")
    planning_model: str = os.getenv("PLANNING_MODEL_NAME", "gemini-2.5-pro")

    def select_model(self, complexity: TaskComplexity) -> str:
        """Select the target model based on task complexity."""
        if complexity == TaskComplexity.PLANNING:
            return self.planning_model
        return self.fast_model


class SecretProvider:
    """Retrieves secrets from Google Cloud Secret Manager with env fallback.

    Never hardcodes API keys or credentials in source code.
    """

    def __init__(self, project_id: Optional[str] = None) -> None:
        self.project_id = project_id or os.getenv("GOOGLE_CLOUD_PROJECT", "")
        self._client = None

    def _get_client(self):
        if self._client is None and secretmanager is not None:
            self._client = secretmanager.SecretManagerServiceClient()
        return self._client

    def get_secret(
        self,
        secret_name: str,
        version: str = "latest",
        env_fallback: Optional[str] = None,
    ) -> str:
        """Fetch a secret payload from Secret Manager or an injected env var.

        Args:
            secret_name: Name of the secret in Google Cloud Secret Manager.
            version: Secret version identifier (default: "latest").
            env_fallback: Optional environment variable name for local dev.

        Returns:
            The secret string value.

        Raises:
            RuntimeError: If the secret cannot be resolved from any secure source.
        """
        if self.project_id and secretmanager is not None:
            try:
                client = self._get_client()
                resource = (
                    f"projects/{self.project_id}/secrets/{secret_name}"
                    f"/versions/{version}"
                )
                response = client.access_secret_version(request={"name": resource})
                return response.payload.data.decode("UTF-8").strip()
            except Exception:
                # Fall through to injected environment variable if running locally.
                pass

        if env_fallback:
            value = os.getenv(env_fallback, "").strip()
            if value:
                return value

        raise RuntimeError(
            f"Secret '{secret_name}' not found in Secret Manager "
            f"(project='{self.project_id}') or environment variable '{env_fallback}'."
        )


@dataclass(frozen=True)
class AppConfig:
    """Top-level runtime configuration for the Travel Concierge agent."""

    project_id: str = os.getenv("GOOGLE_CLOUD_PROJECT", "")
    location: str = os.getenv("GOOGLE_CLOUD_LOCATION", "us-central1")
    enable_cloud_dlp: bool = os.getenv("ENABLE_CLOUD_DLP", "false").lower() == "true"
    enable_firestore_sessions: bool = (
        os.getenv("ENABLE_FIRESTORE_SESSIONS", "false").lower() == "true"
    )
    local_session_db_path: str = os.getenv(
        "LOCAL_SESSION_DB_PATH", "travel_concierge_sessions.db"
    )
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "8"))
    max_history_tokens: int = int(os.getenv("MAX_HISTORY_TOKENS", "4000"))
    max_booking_usd: float = float(os.getenv("MAX_BOOKING_USD", "10000.0"))
    model_routing: ModelRoutingConfig = ModelRoutingConfig()


CONFIG = AppConfig()
