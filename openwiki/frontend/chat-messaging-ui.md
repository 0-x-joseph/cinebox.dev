---
type: reference
title: Frontend Chat and Messaging UI
description: The two chat surfaces — /chat AI RAG chat (SSE, citations, markdown, localStorage history) and /chat-user user messaging (REST, WebSocket, presence, optimistic sends, reconnect).
tags: [frontend, chat, messaging, sse, websocket, presence]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-1d83b3b3ed21434cda12d7e7
    resource: repo://backend/apps/chat/urls.py
  - id: openwiki-source-6208279e75634e10c838d337
    resource: repo://front-end/app/chat/page.tsx
  - id: openwiki-source-e3237866ad37f4a88b97489a
    resource: repo://front-end/app/layout.tsx
  - id: openwiki-source-2b349ce7bf71100e6c27ef83
    resource: repo://front-end/components/chat/chat-provider.tsx
  - id: openwiki-source-8fbbf9eeea63de0b63478e25
    resource: repo://front-end/components/chat/chat-workspace.tsx
  - id: openwiki-source-93bae8dc5e727f634ccb338c
    resource: repo://front-end/components/messaging/messaging-experience.tsx
  - id: openwiki-source-633a66929cefd61c854cbe5e
    resource: repo://front-end/lib/chat-api.ts
  - id: openwiki-source-e6408502e257c4afd1aac5a8
    resource: repo://front-end/lib/chat-markdown.ts
  - id: openwiki-source-d92a3f9339907da814df59d3
    resource: repo://front-end/lib/messaging-api.ts
  - id: openwiki-source-d112bcd20e4607c36f11a079
    resource: repo://front-end/lib/messaging-socket.ts
  - id: openwiki-source-09bacaa8fca4a9e188fc2bac
    resource: repo://front-end/lib/sse.ts
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Frontend Chat and Messaging UI

The frontend has two unrelated chat experiences:

- `/chat` — **CineBox AI**, a streaming RAG assistant backed by `/api/v1/ai/chat/`. History is stored in the browser.
- `/chat-user` — **user messaging**, backed by `/api/v1/chat/*` and `/ws/chat/<id>/` + `/ws/presence/`.

They share visual primitives (`AiMessages`, avatars, streaming text) but not state or APIs.

## AI chat (`/chat`)

### Provider and persistence

`app/layout.tsx` wraps the app in `ChatProvider`, so the AI chat is available as a floating widget on other pages and as
the expanded page at `/chat`. `ChatPage` consumes the provider context; if the provider is missing it throws.

`components/chat/chat-provider.tsx`:

- Resolves the session owner with `getSession()` and stores it in state; the context also exposes
  `sessionLoading: !ready`.
- Listens for `auth-session-changed`, `storage`, and window `focus`; each re-identifies the owner. The listener effect
  re-runs on `pathname` changes, so navigation refreshes the view of session state.
- Persists conversations under `localStorage["cinebox:chat:v1:<user-id>"]`.
- On owner change/sign-out, aborts any in-flight stream and clears the active conversation.
- Loads saved conversations through `decodeHistory`, which validates conversation ids, message roles/content, and
  citation sources. Unreadable cache is ignored rather than blocking chat.
- Keeps only **one** in-flight request: `controller.current` guards `send`, new-conversation, and selection.

Conversation shape:

```ts
{
  id: string;          // local-<uuid> until the server assigns one
  serverId?: string;   // server conversation UUID
  title: string;       // first user line, truncated to 65 chars
  messages: [{ id, role: "user" | "assistant", content, sources?, status? }]
}
```

### Send and SSE state

`send(text)`:

1. Requires a ready signed-in owner and no active controller.
2. Creates or reuses the active conversation, appends a user message and an empty assistant placeholder.
3. Calls `chatApi.send(text, existing?.serverId, signal, callbacks)`.
4. On `conversation`, stores `serverId`; on `sources`, attaches citation cards; on `token`, appends text to the assistant
   message.
5. On abort, marks the assistant `status: "stopped"`; on other errors, marks `status: "failed"`, restores the draft, and
   shows the error.
6. Clears the controller/busy flag in `finally`.

`lib/chat-api.ts` uses `authenticatedStream("ai/chat/", ...)` and `lib/sse.ts`. The SSE parser:

- Decodes UTF-8 correctly across chunk boundaries.
- Handles `event:`, `data:`, `id:`, comments, and CRLF/LF/CR line endings.
- Dispatches only when a data line exists.
- Supports abort via `AbortSignal`, cancelling the reader and releasing the lock.

Handled events: `conversation_id`, `sources`, `message`, `error` (defensive), and `[DONE]`/`done` (ignored). A non-SSE
response or an empty stream throws a user-facing error. A 429 maps to a “wait a moment” message; 401 asks the user to sign
in again.

### UI

`components/chat/chat-workspace.tsx`:

