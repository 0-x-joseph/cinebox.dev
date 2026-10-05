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
Local `.env` uses `BACKEND_WS_ORIGIN=http://127.0.0.1:8000` so the server-side proxy
reaches nginx without a self-signed TLS certificate. Restart Next.js after changing
this configuration. In deployment, configure a reachable backend origin and ensure
the outer reverse proxy forwards WebSocket Upgrade/Connection headers.

The backend chat middleware now also accepts its existing HttpOnly `access-token`
cookie, but only for an Origin exactly listed in `CSRF_TRUSTED_ORIGINS`. The outer
AllowedHostsOriginValidator still applies. Existing JWT subprotocol authentication
continues to work. Tokens are never read by browser JavaScript or placed in URLs.
Deploy the backend middleware change with this frontend. Restart the API after
building it and include the frontend origin in the trusted origin configuration.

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
