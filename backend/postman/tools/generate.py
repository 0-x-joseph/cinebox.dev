"""Generate a standalone Postman v2.1 collection and an auditable coverage map."""

import json
import re
import uuid
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
PRE = (HERE / "scripts/pre-request.js").read_text()
TEST = (HERE / "scripts/test-response.js").read_text()
ROUTES = json.loads((HERE / "inventory.json").read_text())
FOLDERS = []
COVERAGE = {}


def match(method, path):
    path = path.split("?", 1)[0]
    for route in sorted(ROUTES, key=lambda r: r["path"].count("{")):
        if method not in route["methods"]:
            continue
        pattern = re.escape(route["path"])
        pattern = re.sub(r"\\\{[^{}]+\\\}", "[^/]+", pattern)
        if "{path}" in route["path"] or "{url}" in route["path"]:
            pattern = pattern.replace("[^/]+", ".*")
        if re.fullmatch(pattern, path):
            return method + " " + route["path"]
    return None


def folder(name):
    result = {"name": name, "item": []}
    FOLDERS.append(result)
    return result["item"]


def add(items, name, method, path, status=200, body=None, *, endpoint=None, **spec):
    statuses = status if isinstance(status, list) else [status]
    spec = {"status": statuses, **spec}
    identity = str(uuid.uuid5(uuid.NAMESPACE_URL, f"cinebox:{len(FOLDERS)}:{len(items)}:{name}"))
    metadata = "const spec = " + json.dumps(spec, separators=(",", ":")) + ";\n"
    request = {"method": method, "header": [], "url": "{{base_url}}" + path,
               "description": name}
    if body is not None:
        request["header"].append({"key": "Content-Type", "value": "application/json"})
        request["body"] = {"mode": "raw", "raw": json.dumps(body, indent=2),
                           "options": {"raw": {"language": "json"}}}
    if spec.get("upload"):
        request["body"] = {"mode": "formdata", "formdata": [
            {"key": "file", "type": "file", "src": "fixtures/avatar.png"}]}
    key = endpoint or match(method, path)
    item = {
        "id": identity, "name": name,
        "protocolProfileBehavior": {"disableCookies": True, "followRedirects": False},
        "request": request,
        "event": [
            {"listen": "prerequest", "script": {"type": "text/javascript", "exec": (metadata + PRE).splitlines()}},
            {"listen": "test", "script": {"type": "text/javascript", "exec": (metadata + TEST).splitlines()}},
        ],
    }
    items.append(item)
    if key:
        COVERAGE.setdefault(key, []).append({"id": identity, "name": name,
                                           "kind": spec.get("kind", "workflow"),
                                           "conditional": spec.get("flag") or spec.get("requires", [])})
    return item


def api(path):
    return "/api/v1/" + path


def auth(items, actor, *, password=None):
    add(items, f"{actor}: get CSRF cookie", "GET", api("health/live/"), actor=actor)
    add(items, f"{actor}: password login", "POST", api("auth/token/"), body={
        "username": "{{" + actor + "_username}}",
        "password": password or "{{" + actor + "_password}}",
    }, actor=actor, login=True, requires=[actor + "_username", actor + "_password"])