- Expanded `/chat` shows a history sidebar (“Chats saved on this browser”), New conversation, conversation list, and a
  back link.
- The compact widget shows new/expand/close controls.
- Messages render user/assistant bubbles, `StreamingText`, `ThinkingState`, citation source cards, and markdown via
  `lib/chat-markdown.ts` (title references, links, code safety).
- The feed auto-scrolls only while the user is near the bottom (`follow` ref); scrolling up stops auto-follow.
- The composer sends on submit; busy/signed-out states disable it. Stop aborts the current request.
- While the session probe is pending, the composer area shows “Checking your session…” instead of the sign-in prompt. The
  floating launcher likewise waits for readiness before redirecting an anonymous user to `/login?next=%2Fchat`.
- Suggestions are shown for an empty conversation.

No server-side history list is fetched. The AI service persists turns for export/analytics, but the UI is explicitly
local-browser history. Signing out/clearing storage loses this history.

## User messaging (`/chat-user`)

### Session gate and inbox

`components/messaging/messaging-experience.tsx`:

- `getSession()` gates the page; guests see a sign-in prompt with `?next=%2Fchat-user`.
- Listens for `auth-session-changed` and storage events; resets and reloads the inbox.
- `Inbox` loads `messagingApi.list()` (conversations), and opens a conversation thread.

New conversation:

- Dialog supports direct or group mode.
- Direct: search a username through `usersApi.public`, reject self, then `messagingApi.direct(user_id)`.
- Group: requires a name (≤255), allows adding multiple searched members, then `messagingApi.group(name, ids)`.
- `?to=<username>` pre-fills the search.

### Conversation list and presence

- `messagingApi.list()` returns conversations with members, last message, and unread count.
- `connectMessagingSocket("/ws/presence/")` maintains an online map for the members shown.
- The list displays an online dot for direct conversations when presence is known; groups show member count.
- Presence request `GET /chat/presence/online/?ids=...` is limited to 200 ids and is refreshed when the local presence
  revision changes.

### Thread and message state

`Thread`:

1. Loads the first page of history (`limit=30&offset=0`).
2. Opens `connectMessagingSocket("/ws/chat/<id>/")`.
3. On socket connect, re-fetches history to reconcile missed messages.
4. Merges pages and live frames by message id and sorts ascending.
5. “Load older messages” fetches the next offset; `hasMore` is based on `count > offset`.
6. Incoming frames must have a numeric id, string body, and matching conversation id; malformed frames are ignored.
7. A `blocked` error frame shows “This member is unavailable for messaging”; other errors show a generic send failure.
8. The composer limits body to 2000 chars, sends on Enter (Shift+Enter newline), and disables while disconnected/pending.
9. Sends are optimistic (`pending` row). `client_msg_id` clears the pending row when the echoed message arrives. If no
   acknowledgement arrives within 15 seconds, it is marked “Delivery not confirmed”; the text can be returned to the
   composer. A disconnect also marks pending as failed.
10. A `closed` connection offers a Reconnect button; `reconnecting` keeps the UI in connecting state.
11. Direct threads fetch the peer profile for avatar/display name; groups use the conversation name and member count.

### Socket lifecycle

`lib/messaging-socket.ts`:

- Builds `wss:`/`ws:` from `window.location` for the same-origin route.
- States: `connecting`, `connected`, `reconnecting`, `closed`.
- On open, sends heartbeat every 25 seconds (`heartbeat` for presence, `ping` for chat) and calls `onConnected`.
- Reconnect: exponential backoff `1s * 2^(attempt-1)` capped at 15 s, up to 5 attempts.
- Close codes `4403`/`4404` stop reconnection; `4401` or browser `1006` probes `users/me/` before retrying.
- `send()` returns false if the socket is not open; the UI then does not create a pending row.
- `close()` stops timers and only closes an already-open socket; a connecting socket is allowed to finish and then
  immediately close.

## UI limitations that mirror backend gaps

- No group member add/remove/leave/rename/delete, conversation deletion, message edit/delete, read receipts, typing
  indicators, or attachments — the backend has no endpoints for these.
- Presence is best-effort and has no TTL cleanup, so stale online state is possible.
- AI chat history is browser-local; signing out or clearing storage loses it.
- AI chat has no server-side conversation list or continue-from-another-device behavior.
- The AI chat provider allows only one in-flight generation at a time.
- Messaging sends are optimistic but not queued for automatic retry; failed pending text must be resent manually.
- The frontend does not expose an AI “regenerate/cancel partial” history; Stop aborts the current stream only.

## Related pages

- [Frontend Routing and Proxy](routing-and-proxy.md)
- [Frontend Session and API Clients](session-and-api-clients.md)
- [AI RAG Chat Pipeline](../ai/rag-chat.md)
- [Chat Backend](../backend/chat.md)
- [Chat and Presence](../workflows/chat-and-presence.md)
