import asyncio
import logging

from apps.ai_gateway.client import AIClient
from apps.ai_gateway.exceptions import AIGatewayError

logger = logging.getLogger("trans")


class _ChatStream:
    def __init__(self, client, response, user_id):
        self.client = client
        self.response = response
        self.user_id = str(user_id)
        self.closed = False

    def __iter__(self):
        try:
            yield from self.response.iter_bytes()
        except Exception as exc:
            logger.error(
                "AI chat relay stream failed",
                extra={"user.id": self.user_id, "error.type": type(exc).__name__},
            )
        finally:
            self.close()

    def close(self):
        if self.closed:
            return
        self.closed = True
        for resource in (self.response, self.client):
            try:
                resource.close()
            except Exception as exc:
                logger.error(
                    "AI chat relay cleanup failed",
                    extra={"user.id": self.user_id, "error.type": type(exc).__name__},
                )


class _AsyncChatStream:
    def __init__(self, client, response, user_id):
        self.client = client
        self.response = response
        self.user_id = str(user_id)
        self.loop = asyncio.get_running_loop()
        self.closed = False
        self._close_task = None

    async def __aiter__(self):
        try:
            async for chunk in self.response.aiter_bytes():
                yield chunk
        except Exception as exc:
            logger.error(
                "AI chat relay stream failed",
                extra={"user.id": self.user_id, "error.type": type(exc).__name__},
            )
        finally:
            await self.aclose()

    async def aclose(self):
        if self._close_task is None:
            self._close_task = self.loop.create_task(self._close())
        await asyncio.shield(self._close_task)

    async def _close(self):
        for resource in (self.response, self.client):
            try:
                await resource.aclose()
            except Exception as exc:
                logger.error(
                    "AI chat relay cleanup failed",
                    extra={"user.id": self.user_id, "error.type": type(exc).__name__},
                )
        self.closed = True

    def close(self):
        if self.closed or not self.loop.is_running():
            return
        try:
            current_loop = asyncio.get_running_loop()
        except RuntimeError:
            current_loop = None
        if current_loop is self.loop:
            self.loop.create_task(self.aclose())
        else:
            asyncio.run_coroutine_threadsafe(self.aclose(), self.loop).result(
                timeout=10
            )


class AIChatService:
    @classmethod
    def check_response(cls, response):
        if response.status_code == 429:
            retry_after = response.headers.get("retry-after")
            headers = {"Retry-After": retry_after} if retry_after else {}
            raise AIGatewayError("AI service rate limit exceeded.", 429, headers)
        response.raise_for_status()
        if (
            response.headers.get("content-type", "").split(";")[0].strip().lower()
            != "text/event-stream"
        ):
            raise AIGatewayError()

    @classmethod
    def open(cls, user_id, payload):
        stream = None
        try:
            client, response = AIClient().open_chat(user_id, payload)
            stream = _ChatStream(client, response, user_id)
            cls.check_response(response)
            return stream
        except Exception as exc:
            if stream is not None:
                stream.close()
            cls._unavailable(user_id, exc)

    @classmethod
    async def aopen(cls, user_id, payload):
        stream = None
        try:
            client, response = await AIClient().aopen_chat(user_id, payload)
            stream = _AsyncChatStream(client, response, user_id)
            cls.check_response(response)
            return stream
        except BaseException as exc:
            if stream is not None:
                await stream.aclose()
            if not isinstance(exc, Exception):
                raise
            cls._unavailable(user_id, exc)

    @classmethod
    def _unavailable(cls, user_id, exc):
        if isinstance(exc, AIGatewayError):
            raise exc
        logger.error(
            "AI chat relay could not reach the AI service",
            extra={"user.id": str(user_id), "error.type": type(exc).__name__},
        )
        raise AIGatewayError() from exc
