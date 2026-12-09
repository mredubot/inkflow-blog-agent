"""Active PII and secret redaction for logging and persistent memory pipelines.

Uses **Google Cloud Sensitive Data Protection (Cloud DLP API)** when enabled and
configured with a GCP project, combined with a fast, deterministic local regex +
Luhn redactor so that sensitive entities are guaranteed to be scrubbed even in
offline development or if the Cloud DLP API is unreachable.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

# Ordered from most specific secret tokens to general PII patterns
_SECRET_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("API_KEY", re.compile(r"\bAIza[0-9A-Za-z\-_]{20,}\b")),
    ("API_KEY", re.compile(r"\b(?:sk|pk|ghp|gho|xoxb)-[0-9A-Za-z_\-]{16,}\b")),
    ("BEARER_TOKEN", re.compile(r"(?i)\bBearer\s+[A-Za-z0-9\-._~+/]+=*")),
    (
        "PRIVATE_KEY",
        re.compile(
            r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"
        ),
    ),
)

_PII_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    (
        "EMAIL_ADDRESS",
        re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b"),
    ),
    (
        "US_SOCIAL_SECURITY_NUMBER",
        re.compile(r"\b(?!000|666|9\d{2})\d{3}[-\s](?!00)\d{2}[-\s](?!0000)\d{4}\b"),
    ),
    (
        "PHONE_NUMBER",
        re.compile(r"(?<!\w)(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]\d{3}[-.\s]\d{4}(?!\w)"),
    ),
    (
        "IP_ADDRESS",
        re.compile(
            r"\b(?:(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\.){3}"
            r"(?:25[0-5]|2[0-4]\d|1\d\d|[1-9]?\d)\b"
        ),
    ),
)

_CARD_CANDIDATE_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")

_SENSITIVE_KEY_SUBSTRINGS = (
    "api_key",
    "apikey",
    "secret",
    "password",
    "passwd",
    "token",
    "authorization",
    "credential",
    "private_key",
)

_CLOUD_DLP_INFO_TYPES = (
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "US_SOCIAL_SECURITY_NUMBER",
    "CREDIT_CARD_NUMBER",
    "IP_ADDRESS",
    "PERSON_NAME",
)


def _passes_luhn(digits: str) -> bool:
    """Verify Luhn checksum to avoid false positives on benign numeric IDs."""
    if not digits.isdigit() or not (13 <= len(digits) <= 19):
        return False
    total = 0
    reverse_digits = digits[::-1]
    for idx, ch in enumerate(reverse_digits):
        val = int(ch)
        if idx % 2 == 1:
            val *= 2
            if val > 9:
                val -= 9
        total += val
    return total % 10 == 0


@dataclass(frozen=True)
class RedactionResult:
    """Result of scrubbing a string, including entity counts for audit logging."""

    redacted_text: str
    redaction_count: int = 0
    entity_types: list[str] = field(default_factory=list)
    used_cloud_dlp: bool = False


class PIIRedactor:
    """Scrubs PII and credentials before text reaches logs, traces, or memory stores.

    Args:
        project_id: Optional GCP project ID used for Cloud DLP ``deidentify_content``.
        enable_cloud_dlp: Enables Google Cloud DLP API calls when ``project_id`` is set.
        dlp_client: Optional injected Cloud DLP client for unit testing.
    """

    def __init__(
        self,
        *,
        project_id: str | None = None,
        enable_cloud_dlp: bool = False,
        dlp_client: Any | None = None,
    ) -> None:
        self._project_id = project_id
        self._enable_cloud_dlp = enable_cloud_dlp
        self._dlp_client = dlp_client

    def _get_dlp_client(self) -> Any | None:
        if not self._enable_cloud_dlp or not self._project_id:
            return None
        if self._dlp_client is None:
            try:
                from google.cloud import dlp_v2  # type: ignore[import-untyped]

                self._dlp_client = dlp_v2.DlpServiceClient()
            except Exception:
                return None
        return self._dlp_client

    def _redact_with_cloud_dlp(self, text: str) -> tuple[str, bool]:
        client = self._get_dlp_client()
        if client is None or not self._project_id:
            return text, False

        parent = f"projects/{self._project_id}/locations/global"
        inspect_config = {
            "info_types": [{"name": info_type} for info_type in _CLOUD_DLP_INFO_TYPES],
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
        try:
            response = client.deidentify_content(
                request={
                    "parent": parent,
                    "inspect_config": inspect_config,
                    "deidentify_config": deidentify_config,
                    "item": {"value": text},
                }
            )
            return str(response.item.value), True
        except Exception:
            # Fail safe: fall back immediately to deterministic local scrubbing
            return text, False

    def redact_text(self, text: str) -> RedactionResult:
        """Scrub PII and secrets from a text string."""
        if not text:
            return RedactionResult(redacted_text=text)

        working_text, used_cloud_dlp = self._redact_with_cloud_dlp(text)
        total_redactions = 0
        found_types: set[str] = set()

        if used_cloud_dlp and working_text != text:
            found_types.add("CLOUD_DLP_DEIDENTIFIED")
            total_redactions += 1

        # Always run deterministic local scrubbing as defense-in-depth
        for label, pattern in (*_SECRET_PATTERNS, *_PII_PATTERNS):
            working_text, count = pattern.subn(f"[REDACTED_{label}]", working_text)
            if count > 0:
                total_redactions += count
                found_types.add(label)

        def _replace_card(match: re.Match[str]) -> str:
            nonlocal total_redactions
            digits = re.sub(r"\D", "", match.group(0))
            if _passes_luhn(digits):
                total_redactions += 1
                found_types.add("CREDIT_CARD_NUMBER")
                return "[REDACTED_CREDIT_CARD_NUMBER]"
            return match.group(0)

        working_text = _CARD_CANDIDATE_RE.sub(_replace_card, working_text)

        return RedactionResult(
            redacted_text=working_text,
            redaction_count=total_redactions,
            entity_types=sorted(found_types),
            used_cloud_dlp=used_cloud_dlp,
        )

    def redact_mapping(self, payload: Any) -> Any:
        """Recursively scrub sensitive keys and PII strings inside dicts/lists/tuples."""
        if isinstance(payload, str):
            return self.redact_text(payload).redacted_text
        if isinstance(payload, dict):
            sanitized: dict[str, Any] = {}
            for key, value in payload.items():
                key_str = str(key)
                lower_key = key_str.lower()
                if any(marker in lower_key for marker in _SENSITIVE_KEY_SUBSTRINGS):
                    sanitized[key_str] = "[REDACTED_SECRET]"
                else:
                    sanitized[key_str] = self.redact_mapping(value)
            return sanitized
        if isinstance(payload, list):
            return [self.redact_mapping(item) for item in payload]
        if isinstance(payload, tuple):
            return tuple(self.redact_mapping(item) for item in payload)
        return payload


@lru_cache(maxsize=1)
def get_pii_redactor() -> PIIRedactor:
    """Return the shared process-wide ``PIIRedactor`` configured from settings."""
    from inkflow.config.settings import get_settings

    settings = get_settings()
    return PIIRedactor(
        project_id=settings.google_cloud_project,
        enable_cloud_dlp=settings.enable_cloud_dlp,
    )
