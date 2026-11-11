# Files

- [Frontend Chat and Messaging UI](chat-messaging-ui.md) - The two chat surfaces — /chat AI RAG chat (SSE, citations, markdown, localStorage history) and /chat-user user messaging (REST, WebSocket, presence, optimistic sends, reconnect).
- [Frontend Home, Discover, and Media Pages](home-discover-media.md) - Route/component/data-client map for the landing page, authenticated home, discover/search, and media detail/discussion/ratings/recommendations UI.
- [Frontend Profile, Social, and Watchlists](profile-social-watchlists.md) - Route/component/API map for profile editing, account security, analytics, data exports, public profiles/follow/block, watchlist library/detail, item/status/move flows, and refresh events.
- [Frontend Routing and Proxy](routing-and-proxy.md) - Complete App Router map, server/client boundaries, same-origin /backend proxy behavior, cookie/OAuth/session handling, /media-image proxy, next.config rewrites, and build/runtime env caveats.
- [Frontend Session and API Clients](session-and-api-clients.md) - cookieFetch/CSRF/refresh/session state machine, error normalization, and the per-domain API clients for users, media, watchlists, posts, messaging, chat, recommendations, analytics, and GDPR.
