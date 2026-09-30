# CineBox AI chat

The root `ChatProvider` shares conversations, composer drafts, and in-flight streams between the bottom-left widget and `/chat`. It calls only the Next.js backend proxy; Django authenticates the user and manages internal AI credentials.

- `POST /backend/api/v1/ai/chat/`: `{ message, conversation_id? }` with the user Bearer token. A 401 uses the existing shared refresh flow, then retries once.
- SSE `conversation_id` stores the backend conversation ID; `message` appends `token`; `sources` renders validated movie/TV links. Stop cancels the reader and fetch; the Next.js proxy forwards cancellation and disables SSE buffering.
- `GET /backend/api/v1/ai/data/export/?data_type=all&format=json` loads history on first opening the widget or chat page. The service README documents this route but not its response schema. The adapter validates a `conversations` array with `id`/`conversation_id` and `messages` containing `role` and `content`, optionally under `data`. Unsupported responses produce an explicit history notice, never an invented empty history.
- Chats created here are also saved under a per-account browser storage key after `/users/me` identifies the account. Signing out or changing accounts clears visible state and cancels the active request. Local history is device-specific, and unavailable browser storage does not prevent in-memory chat.

## Checks

```sh
node --test scripts/sse.test.mjs scripts/chat-api.test.mjs
TEST_BASE_URL=http://localhost:3002 node scripts/chat.smoke.mjs
```

The browser smoke test mocks the documented backend responses; it covers token refresh, widget-to-page expansion, citations, continuation IDs, history, reload, rate limits, cancellation, mobile layouts, and sign-out isolation. Real authenticated generation and the export response schema need live verification.
