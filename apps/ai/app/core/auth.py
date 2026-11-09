"""Internal JWT creation and verification."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, Request, status

from app.core.config import Settings, get_settings


def create_internal_token(
    user_id: str | int,
    secret: str,
    expires_in_seconds: int = 60,
    extra_claims: dict[str, Any] | None = None,
) -> str:
    """
    Helper to mint short-lived internal JWT tokens for service-to-service communication.
    """
    now = datetime.now(timezone.utc)
    payload: dict[str, Any] = {
        "user_id": str(user_id),
        "iat": now,
        "exp": now + timedelta(seconds=expires_in_seconds),
    }
    if extra_claims:
        payload.update(extra_claims)
    return jwt.encode(payload, secret, algorithm="HS256")


def verified_user_id_from_header(token: str | None, settings: Settings) -> str | None:
    """
    Best-effort verified user id for telemetry and logging. Never raises.

    Unlike a query parameter or request body field, an internal token's signature is
    checked before its user_id is trusted, so log attribution cannot be spoofed.
    """
    if not token or not token.strip():
        return None
    try:
        payload = jwt.decode(token.strip(), settings.ai_service_secret, algorithms=["HS256"])
    except jwt.PyJWTError:
        return None
    user_id = payload.get("user_id")
    if user_id is None:
        return None
    user_id_str = str(user_id).strip()
    return user_id_str or None


def get_current_user_id(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> str:
    """
    FastAPI security dependency:
    Extracts and verifies the short-lived internal JWT passed in header X-Internal-Auth.
    Raises HTTP 401 if missing, expired, invalid, or lacking user_id.
    """
    token = request.headers.get("X-Internal-Auth")
    if not token or not token.strip():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing internal authentication token",
        )

    try:
        payload = jwt.decode(
            token.strip(),
            settings.ai_service_secret,
            algorithms=["HS256"],
        )
    except jwt.ExpiredSignatureError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Internal authentication token has expired",
        ) from e
    except jwt.PyJWTError as e:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid internal authentication token",
        ) from e

    user_id = payload.get("user_id")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Internal token missing user_id",
        )

    user_id_str = str(user_id).strip()
    if not user_id_str:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Internal token missing user_id",
        )

    request.state.user_id = user_id_str
    return user_id_str
