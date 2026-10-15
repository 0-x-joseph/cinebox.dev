from datetime import datetime, timedelta, timezone

import jwt
from django.conf import settings


def mint_internal_ai_token(user_id: int | str, expires_in_seconds: int = 60) -> str:
    """
    Mints a short-lived internal JWT for AI service communication.
    Signed symmetrically with AI_SERVICE_SECRET using HS256.
    """
    now = datetime.now(timezone.utc)
    payload = {
        "user_id": str(user_id),
        "iat": now,
        "exp": now + timedelta(seconds=expires_in_seconds),
    }
    return jwt.encode(payload, settings.AI_SERVICE_SECRET, algorithm="HS256")
