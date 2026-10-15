# Member messaging

`/chat-user` is the member inbox. `/chat` remains the AI assistant. The page
uses the app’s dark-and-mint palette with shadcn controls and the supplied
`components/ui/ai-messages.tsx` scroll container, with a conversation list, active thread and member
profile/group details. On phones the list and thread become separate views.
Home has a Messages link; public profiles prefill the new-message username.

## Backend contract

REST calls use `/backend/api/v1/chat/` through the existing cookie/CSRF client:

- `GET conversations/`: list, last message and unread count (refreshed every 15 seconds).
- `POST conversations/direct/`: `{ user_id }`.
- `POST conversations/group/`: `{ name, member_ids }`.
- `GET conversations/{id}/messages/?limit=30&offset=…`: newest-first history,
  rendered chronologically and deduplicated by ID. Reading history marks it read.
- `GET presence/online/?ids=…`: initial snapshot in batches of up to 200.

Members are found by exact username through the existing public-profile endpoint.
No invented contacts, attachments, typing indicators or read receipts are shown.
The check beside outgoing messages means the server echoed a persisted message.

## Live connections and authentication

Browser sockets use same-origin `/ws/chat/{id}/` and `/ws/presence/`. Next.js
rewrites proxy upgrades to `BACKEND_WS_ORIGIN`, falling back to `BACKEND_ORIGIN`.
For the local HTTPS backend, set `BACKEND_WS_ORIGIN=https://localhost`.
The development script sets `NODE_EXTRA_CA_CERTS` before Node starts, defaulting
to `./certificates/backend-tls.crt`. An explicitly set path overrides the default.
Copy the public certificate from your running backend nginx container:

```sh
mkdir -p certificates
docker cp backend-nginx-1:/etc/nginx/certs/tls.crt certificates/backend-tls.crt
npm run dev
```

Adjust the container name if necessary. Re-copy this certificate when the backend
`certs` volume is recreated, then restart Next.js. The local certificate is ignored
by Git; never copy the private key. Node reads extra certificates at process startup,
so setting this variable inside `.env` is insufficient. TLS verification stays enabled
for the WebSocket proxy. A missing or outdated certificate can cause
`DEPTH_ZERO_SELF_SIGNED_CERT` during upgrades.

In deployment, configure a reachable backend origin with a trusted certificate and
ensure the outer reverse proxy forwards WebSocket Upgrade/Connection headers.

The backend authenticates sockets exclusively with the HttpOnly `access-token`
cookie. Subprotocol tokens are ignored and no subprotocol is negotiated;
query-string credentials are rejected. The Origin allowlist and `SameSite=Lax`
protect against cross-site socket hijacking. Include the frontend origin in the
backend's trusted-origin configuration. Browser sockets use `new WebSocket(url)`:
JavaScript never reads or forwards the token.

A presence heartbeat is sent every 25 seconds. Connections retry with bounded
backoff and reuse the shared session-refresh flow if a handshake fails. Reopening
a chat connection retrieves history to recover missed messages. The inbox refresh
finds changes in unopened conversations; presence is displayed as unknown while
disconnected. Socket sessions end on route unmount or account change.

Messages are limited to 2,000 characters. Pending text is retained until the server
echo arrives. A timeout or disconnect marks delivery unconfirmed, with an action
to return the text to the composer. Nothing is automatically resent because the
backend does not promise idempotency for `client_msg_id`.

## Verification

```sh
npx tsc --noEmit
node scripts/messaging.smoke.mjs
```

The browser test mocks REST/socket traffic to cover inbox selection, presence,
duplicate echo handling, direct messages, group creation and mobile layouts.
Backend cookie-origin tests are in `apps/chat/tests/test_cookie_auth.py`.
A live check also verified delivery and presence between two isolated test users
through the actual Next.js → nginx → Daphne WebSocket path.

The message container follows new replies while at the bottom. Scrolling up reveals
a jump-to-latest button and keeps incoming messages from pulling you away.
Reduced-motion preferences disable smooth scrolling.

For an explicit local end-to-end check against the running Docker backend:

```sh
node scripts/messaging-notifications.live.mjs
```

This creates two isolated temporary users, checks real bidirectional socket
messages, triggers follow notifications, verifies individual/read-all actions and
persistence after reload, then removes the test users and conversation. It uses
`backend-api-1` and `http://localhost:3000` by default; override with
`TEST_BACKEND_CONTAINER` and `TEST_BASE_URL`. Requires Docker access and Chromium.

If sending stays disabled and Next.js logs `Failed to proxy ... self-signed
certificate`, compare the local public certificate with the running nginx
certificate. Refresh it using the command above and restart `npm run dev`;
reloading the browser alone does not reload Node's trusted certificates.
