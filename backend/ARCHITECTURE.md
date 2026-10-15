# Cinebox backend architecture

Mermaid diagrams based on [`ARCHITECTURE.txt`](ARCHITECTURE.txt), with the demo-seeding step included in the current startup flow.

## Deployment and runtime

```mermaid
flowchart TB
    client["Browser / SPA / API clients<br/>HTTPS + WSS · cookie-based auth"]
    recipient["Export link recipient"]

    subgraph backend["Backend Compose stack"]
        nginx["nginx<br/>Host :80 redirects to HTTPS<br/>Host :443 terminates TLS"]

        subgraph api["api · one Daphne process · internal :8000"]
            router["core.asgi.application<br/>ProtocolTypeRouter"]
            http["HTTP · Django + DRF<br/>REST API, admin, docs, health, metrics<br/>JWT cookies + CSRF / admin sessions"]
            origin["AllowedHostsOriginValidator"]
            jwt["JWTAuthMiddleware<br/>access-token HttpOnly cookie"]
            wsrouter["WebSocket URLRouter"]
            chat["ChatConsumer<br/>/ws/chat/{conversation_id}/<br/>Participant and block checks"]
            presence["PresenceConsumer<br/>/ws/presence/<br/>Heartbeat and online/offline events"]

            router -->|HTTP| http
            router -->|WebSocket| origin
            origin --> jwt --> wsrouter
            wsrouter --> chat
            wsrouter --> presence
        end

        postgres[("db · PostgreSQL 16 · :5432<br/>Users, auth, Django sessions<br/>Media, posts, social, votes, ratings<br/>Watchlists, activities, chat, notifications<br/>Export requests, AI interaction outbox<br/>Seed ownership ledger<br/>pgdata volume")]

        cache[("redis-cache · Redis 7 · :6379 / DB 0<br/>Django cache, throttling, presence state<br/>Chat caching and version counters<br/>allkeys-lru · 512 MB · ephemeral")]
        channels[("redis-channels · Redis 7 · :6379 / DB 0<br/>RedisChannelLayer · chat/presence groups<br/>Message queues and group membership<br/>noeviction · 256 MB · AOF<br/>redis-channel-data volume")]
        broker[("redis-celery · Redis 7 · :6379 / DB 0<br/>Task broker AND result backend<br/>noeviction · 256 MB · AOF<br/>redis-celery-data volume")]

        worker["worker · Celery<br/>Same Django image as api<br/>Outbox delivery, GDPR exports and emails<br/>Export and notification cleanup"]
        beat["beat · HeartbeatScheduler<br/>Outbox drain: every 10 seconds<br/>Expired export purge: every 300 seconds<br/>Read notification purge: daily 03:00"]

        subgraph seaweed["seaweedfs · one combined server"]
            gateway["S3 gateway · :8333<br/>Also published on host :8333<br/>cinebox-media bucket<br/>avatars/* and static/*: public<br/>gdpr-private-data/*: private"]
            filer["Filer · :8888<br/>Internal only"]
            volume[("Volume storage<br/>seaweedfs-data volume")]
            master["Master / cluster console · :9333<br/>Host access: 127.0.0.1:9333 only"]
            gateway --> filer --> volume
        end
    end

    subgraph external["External services / separate deployments"]
        ai["AI service<br/>AI_SERVICE_URL"]
        tmdb["TMDB API"]
        oauth["Google / 42 Intra"]
        smtp["Resend SMTP<br/>:587 · STARTTLS"]
    end

    client -->|HTTPS / WSS| nginx
    nginx -->|"REST, admin, metrics and WebSocket upgrades"| router
    nginx -->|"/static/* and /avatars/*"| gateway
    recipient -->|"Presigned GET via configured public URL"| gateway

    http <-->|ORM| postgres
    chat <-->|"Message persistence and access checks"| postgres
    jwt -->|"Resolve active user"| postgres
    http <-->|Cache| cache
    chat <-->|"Chat service cache"| cache
    presence <-->|"Presence TTLs and connection counters"| cache
    chat <-->|"Group fan-out"| channels
    presence <-->|"Group fan-out"| channels

    http -->|"Queue tasks"| broker
    beat -->|"Queue scheduled tasks"| broker
    broker -->|"Task consumption"| worker
    worker -->|"Results and per-user delivery tasks"| broker
    worker <-->|ORM| postgres

    http <-->|"Avatar storage, collectstatic, export downloads"| gateway
    worker -->|"Upload / delete private exports"| gateway
    http <-->|"HTTP proxy and SSE relay"| ai
    worker -->|"Bulk interaction import"| ai
    http <-->|"HTTPS metadata and discovery"| tmdb
    http <-->|"OAuth token / profile exchange"| oauth
    http -->|"Account emails"| smtp
    worker -->|"Export link emails"| smtp
```