def workflows():
    items = folder("00 — Bootstrap: real Compose accounts and services")
    add(items, "Start run / validate prepared environment", "GET", api("health/live/"),
        actor="guest", init=True, fixture=True, equals={"data.status": "live"})
    for name in ("", "detailed/", "ready/"):
        add(items, "Health " + (name or "summary"), "GET", api("health/" + name), actor="guest")
    add(items, "OpenAPI JSON", "GET", api("schema/?format=json"), actor="guest",
        envelope=False, nonempty=["paths"])
    for page in ("docs/", "redoc/"):
        add(items, page + " HTML", "GET", api(page), actor="guest", type="html")
    add(items, "Prometheus metrics", "GET", "/metrics", actor="guest", type="text")
    for actor in ("owner", "attacker", "other", "mfa", "reset"):
        auth(items, actor)

    items = folder("01 — Authentication, sessions and email policy")
    add(items, "Current owner profile", "GET", api("users/me/"),
        equals={"data.username": "{{owner_username}}", "data.is_verified": True})
    add(items, "Refresh cookies without exposing tokens", "POST", api("auth/token/refresh/"), body={})
    add(items, "Session bridge: CSRF bootstrap", "GET", api("health/live/"), actor="session_owner")
    add(items, "Exchange real seeded Django session", "POST", api("auth/session/"),
        actor="session_owner", body={}, sessionFixture=True, login=True,
        requires=["owner_session_cookie"])
    add(items, "JWT cookie alone is not a Django session", "POST", api("auth/session/"),
        status=403, body={})
    add(items, "Wrong password rejected", "POST", api("auth/token/"), status=400,
        actor="guest", body={"username": "{{owner_username}}", "password": "not-the-password"})
    add(items, "CSRF refresh denied", "POST", api("auth/token/refresh/"), status=403,
        body={}, csrf=False)
    add(items, "Untrusted login origin denied", "POST", api("auth/token/"), status=403,
        actor="guest", body={}, csrf=False, origin="https://attacker.invalid")
    add(items, "Verify prepared pending address", "POST", api("auth/register/verify-email/"),
        actor="guest", body={"key": "{{email_confirmation_key}}"},
        requires=["email_confirmation_key"], kind="one-time fixture")
    add(items, "Invalid verification key rejected", "POST", api("auth/register/verify-email/"),
        actor="guest", status=404, body={"key": "invalid-postman-key"})
    add(items, "Verification GET is not supported", "GET", api("auth/register/verify-email/"),
        actor="guest", status=405)
    add(items, "Missing resend email rejected", "POST", api("auth/register/resend-email/"),
        actor="guest", status=400, body={})
    add(items, "Missing reset email rejected", "POST", api("auth/password/reset/"),
        actor="guest", status=400, body={})
    add(items, "Invalid reset confirmation rejected", "POST", api("auth/password/reset/confirm/"),
        actor="guest", status=400, body={})
    add(items, "Confirm reset with actual fixture token", "POST", api("auth/password/reset/confirm/"),
        actor="guest", requires=["password_reset_uid", "password_reset_token"],
        body={"uid": "{{password_reset_uid}}", "token": "{{password_reset_token}}",
              "new_password1": "{{reset_password}}", "new_password2": "{{reset_password}}"},
        kind="one-time fixture")
    for path in ("auth/account-confirm-email/", "auth/account/password/reset/",
                 "auth/account/password/reset/key/aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa-invalid/",
                 "auth/social/account/email-verification-sent/"):
        add(items, "Email-link helper " + path, "GET", api(path), actor="guest")
    add(items, "Email confirmation SPA redirect", "GET", api("auth/account-confirm-email/postman-key/"),
        actor="guest", status=302, type="html")
    add(items, "Password reset SPA redirect", "GET", api("auth/password/reset/confirm/postman-uid/postman-token/"),
        actor="guest", status=302, type="html")
    add(items, "Registration rejects forged POST", "POST", api("auth/register/"),
        actor="guest", status=403, csrf=False, body={})
    for path, data in (
        ("auth/register/", {"username": "pm_signup_{{run_tag}}", "email": "{{mail_test_recipient}}",
                            "password1": "{{owner_password}}", "password2": "{{owner_password}}"}),
        ("auth/register/resend-email/", {"email": "{{mail_test_recipient}}"}),
        ("auth/password/reset/", {"email": "{{mail_test_recipient}}"}),
    ):
        add(items, "MAIL: " + path, "POST", api(path), status=201 if "register/" == path[-9:] else 200,
            actor="guest", body=data, flag="enable_mail_tests", requires=["mail_test_recipient"],
            kind="mail integration")

    items = folder("02 — Profiles and actual S3 avatars")
    add(items, "Update own profile", "PATCH", api("users/me/"), body={"display_name": "Postman owner", "bio": "Postman run {{run_tag}}"})
    add(items, "Email and privilege fields remain protected", "PATCH", api("users/me/"),
        body={"email": "{{attacker_email}}", "is_staff": True, "is_superuser": True, "is_verified": True})
    add(items, "Email was not changed", "GET", api("users/me/"), equals={"data.email": "{{owner_email}}"})
    add(items, "Other user's public profile", "GET", api("users/{{owner_username}}/"), actor="attacker",
        equals={"data.username": "{{owner_username}}"})
    add(items, "Avatar upload to configured storage", "POST", api("users/me/avatar/"), upload=True,
        nonempty=["data.avatar"])
    add(items, "Delete own avatar", "DELETE", api("users/me/avatar/"))

    items = folder("03 — TMDB: actual configured integration")
    for path in ("movies/{{movie_tmdb_id}}/", "tv/{{tv_tmdb_id}}/", "search/Inception/",
                 "search/movies/Inception/", "search/tv/Breaking%20Bad/", "discover/movies/?page=1",
                 "discover/tv/?page=1", "trending/", "genres/"):
        capture = {"media_id": "data.id"} if path.startswith("movies/") else {}
        add(items, "TMDB " + path, "GET", api("media/" + path), actor="guest",
            flag="enable_tmdb_tests", capture=capture, kind="TMDB integration")

    items = folder("04 — Watchlist lifecycle and privacy")
    add(items, "Create owner private watchlist", "POST", api("watchlist/user/{{owner_username}}/"),
        status=201, body={"name": "pm_private_{{run_tag}}", "visibility": "private"},
        capture={"watchlist_id": "data.id"})
    add(items, "Create destination watchlist", "POST", api("watchlist/user/{{owner_username}}/"),
        status=201, body={"name": "pm_destination_{{run_tag}}", "visibility": "public"},
        capture={"destination_watchlist_id": "data.id"})
    for path in ("watchlist/mine/", "watchlist/public/", "watchlist/trending/",
                 "watchlist/user/{{owner_username}}/", "watchlist/user/{{owner_username}}/search/?q=pm_"):
        add(items, "Read " + path, "GET", api(path))
    add(items, "Read private list", "GET", api("watchlist/{{watchlist_id}}/"),
        requires=["watchlist_id"], equals={"data.visibility": "private"})
    add(items, "Rename private list", "PATCH", api("watchlist/{{watchlist_id}}/"),
        requires=["watchlist_id"], body={"description": "PRIVATE-MARKER-{{run_tag}}"})
    add(items, "Add real catalog movie", "POST", api("watchlist/{{watchlist_id}}/items/add/"),
        status=201, requires=["watchlist_id", "media_id"], body={"media_id": "{{media_id}}"})
    for suffix in ("items/", "stats/", "search/?q=",):
        add(items, "Read list " + suffix, "GET", api("watchlist/{{watchlist_id}}/" + suffix),
            status=400 if suffix == "search/?q=" else 200, requires=["watchlist_id"])
    add(items, "Search items", "GET", api("watchlist/{{watchlist_id}}/search/?q=a"), requires=["watchlist_id"])
    add(items, "Update viewing status", "PATCH", api("watchlist/{{watchlist_id}}/items/{{media_id}}/status/"),
        requires=["watchlist_id", "media_id"], body={"status": "watching"})
    add(items, "Move to owned destination", "POST", api("watchlist/move/{{media_id}}/"),
        requires=["media_id", "watchlist_id", "destination_watchlist_id"],
        body={"from_watchlist_id": "{{watchlist_id}}", "to_watchlist_id": "{{destination_watchlist_id}}"})
    add(items, "Warm viewer by-media cache", "GET", api("watchlist/by-media/{{media_id}}/"), actor="attacker", requires=["media_id"])
    add(items, "Warm viewer profile-list cache", "GET", api("watchlist/user/{{owner_username}}/"), actor="attacker")
    add(items, "Revoke public destination visibility", "PATCH", api("watchlist/{{destination_watchlist_id}}/"),
        requires=["destination_watchlist_id"], body={"visibility": "private"})
    for path in ("watchlist/by-media/{{media_id}}/", "watchlist/user/{{owner_username}}/"):
        add(items, "Revoked metadata absent: " + path, "GET", api(path), actor="attacker",
            requires=["media_id"], absent=["pm_destination_{{run_tag}}", "PRIVATE-MARKER-{{run_tag}}"])
    for method, suffix, body in (("GET", "", None), ("PATCH", "", {"name": "not-authorized"}),
                                 ("DELETE", "", None), ("GET", "items/", None), ("GET", "stats/", None)):
        add(items, "BOLA blocked " + method + " " + suffix, method, api("watchlist/{{watchlist_id}}/" + suffix),
            status=403, actor="attacker", body=body, requires=["watchlist_id"], absent=["PRIVATE-MARKER-{{run_tag}}"])
    add(items, "Remove moved item", "DELETE", api("watchlist/{{destination_watchlist_id}}/items/{{media_id}}/"),
        status=204, requires=["destination_watchlist_id", "media_id"])
    add(items, "Watchlist toggle state", "GET", api("watchlist/toggle/{{media_id}}/"), requires=["media_id"])
    add(items, "Toggle into chosen watchlist", "POST", api("watchlist/toggle/{{media_id}}/"),
        body={"watchlist_id": "{{watchlist_id}}"}, requires=["media_id", "watchlist_id"])
    add(items, "Toggle out of watchlist", "POST", api("watchlist/toggle/{{media_id}}/"), body={}, requires=["media_id"])
    # Use a different actor: its default survives cleanup and cannot make owner lists undeletable.
    add(items, "Create other actor default candidate", "POST", api("watchlist/user/{{other_username}}/"),
        actor="other", status=201, body={"name": "pm_default_{{run_tag}}"}, capture={"default_watchlist_id": "data.id"})
    add(items, "Set owned default", "POST", api("watchlist/{{default_watchlist_id}}/set-default/"),
        actor="other", body={}, requires=["default_watchlist_id"])

    items = folder("05 — Posts, replies, reactions and ratings")
    add(items, "Create discussion", "POST", api("posts/"), status=201, requires=["media_id"],
        body={"media": "{{media_id}}", "title": "pm_post_{{run_tag}}", "body": "Postman discussion"}, capture={"post_id": "data.id"})
    for path in ("posts/me/", "posts/{{post_id}}/", "posts/{{post_id}}/thread/", "posts/media/{{media_id}}/feed/?sort=new"):
        add(items, "Read " + path, "GET", api(path), requires=["post_id", "media_id"])
    add(items, "Edit own post", "PATCH", api("posts/{{post_id}}/edit/"), requires=["post_id"], body={"body": "Edited Postman body"})
    add(items, "Another user cannot edit", "PATCH", api("posts/{{post_id}}/edit/"), actor="attacker", status=403,
        requires=["post_id"], body={"body": "not permitted"})
    add(items, "Reply", "POST", api("posts/{{post_id}}/reply/"), status=201, actor="attacker",
        requires=["post_id"], body={"body": "Postman reply"}, capture={"reply_id": "data.id"})
    for suffix, body in (("upvote/", {}), ("downvote/", {}), ("vote/", {"value": 1})):
        add(items, "Vote " + suffix, "POST", api("reactions/posts/{{post_id}}/" + suffix),
            status=[200,201], actor="attacker", requires=["post_id"], body=body)
    add(items, "Vote state", "GET", api("reactions/posts/{{post_id}}/vote/state/"), requires=["post_id"])
    add(items, "Remove vote", "DELETE", api("reactions/posts/{{post_id}}/vote/remove/"), actor="attacker", requires=["post_id"])
    add(items, "Like movie", "POST", api("reactions/media/{{media_id}}/"), status=201, requires=["media_id"], body={"kind": "like"})
    add(items, "Reaction state", "GET", api("reactions/media/{{media_id}}/state/"), requires=["media_id"], equals={"data.user_reaction": "like"})
    add(items, "Bulk reactions", "POST", api("reactions/bulk/"), requires=["media_id"], body={"media_ids": ["{{media_id}}"]})
    add(items, "Toggle reaction off", "DELETE", api("reactions/media/{{media_id}}/"), requires=["media_id"], body={"kind": "like"}, equals={"data.user_reaction": None})
    add(items, "Rate movie", "POST", api("preferences/media/{{media_id}}/rate/"), requires=["media_id"], body={"rate": 4.0})
    for path in ("preferences/media/{{media_id}}/my-rate/", "preferences/media/{{media_id}}/stats/",
                 "preferences/ratings/me/", "preferences/ratings/summary/", "preferences/media/top-rated/?min_votes=1"):
        add(items, "Read " + path, "GET", api(path), requires=["media_id"])
    add(items, "Bulk rate", "POST", api("preferences/ratings/bulk/"), requires=["media_id"], body={"items": [{"media": "{{media_id}}", "rate": 4.5}]})
    add(items, "Invalid rating rejected", "POST", api("preferences/media/{{media_id}}/rate/"), status=400,
        requires=["media_id"], body={"rate": 6})
    add(items, "Delete rating", "DELETE", api("preferences/media/{{media_id}}/rate/delete/"), status=204, requires=["media_id"])

    items = folder("06 — Social permissions and notification isolation")
    add(items, "Attacker follows owner", "POST", api("social/toggle-follow/{{owner_id}}/"), actor="attacker", body={}, equals={"data.status": "followed"})
    for path in ("social/followers/{{owner_username}}/", "social/followings/{{attacker_username}}/",
                 "social/followers/{{owner_username}}/count/", "social/following/{{attacker_username}}/count/"):
        add(items, "Read " + path, "GET", api(path))
    add(items, "Read actual notification inbox", "GET", api("notifications/"), capture={"notification_id": "data.0.id"}, nonempty=["data"])
    add(items, "Unread count", "GET", api("notifications/unread-count/"))
    add(items, "Legacy own inbox", "GET", api("notifications/{{owner_username}}/"))
    add(items, "Foreign inbox denied", "GET", api("notifications/{{owner_username}}/"), actor="attacker", status=404)
    add(items, "Foreign notification mutation denied", "POST", api("notifications/{{notification_id}}/read/"),
        actor="attacker", status=404, body={}, requires=["notification_id"])
    add(items, "Mark own notification read", "POST", api("notifications/{{notification_id}}/read/"), body={}, requires=["notification_id"])
    add(items, "Legacy notification read", "POST", api("notifications/toggle-read/"), body={"id": "{{notification_id}}"}, requires=["notification_id"])
    add(items, "Mark all read", "POST", api("notifications/read-all/"), body={})
    add(items, "Create followers-only list", "POST", api("watchlist/user/{{owner_username}}/"), status=201,
        body={"name": "pm_followers_{{run_tag}}", "visibility": "followers_only"}, capture={"followers_watchlist_id": "data.id"})
    add(items, "Authorized follower can read", "GET", api("watchlist/{{followers_watchlist_id}}/"), actor="attacker", requires=["followers_watchlist_id"])
    add(items, "Block and revoke relationship", "POST", api("social/blocks/"), status=201,
        body={"user_id": "{{attacker_id}}", "reason": "PRIVATE-BLOCK-NOTE-{{run_tag}}"})
    add(items, "Block status", "GET", api("social/blocks/{{attacker_id}}/status/"), equals={"data.is_blocked": True})
    add(items, "Read own block notes", "GET", api("social/blocks/list/"), equals={"data.0.reason": "PRIVATE-BLOCK-NOTE-{{run_tag}}"})
    add(items, "Blocked user cannot read note", "GET", api("social/blocks/blockers/"), actor="attacker", absent=["PRIVATE-BLOCK-NOTE-{{run_tag}}"])
    add(items, "Blocked user cannot re-follow", "POST", api("social/toggle-follow/{{owner_id}}/"), actor="attacker", status=403, body={})
    add(items, "Follower access is revoked", "GET", api("watchlist/{{followers_watchlist_id}}/"), actor="attacker", status=403, requires=["followers_watchlist_id"])
    add(items, "Unblock", "DELETE", api("social/blocks/{{attacker_id}}/"), status=204)

    items = folder("07 — Chat HTTP API")
    add(items, "Create actual direct conversation", "POST", api("chat/conversations/direct/"), status=[200,201],
        body={"user_id": "{{other_id}}"}, capture={"conversation_id": "data.id"})
    add(items, "Create group", "POST", api("chat/conversations/group/"), status=201,
        body={"name": "pm_group_{{run_tag}}", "member_ids": ["{{other_id}}"]})
    add(items, "List own conversations", "GET", api("chat/conversations/"))
    add(items, "Read participant history", "GET", api("chat/conversations/{{conversation_id}}/messages/"), requires=["conversation_id"])
    add(items, "Nonparticipant cannot read history", "GET", api("chat/conversations/{{conversation_id}}/messages/"), actor="attacker", status=403, requires=["conversation_id"])
    add(items, "Online presence query", "GET", api("chat/presence/online/?user_ids={{other_id}}"))

    items = folder("08 — GDPR: actual Celery worker and S3 storage")
    add(items, "Request real export", "POST", api("gdpr/"), status=202, body={}, capture={"export_id": "data.id"})
    add(items, "List own export requests", "GET", api("gdpr/"))
    add(items, "Wait for worker-generated archive", "GET", api("gdpr/{{export_id}}/"), requires=["export_id"], pollExport=True)
    add(items, "Download actual private S3 export", "GET", api("gdpr/{{export_id}}/download/"), requires=["export_id"], type="binary", binary=True)
    for method, suffix in (("GET", ""), ("GET", "download/"), ("POST", "link/"), ("DELETE", "revoke/")):
        add(items, "Foreign export denied " + method + " " + suffix, method, api("gdpr/{{export_id}}/" + suffix),
            actor="attacker", status=404, requires=["export_id"], body={} if method == "POST" else None)
    add(items, "MAIL: email export link", "POST", api("gdpr/{{export_id}}/link/"), status=202,
        body={}, flag="enable_mail_tests", requires=["export_id", "mail_test_recipient"], kind="mail integration")

    items = folder("09 — TOTP MFA and optional passkey interaction")
    add(items, "MFA initially disabled", "GET", api("auth/mfa/status/"), actor="mfa", equals={"data.mfa_enabled": False})
    add(items, "Begin real TOTP enrollment", "GET", api("auth/mfa/totp/activate/"), actor="mfa",
        capture={"totp_secret": "data.secret", "activation_token": "data.activation_token"})
    add(items, "Confirm TOTP", "POST", api("auth/mfa/totp/activate/"), actor="mfa", totp=True,
        requires=["totp_secret", "activation_token"], body={"activation_token": "{{activation_token}}", "code": "{{totp_code}}"},
        capture={"recovery_code": "data.recovery_codes.0"})
    add(items, "MFA status enabled", "GET", api("auth/mfa/status/"), actor="mfa", equals={"data.mfa_enabled": True})
    add(items, "MFA login is refused without a challenge", "POST", api("auth/token/"), actor="mfa",
        status=[200,400], body={"username": "{{mfa_username}}", "password": "{{mfa_password}}"},
        absent=["access-token"])
    add(items, "Password step returns challenge", "POST", api("auth/token/"), actor="mfa",
        body={"username": "{{mfa_username}}", "password": "{{mfa_password}}"},
        capture={"ephemeral_token": "data.ephemeral_token"}, equals={"data.mfa_required": True})
    add(items, "MFA challenge cannot bypass slashless CSRF", "POST", api("auth/mfa/verify"), actor="guest", status=403,
        csrf=False, origin="https://attacker.invalid", totp=True, requires=["ephemeral_token", "totp_secret"],
        body={"ephemeral_token": "{{ephemeral_token}}", "code": "{{totp_code}}"}, endpoint="POST /api/v1/auth/mfa/verify/")
    add(items, "Verify TOTP login", "POST", api("auth/mfa/verify/"), actor="mfa", totp=True, login=True,
        requires=["ephemeral_token", "totp_secret"], body={"ephemeral_token": "{{ephemeral_token}}", "code": "{{totp_code}}"})
    add(items, "Read own recovery codes", "POST", api("auth/mfa/recovery-codes/"), actor="mfa", body={})
    add(items, "Regenerate recovery codes", "POST", api("auth/mfa/recovery-codes/regenerate/"), actor="mfa",
        body={}, capture={"recovery_code_fresh": "data.codes.0"})
    # Proves one-time use on the real Compose database: replaying the same
    # recovery code must fail even though the challenge token is still valid.
    # Reuses the mfa actor's jar so the CSRF cookie is present; the challenge
    # response sets no auth cookies, so this is a clean second challenge.
    add(items, "Second login challenge", "POST", api("auth/token/"), actor="mfa",
        body={"username": "{{mfa_username}}", "password": "{{mfa_password}}"},
        capture={"replay_token": "data.ephemeral_token"})
    add(items, "Recovery code works once", "POST", api("auth/mfa/verify/"), actor="mfa", login=True,
        requires=["replay_token", "recovery_code_fresh"],
        body={"ephemeral_token": "{{replay_token}}", "code": "{{recovery_code_fresh}}"})
    add(items, "Third login challenge", "POST", api("auth/token/"), actor="mfa",
        body={"username": "{{mfa_username}}", "password": "{{mfa_password}}"},
        capture={"replay_token2": "data.ephemeral_token"})
    add(items, "Same recovery code is refused", "POST", api("auth/mfa/verify/"), actor="mfa", status=400,
        requires=["replay_token2", "recovery_code_fresh"],
        body={"ephemeral_token": "{{replay_token2}}", "code": "{{recovery_code_fresh}}"})
    # The library refuses to reuse the last accepted TOTP value, so this step
    # computes a fresh code instead of reusing the login one.
    add(items, "Disable fixture MFA with a fresh code", "POST", api("auth/mfa/totp/deactivate/"),
        actor="mfa", totp=True, freshTotp=True, requires=["totp_secret"], body={"code": "{{totp_code}}"})
    add(items, "List actual passkeys", "GET", api("auth/passkeys/"), flag="enable_mfa_tests")
    add(items, "Generate actual WebAuthn registration options", "POST", api("auth/passkeys/register/begin/"), body={"name": "Postman key"}, nonempty=["data.challenge"])
    add(items, "Reject malformed attestation", "POST", api("auth/passkeys/register/complete/"), status=400, body={"credential": {}, "name": "invalid"})
    add(items, "Generate actual WebAuthn assertion options", "POST", api("auth/passkeys/login/begin/"), actor="guest",
        body={"username": "{{owner_username}}"}, capture={"passkey_session_id": "data.session_id"})
    add(items, "Reject malformed passkey assertion", "POST", api("auth/passkeys/login/complete/"), actor="guest", status=400,
        body={"session_id": "{{passkey_session_id}}", "credential": {}}, requires=["passkey_session_id"])
    for method in ("GET", "PATCH", "PUT", "DELETE"):
        add(items, "Passkey not owned/found " + method, method, api("auth/passkeys/{{missing_id}}/"), status=404,
            body={"name": "not-owned"} if method in ("PATCH", "PUT") else None)
    add(items, "INTERACTIVE: real registration completion", "POST", api("auth/passkeys/register/complete/"), status=201,
        body={"credential": "{{webauthn_registration_response}}", "name": "Postman interactive key"},
        flag="enable_interactive_tests", requires=["webauthn_registration_response"], kind="interactive WebAuthn")

    items = folder("10 — OAuth redirect/callback boundaries")
    for provider in ("42", "google"):
        add(items, "OAuth " + provider + " redirect", "GET", api("auth/social/" + provider + "/login/"),
            actor="guest", status=302, type="html")
        add(items, "OAuth " + provider + " missing callback parameters", "GET", api("auth/social/" + provider + "/login/callback/"),
            actor="guest", status=[200,400,302], type="html", kind="negative OAuth callback")
    add(items, "Social signup requires usable identity", "GET", api("auth/social/signup/"), actor="guest", status=400)

    items = folder("11 — AI proxy: real configured upstream")
    for method in ("GET", "POST", "PUT", "DELETE"):
        add(items, "Anonymous AI identity guard " + method, method, api("ai/analytics"), actor="guest", status=401,
            body={} if method != "GET" else None, envelope=False, kind="authorization boundary")
    # Unreachable upstream must be a clean 502 in both AI entrypoints. This
    # asserts the connection guard regardless of whether the AI stack is up.
    add(items, "AI chat with an unreachable upstream", "POST", api("ai/chat/"), status=[200, 502],
        type="text", body={"message": "ping"}, kind="upstream failure boundary")
    add(items, "AI chat SSE never leaks upstream error detail", "POST", api("ai/chat/"), status=502,
        type="text", body={"message": "ping"},
        absent=["[Errno", "Traceback", "File \"/", "host.docker.internal"],
        kind="upstream failure boundary")
    # The AI stack is a separate deployment that is not running in this Compose
    # project, so upstream success is off by default and the default run asserts
    # the clean 502 instead.
    add(items, "AI recommendation upstream", "GET", api("ai/recommend/for-you"), flag="enable_ai_upstream",
        status=[200], envelope=False, kind="AI integration")
    add(items, "AI recommendation with an unreachable upstream", "GET", api("ai/recommend/for-you"),
        status=[200, 502], envelope=False, kind="upstream failure boundary")
    add(items, "AI chat upstream SSE", "POST", api("ai/chat/"), flag="enable_ai_upstream", type="text",
        status=[200], body={"message": "Recommend one movie", "query": "Recommend one movie"},
        kind="AI integration")

    items = folder("12 — Cleanup and credential lifecycle")
    add(items, "Revoke generated archive", "DELETE", api("gdpr/{{export_id}}/revoke/"), status=204, requires=["export_id"])
    add(items, "Delete reply", "DELETE", api("posts/{{reply_id}}/delete/"), actor="attacker", requires=["reply_id"])
    add(items, "Delete discussion", "DELETE", api("posts/{{post_id}}/delete/"), requires=["post_id"])
    for key in ("watchlist_id", "destination_watchlist_id", "followers_watchlist_id"):
        add(items, "Delete owned " + key, "DELETE", api("watchlist/{{" + key + "}}/"), status=204, requires=[key])
    # A dedicated fresh actor: the password-change chain is destructive, so it
    # must not touch the credentials earlier folders depend on.
    auth(items, "recovery")
    add(items, "Recovery actor profile", "GET", api("users/me/"), actor="recovery", rememberAccess="revoked_access")
    add(items, "Change password with current password", "POST", api("auth/password/change/"), actor="recovery",
        body={"old_password": "{{recovery_password}}", "new_password1": "PostmanChangedPassword!42",
              "new_password2": "PostmanChangedPassword!42"})
    add(items, "Old access is rejected", "GET", api("users/me/"), actor="guest", status=401,
        bearer="Bearer {{revoked_access}}", requires=["revoked_access"])
    # Cookies stay in place after revocation, so a separate cookie jar proves the
    # old refresh token is refused rather than the stale cookie being absent.
    # Copies the (now revoked) cookies from the recovery actor, so the refresh call
    # carries the real old refresh cookie instead of an empty jar.
    add(items, "Old refresh is rejected", "POST", api("auth/token/refresh/"), actor="recovery_stale",
        status=401, body={}, copyCookies="recovery")
    # Reuses the recovery actor (its revoked access cookie is irrelevant for login,
    # and it still holds the CSRF cookie), so the new password is proven usable.
    add(items, "Re-login after revocation", "POST", api("auth/token/"), actor="recovery",
        body={"username": "{{recovery_username}}", "password": "PostmanChangedPassword!42"},
        login=True)
    add(items, "Changed password works", "GET", api("users/me/"), actor="recovery")
    add(items, "Owner logout clears cookies", "POST", api("auth/logout/"), body={})
    add(items, "Owner access gone after logout", "GET", api("users/me/"), status=401)
    add(items, "Logout GET disabled", "GET", api("auth/logout/"), actor="guest", status=405)


