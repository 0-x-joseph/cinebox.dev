import httpx
from django.conf import settings

from apps.ai_gateway.token import mint_internal_ai_token


class AIClient:
    def __init__(self, *, base_url=None):
        self.base_url = (base_url or settings.AI_SERVICE_URL).rstrip("/")

    def headers(self, user_id=None, content_type=None):
        headers = {}
        if user_id is not None:
            headers["X-Internal-Auth"] = mint_internal_ai_token(user_id)
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def request(
        self, method, path, *, user_id=None, content_type=None, params=None, **body
    ):
        with httpx.Client(timeout=30.0) as client:
            return client.request(
                method,
                f"{self.base_url}/ai/{path}",
                params=params,
                headers=self.headers(user_id, content_type),
                **body,
            )

    def forward_interaction(
        self, user_id, *, action, tmdb_id, content_type, rating_value=None
    ):
        payload = {
            "tmdb_id": int(tmdb_id),
            "content_type": content_type,
            "action": action,
            "rating_value": rating_value,
        }
        with httpx.Client(timeout=10.0) as client:
            response = client.post(
                f"{self.base_url}/ai/interactions",
                json=payload,
                headers=self.headers(user_id, "application/json"),
            )
            response.raise_for_status()
            return response.json()

    def bulk_forward_interactions(self, user_id, interactions):
        payload = {
            "user_id": str(user_id),
            "interactions": interactions,
            "conversations": [],
        }
        with httpx.Client(timeout=30.0) as client:
            response = client.post(
                f"{self.base_url}/ai/data/import?format=json",
                json=payload,
                headers=self.headers(user_id, "application/json"),
            )
            response.raise_for_status()
            return response.json()

    def open_chat(self, user_id, payload):
        client = httpx.Client(timeout=60.0)
        try:
            request = client.build_request(
                "POST",
                f"{self.base_url}/ai/chat",
                json=payload,
                headers={
                    **self.headers(user_id, "application/json"),
                    "Accept": "text/event-stream",
                },
            )
            response = client.send(request, stream=True)
            return client, response
        except BaseException:
            client.close()
            raise

    async def aopen_chat(self, user_id, payload):
        client = httpx.AsyncClient(timeout=60.0)
        try:
            request = client.build_request(
                "POST",
                f"{self.base_url}/ai/chat",
                json=payload,
                headers={
                    **self.headers(user_id, "application/json"),
                    "Accept": "text/event-stream",
                },
            )
            response = await client.send(request, stream=True)
            return client, response
        except BaseException:
            await client.aclose()
            raise