## HTTP API surface

```mermaid
flowchart LR
    http["Django HTTP application<br/>Same Daphne / ASGI service as WebSockets"]

    subgraph rest["REST endpoints · /api/v1/"]
        auth["auth/<br/>dj-rest-auth + allauth<br/>JWT cookies, TOTP, passkeys, OAuth"]
        users["users/<br/>Profiles and avatars"]
        media["media/<br/>Movies, TV, search and discovery"]
        social["social/<br/>Follow and block relationships"]
        posts["posts/<br/>Discussion threads and ranking"]
        reactions["reactions/<br/>Media reactions and post votes"]
        watchlists["watchlist/<br/>Lists, items and viewing status"]
        preferences["preferences/<br/>Ratings"]
        notifications["notifications/<br/>Notification inbox and read state"]
        chat["chat/<br/>Conversation and message HTTP API"]
        gdpr["gdpr/<br/>Personal data exports"]
        ai["ai/<br/>HTTP proxy; chat/ uses SSE"]
        health["health/<br/>Health endpoints"]
        docs["schema/, docs/, redoc/<br/>OpenAPI and WebSocket documentation"]
    end

    admin["/admin/<br/>Django session authentication<br/>dj-control-room: Redis, cache, Celery,<br/>URLs and signals panels"]
    metrics["/metrics<br/>django-prometheus"]

    http --> auth & users & media & social & posts & reactions
    http --> watchlists & preferences & notifications & chat & gdpr & ai
    http --> health & docs & admin & metrics
```

## Activity delivery, notifications and AI

```mermaid
flowchart TB
    services["API domain services"]
    activity[("Postgres domain records + Activity")]
    mapper["Activity post_save signal<br/>Map supported events to interactions"]
    outbox[("Postgres Interaction outbox<br/>delivered / attempts state")]
    beat["Celery beat<br/>Every 10 seconds"]
    broker[("redis-celery<br/>Broker and result backend")]
    drain["Worker: drain_outbox<br/>Page pending rows and group by user"]
    deliver["Worker: deliver_user_batch<br/>Retry with exponential backoff"]
    ai["External AI service<br/>Separate deployment"]
    proxy["API: /api/v1/ai/*<br/>Inject per-user X-Internal-Auth JWT"]
    browser["Browser / SPA"]

    services --> activity --> mapper --> outbox
    beat -->|"Enqueue drain_outbox"| broker
    broker -->|"Consume scheduled task"| drain
    outbox -->|"Read pending interactions"| drain
    drain -->|"Enqueue per-user delivery tasks"| broker
    broker -->|"Consume delivery task"| deliver
    outbox -->|"Load interaction batch"| deliver
    deliver -->|"HTTP /ai/data/import?format=json<br/>X-Internal-Auth JWT"| ai
    deliver -->|"Update delivered / attempts"| outbox
    deliver -->|"Schedule retry on failure"| broker

    browser -->|"API request"| proxy
    proxy -->|"HTTP /ai/*"| ai
    ai -->|"HTTP response; /ai/chat streams SSE"| proxy
    proxy -->|"Response / SSE relay"| browser

    events["Follow / post reply / upvote / mention"]
    signals["Django model signals"]
    notify["Notification service"]
    inbox[("Postgres Notification")]
    rest["REST notification endpoints"]

    events --> signals --> notify --> inbox --> rest
    rest --> browser
```

## Authentication and GDPR exports

