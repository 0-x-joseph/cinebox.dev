"""Credential redaction for logged URLs.

Query parameter values whose names appear in ``SENSITIVE_QUERY_PARAMS`` are replaced
with ``REDACTED`` before a URL is written to a log record.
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
