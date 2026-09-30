import httpx
from django.conf import settings

from apps.ai_gateway.token import mint_internal_ai_token


def _headers(user_id):
    return {
        "X-Internal-Auth": mint_internal_ai_token(user_id),
        "Content-Type": "application/json",
    }


def forward_interaction(user_id, *, action, tmdb_id, content_type, rating_value=None):
    """POST a single live interaction to /ai/interactions."""
    payload = {
        "tmdb_id": int(tmdb_id),
        "content_type": content_type,
        "action": action,
        "rating_value": rating_value,
    }
    with httpx.Client(timeout=10.0) as client:
        resp = client.post(
            f"{settings.AI_SERVICE_URL}/ai/interactions",
            json=payload,
            headers=_headers(user_id),
        )
        resp.raise_for_status()
        return resp.json()


def bulk_forward_interactions(user_id, interactions):
    """
    POST one user's interactions to /ai/data/import?format=json.

    The AI endpoint overrides every record's user_id with the token's user_id,
    so a batch must belong to a single user (mint a per-user token).
    """
    payload = {
        "user_id": str(user_id),
        "interactions": interactions,
        "conversations": [],
    }
    with httpx.Client(timeout=30.0) as client:
        resp = client.post(
            f"{settings.AI_SERVICE_URL}/ai/data/import?format=json",
            json=payload,
            headers=_headers(user_id),
        )
        resp.raise_for_status()
        return resp.json()