def fill_guards():
    items = folder("13 — Complete route/method guards and slash aliases")
    admin = folder("14 — Django admin/panels: unauthenticated access guards")
    replacements = {"username": "postman_unknown_user", "media_id": "{{missing_media_id}}",
                    "user_id": "{{missing_uuid}}", "pk": "{{missing_id}}", "tmdb_id": "0",
                    "watchlist_id": "{{missing_id}}", "post_id": "{{missing_id}}",
                    "conversation_id": "{{missing_id}}", "path": "analytics", "key": "invalid",
                    "uidb64": "invalid", "uidb36": "invalid", "token": "invalid",
                    "query": "Inception", "app_label": "users", "object_id": "{{missing_id}}",
                    "url": "postman-no-such-page", "db": "0", "database": "0", "alias": "default"}
    for route in ROUTES:
        for method in route["methods"]:
            key = method + " " + route["path"]
            path = re.sub(r"\{(\w+)\}", lambda m: replacements.get(m[1], "postman"), route["path"])
            if not route["api"]:
                if route["path"].startswith("/admin/"):
                    # Django admin answers 200 for its public login page, 302 for
                    # staff-only pages, and 405 for panel routes that reject GET.
                    add(admin, "Guard " + key, "GET", path, status=[200,302,403,405], actor="guest", type="html",
                        endpoint=key, kind="admin boundary only")
                continue
            permissions = route["permissions"]
            if route["cookie_entry"] or route["session_auth"]:
                status = 403 if method != "GET" else 401
            elif "IsAuthenticated" in permissions or ("IsAuthenticatedOrReadOnly" in permissions and method not in ("GET", "HEAD")):
                status = 401
            else:
                status = 404
            if key not in COVERAGE:
                add(items, "Guard " + key, method, path, status=status, actor="guest", csrf=False,
                    body={} if method not in ("GET", "DELETE") else None, endpoint=key, kind="boundary only",
                    envelope=False if "/ai/" in path else True)
            # Test optional slash aliases even when the canonical request has workflow coverage.
            for alias in route.get("aliases", []):
                alias_path = re.sub(r"\{(\w+)\}", lambda m: replacements.get(m[1], "postman"), alias)
                # Django's APPEND_SLASH may answer 301 for a slashless URL when
                # the same path without a slash is not routed at all.
                add(items, "Alias guard " + method + " " + alias, method, alias_path,
                    status=[status, 301], actor="guest", csrf=False,
                    body={} if method not in ("GET", "DELETE") else None,
                    endpoint=key, kind="slash alias boundary")


