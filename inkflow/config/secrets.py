"""Secure secret management backed by Google Cloud Secret Manager.

This module guarantees that InkFlow never embeds hardcoded API keys, database
passwords, or publishing tokens in source code. Secrets are loaded at runtime
from Google Cloud Secret Manager in cloud environments and from process
environment variables in local development, wrapped inside ``MaskedSecret`` so
secret material is never accidentally serialized into logs or tracebacks.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any, Protocol


class SecretResolutionError(RuntimeError):
    """Raised when a required secret cannot be resolved from the active backend."""


class _SecretManagerClientProtocol(Protocol):
    """Minimal protocol matching ``google.cloud.secretmanager.SecretManagerServiceClient``."""

    def access_secret_version(self, *, request: dict[str, str]) -> Any: ...


@dataclass(frozen=True)
class MaskedSecret:
    """Immutable wrapper that prevents accidental secret exposure in logs or reprs."""

    name: str
    _value: str

    def get_secret_value(self) -> str:
        """Return the underlying secret string explicitly at the point of use."""
        return self._value

    def __repr__(self) -> str:
        return f"MaskedSecret(name={self.name!r}, value='***REDACTED***')"

    def __str__(self) -> str:
        return "***REDACTED***"


class SecretManagerProvider:
    """Resolves runtime secrets from Google Cloud Secret Manager or environment variables.

    Args:
        project_id: Google Cloud project ID hosting Secret Manager resources.
        backend: Secret backend mode (``"gcp_secret_manager"`` or ``"env"``).
        client: Optional pre-initialized Secret Manager client (useful for tests).
    """

    def __init__(
        self,
        *,
        project_id: str | None = None,
        backend: str = "env",
        client: _SecretManagerClientProtocol | None = None,
    ) -> None:
        self._project_id = project_id or os.getenv("GOOGLE_CLOUD_PROJECT")
        self._backend = backend.lower().strip()
        self._client = client
        self._cache: dict[str, MaskedSecret] = {}

    @property
    def backend(self) -> str:
        """Return the configured secret backend identifier."""
        return self._backend

    def _get_gcp_client(self) -> _SecretManagerClientProtocol:
        if self._client is None:
            from google.cloud import secretmanager  # type: ignore[import-untyped]

            self._client = secretmanager.SecretManagerServiceClient()
        return self._client

    def build_resource_name(self, secret_id: str, version: str = "latest") -> str:
        """Build a canonical Google Cloud Secret Manager version resource path."""
        if not self._project_id:
            raise SecretResolutionError(
                "GOOGLE_CLOUD_PROJECT must be set to access Google Cloud Secret Manager."
            )
        return f"projects/{self._project_id}/secrets/{secret_id}/versions/{version}"

    def get_secret(
        self,
        *,
        secret_id: str,
        env_var: str,
        version: str = "latest",
        required: bool = False,
        default: str | None = None,
    ) -> MaskedSecret | None:
        """Fetch and cache a secret from Secret Manager or environment variables.

        Args:
            secret_id: Secret identifier in Google Cloud Secret Manager.
            env_var: Fallback environment variable name for local development.
            version: Secret version identifier (defaults to ``"latest"``).
            required: If ``True``, raises ``SecretResolutionError`` when missing.
            default: Optional non-sensitive fallback string for local dev only.

        Returns:
            A ``MaskedSecret`` instance if resolved, otherwise ``None``.
        """
        cache_key = f"{self._backend}:{secret_id}:{version}:{env_var}"
        if cache_key in self._cache:
            return self._cache[cache_key]

        raw_value: str | None = None
        if self._backend == "gcp_secret_manager":
            resource_name = self.build_resource_name(secret_id, version=version)
            try:
                client = self._get_gcp_client()
                response = client.access_secret_version(request={"name": resource_name})
                raw_value = response.payload.data.decode("utf-8").strip()
            except Exception as exc:
                if required:
                    raise SecretResolutionError(
                        f"Failed to resolve secret '{secret_id}' from Secret Manager "
                        f"({resource_name}): {exc}"
                    ) from exc
                # Fall back to environment injection if Secret Manager is unavailable locally
                raw_value = os.getenv(env_var)
        else:
            raw_value = os.getenv(env_var)

        if not raw_value:
            raw_value = default

        if not raw_value:
            if required:
                raise SecretResolutionError(
                    f"Required secret '{secret_id}' (env var '{env_var}') is not configured. "
                    "Configure it via Google Cloud Secret Manager or a local .env file."
                )
            return None

        wrapped = MaskedSecret(name=secret_id, _value=raw_value)
        self._cache[cache_key] = wrapped
        return wrapped

    def clear_cache(self) -> None:
        """Evict cached secrets to support rotation without restarting the process."""
        self._cache.clear()
