"""Credential redaction for logged URLs.

Mirrors ``project_backend/backend/core/logging.py`` so both services redact the same
parameter names, and a token can never end up in a log line.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import urlencode

# Query parameter names whose values must never reach a log line.
SENSITIVE_QUERY_PARAMS = frozenset(
    {
        "access_token",
        "api_key",
        "code",
        "code_verifier",
        "id_token",
        "key",
        "password",
        "refresh_token",
        "secret",
        "state",
        "token",
    }
)
REDACTED = "REDACTED"


def redact_query_string(query: Any) -> str:
    """Keep repeated query parameters while masking credential values."""
    items = query.lists() if hasattr(query, "lists") else query.items()
    return urlencode(
        [
            (key, REDACTED if key.lower() in SENSITIVE_QUERY_PARAMS else value)
            for key, value in items
        ],
        doseq=True,
    )