def main():
    workflows()
    fill_guards()
    collection = {
        "info": {"_postman_id": "fcd1ebaf-658f-4980-b57c-fd771f375fa2", "name": "Cinebox — Complete Compose API tests",
                 "schema": "https://schema.getpostman.com/json/collection/v2.1.0/collection.json",
                 "description": "Run top-to-bottom with Compose.local environment. Real .env-backed services; no mocked API. See README.md for fixtures, files, TLS, conditional integrations, WebSocket checks and coverage limits."},
        "item": FOLDERS,
    }
    (HERE / "Cinebox.postman_collection.json").write_text(json.dumps(collection, indent=2) + "\n")
    rows = []
    for route in ROUTES:
        for method in route["methods"]:
            key = method + " " + route["path"]
            rows.append({"endpoint": key, "api": route["api"], "route": route["route"],
                         "aliases": route.get("aliases", []), "requests": COVERAGE.get(key, []),
                         "scope": "application API" if route["api"] else "admin/metrics boundary"})
    (HERE / "coverage.json").write_text(json.dumps(rows, indent=2) + "\n")
    total = sum(len(group["item"]) for group in FOLDERS)
    uncovered = [row["endpoint"] for row in rows if row["api"] and not row["requests"]]
    if uncovered:
        raise RuntimeError("Uncovered API operations: " + ", ".join(uncovered))
    print(f"Generated {total} self-contained requests; {sum(row['api'] for row in rows)} API operations inventoried.")


if __name__ == "__main__":
    main()
