"""Bounded live HTTP/WebSocket probes against the dedicated loopback lab only."""

import argparse
import asyncio
import base64
import gzip
import hashlib
import json
import secrets
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit

import httpx
import websockets

PASSWORD = "SyntheticCinemaPassword!42"
SENSITIVE = {
    "password",
    "password1",
    "password2",
    "old_password",
    "new_password1",
    "new_password2",
    "refresh",
    "ephemeral_token",
}


def redact(value):
    if isinstance(value, dict):
        return {
            key: "<redacted>" if key in SENSITIVE else redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


class Probe:
    def __init__(self, base, output):
        self.base = base
        self.output = output
        self.records = []
        self.checks = []
        self.clients = []

    def client(self):
        client = httpx.Client(base_url=self.base, timeout=30, trust_env=False)
        self.clients.append(client)
        return client

    def request(
        self, actor, client, method, path, *, body=None, headers=None, csrf=True
    ):
        headers = dict(headers or {})
        if csrf and method not in ("GET", "HEAD", "OPTIONS"):
            token = client.cookies.get("csrftoken")
            if token:
                headers.setdefault("X-CSRFToken", token)
        sent_cookie_names = sorted(client.cookies.keys())
        response = client.request(method, path, json=body, headers=headers)
        try:
            data = response.json()
        except ValueError:
            data = {
                "bytes": len(response.content),
                "sha256": hashlib.sha256(response.content).hexdigest(),
                "preview": response.text[:200]
                if "text/" in response.headers.get("content-type", "")
                else None,
            }
        self.records.append(
            {
                "id": f"LIVE-{len(self.records) + 1:03d}",
                "time": datetime.now(timezone.utc).isoformat(),
                "actor": actor,
                "request": {
                    "method": method,
                    "url": f"{self.base}{path}",
                    "headers": {
                        key: "<redacted>"
                        if key.lower() in ("authorization", "x-csrftoken", "cookie")
                        else value
                        for key, value in response.request.headers.items()
                    },
                    "cookie_names": sent_cookie_names,
                    "json": redact(body),
                },
                "response": {
                    "status": response.status_code,
                    "headers": {
                        key: value
                        for key, value in response.headers.items()
                        if key.lower() != "set-cookie"
                    },
                    "set_cookie_names": sorted(response.cookies.keys()),
                    "body": redact(data),
                },
            }
        )
        return response

    def check(self, name, condition, detail=None):
        self.checks.append(
            {
                "name": name,
                "passed": bool(condition),
                "detail": detail,
                "last_evidence": self.records[-1]["id"],
            }
        )
        print(f"{'PASS' if condition else 'FAIL'} {name}: {detail}", flush=True)

    @staticmethod
    def data(response):
        return response.json().get("data")

    def account(self, role, tag):
        client = self.client()
        self.request(role, client, "GET", "/api/v1/health/live/")
        username = f"lab_{role}_{tag}"
        response = self.request(
            role,
            client,
            "POST",
            "/api/v1/auth/register/",
            body={
                "username": username,
                "email": f"{username}@example.invalid",
                "password1": PASSWORD,
                "password2": PASSWORD,
            },
        )
        if response.status_code != 201:
            raise RuntimeError(f"Registration failed: {response.status_code}")
        response = self.request(
            role,
            client,
            "POST",
            "/api/v1/auth/token/",
            body={
                "username": username,
                "password": PASSWORD,
            },
        )
        if response.status_code != 200 or "access-token" not in response.cookies:
            raise RuntimeError(f"Login failed: {response.status_code}")
        response = self.request(role, client, "GET", "/api/v1/users/me/")
        return client, self.data(response)

    async def send_message(self, client, conversation, marker):
        cookie = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
        async with websockets.connect(
            self.base.replace("http://", "ws://") + f"/ws/chat/{conversation}/",
            origin=self.base,
            proxy=None,
            additional_headers={"Cookie": cookie},
        ) as socket:
            await socket.send(json.dumps({"action": "send", "body": marker}))
            frame = json.loads(await asyncio.wait_for(socket.recv(), timeout=10))
            self.records.append(
                {
                    "id": f"LIVE-{len(self.records) + 1:03d}",
                    "transport": "websocket",
                    "response": frame,
                }
            )
            self.check(
                "owner can send a real WebSocket message",
                frame.get("message", {}).get("body") == marker,
            )

    async def recover_password(self, client, conversation):
        cookie = "; ".join(f"{key}={value}" for key, value in client.cookies.items())
        async with websockets.connect(
            self.base.replace("http://", "ws://") + f"/ws/chat/{conversation}/",
            origin=self.base,
            proxy=None,
            additional_headers={"Cookie": cookie},
        ) as socket:
            response = self.request(
                "owner",
                client,
                "POST",
                "/api/v1/auth/password/change/",
                body={
                    "old_password": PASSWORD,
                    "new_password1": "SyntheticRecoveredCinema!42",
                    "new_password2": "SyntheticRecoveredCinema!42",
                },
            )
            if response.status_code != 200:
                raise RuntimeError(f"Password change failed: {response.status_code}")
            await socket.send(json.dumps({"action": "ping"}))
            try:
                frame = await asyncio.wait_for(socket.recv(), timeout=10)
                code = None
            except websockets.exceptions.ConnectionClosed as exc:
                code = exc.rcvd.code if exc.rcvd else None
                frame = {"close_code": code}
            self.records.append(
                {
                    "id": f"LIVE-{len(self.records) + 1:03d}",
                    "transport": "websocket",
                    "actor": "owner",
                    "response": frame,
                }
            )
            self.check(
                "password recovery revokes a real open socket", code == 4401, code
            )

    def run(self):
        tag = secrets.token_hex(4)
        owner, owner_user = self.account("owner", tag)
        attacker, attacker_user = self.account("attacker", tag)
        outsider, outsider_user = self.account("outsider", tag)
        guest = self.client()
        self.request("guest", guest, "GET", "/api/v1/health/live/")
        schema = self.request("guest", guest, "GET", "/api/v1/schema/?format=json")
        self.check(
            "OpenAPI discovery",
            schema.status_code == 200,
            len(schema.json().get("paths", {})),
        )
        for label, token in (
            (
                "unsigned JWT",
                "eyJhbGciOiJub25lIn0."
                + base64.urlsafe_b64encode(
                    json.dumps(
                        {
                            "user_id": owner_user["id"],
                            "token_type": "access",
                            "exp": 2000000000,
                        }
                    ).encode()
                )
                .decode()
                .rstrip("=")
                + ".",
            ),
            ("corrupt JWT", "invalid.jwt.signature"),
            ("refresh token as access", attacker.cookies.get("refresh-token")),
        ):
            response = self.request(
                "attacker",
                guest,
                "GET",
                "/api/v1/users/me/",
                headers={"Authorization": f"Bearer {token}"},
            )
            self.check(label + " rejected", response.status_code == 401)
        response = self.request(
            "guest",
            guest,
            "POST",
            "/api/v1/auth/token/",
            body={"username": attacker_user["username"], "password": PASSWORD},
            csrf=False,
            headers={"Origin": "http://attacker.invalid"},
        )
        self.check("live login CSRF blocked", response.status_code == 403)
        response = self.request(
            "attacker",
            attacker,
            "POST",
            "/api/v1/auth/token/refresh/",
            body={},
            csrf=False,
        )
        self.check("live refresh CSRF blocked", response.status_code == 403)

        marker = f"OWNER-PRIVATE-{tag}"
        response = self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/watchlist/user/{owner_user['username']}/",
            body={"name": marker, "visibility": "private"},
        )
        private_id = self.data(response)["id"]
        self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/watchlist/{private_id}/items/add/",
            body={"media_id": "990001_movie"},
        )
        response = self.request(
            "owner", owner, "GET", f"/api/v1/watchlist/{private_id}/"
        )
        self.check(
            "owner private list positive control",
            response.status_code == 200 and marker in response.text,
        )
        for method, suffix, body in (
            ("GET", "", None),
            ("PATCH", "", {"name": "stolen"}),
            ("DELETE", "", None),
            ("GET", "items/", None),
            ("GET", "stats/", None),
            ("GET", "search/?q=Security", None),
            ("POST", "items/add/", {"media_id": "990001_movie"}),
        ):
            response = self.request(
                "attacker",
                attacker,
                method,
                f"/api/v1/watchlist/{private_id}/{suffix}",
                body=body,
            )
            self.check(
                f"private watchlist BOLA {method} {suffix}",
                response.status_code in (403, 404) and marker not in response.text,
                response.status_code,
            )

        # Warm per-viewer collection caches, then revoke public visibility.
        response = self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/watchlist/user/{owner_user['username']}/",
            body={"name": f"REVOKED-{tag}", "visibility": "public"},
        )
        public_id = self.data(response)["id"]
        self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/watchlist/{public_id}/items/add/",
            body={"media_id": "990001_movie"},
        )
        collection_paths = (
            f"/api/v1/watchlist/user/{owner_user['username']}/",
            "/api/v1/watchlist/by-media/990001_movie/",
        )
        for path in collection_paths:
            self.request("attacker", attacker, "GET", path)
        self.request(
            "owner",
            owner,
            "PATCH",
            f"/api/v1/watchlist/{public_id}/",
            body={"visibility": "private"},
        )
        for path in collection_paths:
            response = self.request("attacker", attacker, "GET", path)
            self.check(
                "privacy revocation " + path,
                f"REVOKED-{tag}" not in response.text,
                response.status_code,
            )

        # Block before attacker follows; restricted data was never visible to them.
        follower_marker = f"FOLLOWERS-SECRET-{tag}"
        response = self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/watchlist/user/{owner_user['username']}/",
            body={"name": follower_marker, "visibility": "followers_only"},
        )
        followers_id = self.data(response)["id"]
        self.request(
            "owner",
            owner,
            "POST",
            "/api/v1/social/blocks/",
            body={"user_id": attacker_user["id"], "reason": f"PRIVATE-NOTE-{tag}"},
        )
        response = self.request(
            "attacker", attacker, "GET", "/api/v1/social/blocks/blockers/"
        )
        self.check(
            "block author's note is not disclosed to blocked account",
            f"PRIVATE-NOTE-{tag}" not in response.text,
            response.status_code,
        )
        response = self.request(
            "attacker",
            attacker,
            "POST",
            f"/api/v1/social/toggle-follow/{owner_user['id']}/",
            body={},
        )
        self.check(
            "blocked user cannot create follow relationship",
            response.status_code == 403,
            response.status_code,
        )
        response = self.request(
            "attacker", attacker, "GET", f"/api/v1/watchlist/{followers_id}/"
        )
        self.check(
            "blocked account cannot read fresh followers-only content",
            response.status_code in (403, 404) and follower_marker not in response.text,
            response.status_code,
        )

        response = self.request(
            "owner",
            owner,
            "POST",
            "/api/v1/chat/conversations/direct/",
            body={"user_id": outsider_user["id"]},
        )
        conversation = self.data(response)["id"]
        asyncio.run(self.send_message(owner, conversation, f"CHAT-SECRET-{tag}"))
        for role, client, allowed in (
            ("owner", owner, True),
            ("attacker", attacker, False),
        ):
            response = self.request(
                role,
                client,
                "GET",
                f"/api/v1/chat/conversations/{conversation}/messages/",
            )
            self.check(
                f"chat history {role}",
                response.status_code == 200
                if allowed
                else response.status_code in (403, 404),
                response.status_code,
            )

        response = self.request("owner", owner, "POST", "/api/v1/gdpr/", body={})
        export_id = self.data(response)["id"]
        response = self.request(
            "owner", owner, "GET", f"/api/v1/gdpr/{export_id}/download/"
        )
        self.check(
            "owner can download actual generated export",
            response.status_code == 200,
            response.status_code,
        )
        if response.status_code == 200:
            archive = json.loads(gzip.decompress(response.content))
            self.check(
                "export positive control contains own profile",
                owner_user["username"] in json.dumps(archive),
            )
        for method, suffix in (
            ("GET", ""),
            ("GET", "download/"),
            ("POST", "link/"),
            ("DELETE", "revoke/"),
        ):
            response = self.request(
                "attacker", attacker, method, f"/api/v1/gdpr/{export_id}/{suffix}"
            )
            self.check(
                f"export ownership {method} {suffix}",
                response.status_code == 404,
                response.status_code,
            )
        self.request(
            "owner",
            owner,
            "POST",
            f"/api/v1/social/toggle-follow/{outsider_user['id']}/",
            body={},
        )
        response = self.request("outsider", outsider, "GET", "/api/v1/notifications/")
        notifications = self.data(response)
        self.check("notification positive control", bool(notifications))
        if notifications:
            response = self.request(
                "attacker",
                attacker,
                "POST",
                f"/api/v1/notifications/{notifications[0]['id']}/read/",
                body={},
            )
            self.check("notification ownership", response.status_code == 404)
        response = self.request(
            "attacker",
            attacker,
            "GET",
            f"/api/v1/notifications/{outsider_user['username']}/",
        )
        self.check("legacy notification username scoping", response.status_code == 404)

        old_access = owner.cookies.get("access-token")
        old_refresh = owner.cookies.get("refresh-token")
        asyncio.run(self.recover_password(owner, conversation))
        replay = self.client()
        response = self.request(
            "replay",
            replay,
            "GET",
            "/api/v1/users/me/",
            headers={"Authorization": f"Bearer {old_access}"},
        )
        self.check(
            "password recovery revokes old access over HTTP",
            response.status_code == 401,
        )
        self.request("replay", replay, "GET", "/api/v1/health/live/")
        replay.cookies.set("refresh-token", old_refresh)
        response = self.request(
            "replay", replay, "POST", "/api/v1/auth/token/refresh/", body={}
        )
        self.check(
            "password recovery revokes refresh with valid CSRF",
            response.status_code == 401,
        )
        response = self.request(
            "owner",
            owner,
            "POST",
            "/api/v1/auth/token/",
            body={
                "username": owner_user["username"],
                "password": "SyntheticRecoveredCinema!42",
            },
        )
        self.check(
            "fresh login works despite stale browser cookies",
            response.status_code == 200 and "access-token" in response.cookies,
        )

    def save(self):
        self.output.write_text(
            json.dumps(
                {
                    "target": self.base,
                    "checks": self.checks,
                    "records": self.records,
                    "failures": sum(not item["passed"] for item in self.checks),
                },
                indent=2,
            )
        )
        for client in self.clients:
            client.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:18765")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    url = urlsplit(args.base)
    if url.scheme != "http" or url.hostname != "127.0.0.1" or url.path:
        parser.error("Only the dedicated http://127.0.0.1:<lab-port> target is allowed")
    probe = Probe(args.base, args.output)
    try:
        probe.run()
    finally:
        probe.save()
    return int(any(not item["passed"] for item in probe.checks))


if __name__ == "__main__":
    raise SystemExit(main())