```mermaid
flowchart TB
    browser["Browser / SPA"]

    subgraph oauthflow["Social authentication"]
        providers["Google / 42 Intra"]
        allauth["API: allauth OAuth callback<br/>Token / profile exchange"]
        session[("Postgres Django session")]
        exchange["POST /api/v1/auth/session/<br/>SessionAuthentication + CSRF"]
        cookies["HttpOnly JWT cookies<br/>access-token + refresh-token"]
    end

    browser <-->|"OAuth redirects"| providers
    providers -->|"Redirect browser to API callback"| browser
    browser -->|"Provider callback"| allauth
    allauth <-->|"Token / profile exchange"| providers
    allauth -->|"Create authenticated session"| session
    allauth -->|"Set session cookie; redirect to SPA"| browser
    browser -->|"POST with session cookie and CSRF token"| exchange
    session -->|"Authenticate session"| exchange
    exchange --> cookies --> browser

    subgraph exportflow["Personal data export"]
        request["API: export request"]
        database[("Postgres<br/>ExportRequest + user's application data")]
        broker[("redis-celery")]
        build["Worker: build_export<br/>Collect data and gzip JSON"]
        storage[("SeaweedFS S3 gateway<br/>Private gdpr-private-data/* objects")]
        download["API: authenticated download"]
        emailtask["Worker: send_export_link_email<br/>Generate expiring presigned URL"]
        smtp["Resend SMTP<br/>:587 · STARTTLS"]
        recipient["Email recipient"]
        purge["Worker: purge_expired_exports<br/>Scheduled every 300 seconds"]
    end

    browser -->|"Request export"| request
    request -->|"Create export record"| database
    request -->|"Enqueue build"| broker
    broker -->|"Consume build task"| build
    database -->|"Collect user data"| build
    build -->|"Upload archive"| storage
    build -->|"Mark request ready"| database

    browser -->|"Authenticated GET"| download
    database -->|"Check owner, readiness and expiry"| download
    storage -->|"Private object read"| download
    download -->|"Archive response"| browser

    request -->|"On explicit link-email request: enqueue email task"| broker
    broker -->|"Consume email task"| emailtask
    database -->|"Check ready, unexpired export"| emailtask
    emailtask -->|"Email containing presigned URL"| smtp
    smtp --> recipient
    recipient -->|"Presigned GET through public gateway URL"| storage

    broker -->|"Consume scheduled purge"| purge
    purge -->|"Delete expired objects"| storage
    purge -->|"Delete expired export records"| database
```

## Startup and operations

```mermaid
flowchart TB
    dbready["Postgres healthy"]
    s3ready["SeaweedFS healthy"]
    redisready["Redis services healthy"]

    subgraph bootstrap["migrate · one-shot · same Django image"]
        migrations["Database migrations"]
        policy["bootstrap_bucket_policy<br/>Ensure bucket and public-prefix policy"]
        seed["Optional seed_demo<br/>Enabled by default in Compose<br/>Labeled, idempotent launch batch"]
        migrations --> policy --> seed
    end

    collect["api: collectstatic<br/>Upload static assets to S3"]
    api["api: Daphne<br/>HTTP + WebSockets"]
    worker["worker: Celery"]
    beat["beat: HeartbeatScheduler"]
    nginx["nginx"]

    dbready --> migrations
    s3ready --> migrations
    seed -->|"Bootstrap succeeds"| collect
    collect --> api
    seed -->|"Bootstrap succeeds"| worker
    s3ready --> worker
    redisready -->|"All three Redis services"| api
    redisready -->|"Celery Redis"| worker
    redisready -->|"Celery Redis"| beat
    api -->|"API healthy"| nginx
    s3ready --> nginx

    logs["ECS JSON logging<br/>stdout + rotating logs/app.log"]
    metrics["/metrics<br/>django-prometheus"]
    health["/api/v1/health/*"]
    probes["Docker healthchecks<br/>API readiness<br/>Worker: targeted inspect ping<br/>Beat: PID + scheduler heartbeat + broker"]

    api & worker & beat --> logs
    api --> metrics & health
    probes -.-> api & worker & beat

    admin["Django admin / dj-control-room<br/>Redis, cache, Celery, URLs and signals"]
    cache[("redis-cache")]
    channels[("redis-channels")]
    broker[("redis-celery")]

    api --> admin
    admin -.->|"Redis panel"| cache & channels & broker
```
