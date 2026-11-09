# Watchlist app — code diagrams

These diagrams describe the current implementation. Paths are relative to the
backend directory. View this file in a Markdown viewer with Mermaid support
(GitHub or a Mermaid-enabled editor preview).

## 1. Code structure and responsibilities

Arrows show calls or dependencies, not a strict execution order. The request and
transaction sequence is shown separately below.

```mermaid
flowchart TB
    Client["HTTP client"] --> Routes["urls.py<br/>17 routes, 21 operations<br/>/api/v1/watchlist/"]
    Routes --> Views["views.py<br/>Dispatch requests and build responses"]

    subgraph API["HTTP boundary"]
        Permissions["permissions.py + DRF permissions<br/>Authentication and object ownership"]
        Input["serializers.py<br/>Validate request bodies and query parameters"]
        Output["serializers.py<br/>WatchlistSerializer<br/>WatchlistDetailSerializer<br/>WatchlistItemSerializer<br/>State and statistics serializers"]
        Pages["serializers.py<br/>WatchlistPageSerializer.paginate<br/>PublicUserWatchlistsPageSerializer<br/>WatchlistItemsPageSerializer"]
    end

    Views --> Permissions
    Views --> Input
    Views --> Service["services.py<br/>WatchlistService<br/>Business workflows, access checks,<br/>transactions and targeted caching"]
    Views --> Output
    Views --> Pages
    Output --> Response["DRF Response<br/>Standard API envelope"]
    Pages --> Response
    Response --> Client

    subgraph Persistence["Django persistence"]
        Models["models.py<br/>Watchlist<br/>WatchlistItem"]
        ListQueries["managers.py<br/>WatchlistQuerySet<br/>Visibility, ownership, search,<br/>counts and trending"]
        ItemQueries["managers.py<br/>WatchlistItemQuerySet<br/>User/media/list filters,<br/>status counts and statistics"]
        DB[("PostgreSQL")]
    end

    Service --> Models
    Models -. "Watchlist.objects = QuerySet.as_manager()" .-> ListQueries
    Models -. "WatchlistItem.objects = QuerySet.as_manager()" .-> ItemQueries
    ListQueries --> DB
    ItemQueries --> DB
    Models -->|"save and delete"| DB

    Service --> ProfileAccess["apps/users/services.py<br/>UserService.enforce_profile_content_access<br/>Public profile collection only"]
    ListQueries --> Social["apps/social/models.py<br/>Follow and Block<br/>Live followers-only access checks"]
    Service --> Activity["apps/activity/services.py<br/>log: activity records inside the transaction"]
    Activity --> DB

    Service --> Cache["core/cache.py<br/>cached_namespace<br/>invalidate_namespaces"]
    Cache --> Redis[("Redis cache<br/>Statistics and discovery only")]

    Models -. "save/delete signals" .-> Signals["signals.py<br/>Remember previous list on moves<br/>Invalidate affected statistics/discovery"]
    Signals -->|"WatchlistService.invalidate"| Service
    Signup["New user saved"] --> Signals
    Signals -->|"get_default_watchlist"| Service
    Bulk["apps/demo_data/services.py<br/>Bulk writes bypass model signals"] -->|"explicit discovery invalidation after commit"| Service
```

### Where to look

| Concern | Code |
| --- | --- |
| Routes and HTTP orchestration | [urls.py](../apps/watchlists/urls.py), [views.py](../apps/watchlists/views.py) |
| Input/output shape and pagination | [serializers.py](../apps/watchlists/serializers.py) |
| Business workflows and transaction boundaries | [services.py](../apps/watchlists/services.py) |
| Reusable queries through `Model.objects` | [managers.py](../apps/watchlists/managers.py) |
| Database fields and constraints | [models.py](../apps/watchlists/models.py) |
| Automatic defaults and cache invalidation | [signals.py](../apps/watchlists/signals.py) |
| Ownership permissions | [permissions.py](../apps/watchlists/permissions.py) |
| API schema declarations | [docs.py](../apps/watchlists/docs.py) |
| Regression, cache and concurrency coverage | [tests.py](../apps/watchlists/tests.py) |

## 2. Database relationships

```mermaid
erDiagram
    USER ||--o{ WATCHLIST : owns
    WATCHLIST ||--o{ WATCHLIST_ITEM : contains
    MEDIA ||--o{ WATCHLIST_ITEM : appears_in

    USER {
        uuid id PK
        string username
        boolean is_private
    }

    WATCHLIST {
        bigint id PK
        uuid user_id FK
        string name
        text description
        string visibility
        boolean is_default
        datetime created_at
        datetime updated_at
    }

    WATCHLIST_ITEM {
        bigint id PK
        bigint watchlist_id FK
        string media_id FK
        string status
        datetime added_at
        datetime updated_at
    }

    MEDIA {
        string id PK
        string title
        string poster_path
    }
```

- `Watchlist.media` is many-to-many through `WatchlistItem`.
- Database constraints enforce unique `(user, name)`, **at most one** default
  watchlist per user, and unique `(watchlist, media)` membership. The service
  creates a default when needed; the database does not require one to exist.
- Visibility: `public`, `private`, `followers_only`.
- Item status: `plan_to_watch`, `watching`, `completed`, `dropped`.
- Watchlist/user/media deletion cascades to dependent rows as defined by the
  foreign keys.

## 3. Mutation example: toggle a media item

The service owns the transaction and locks the owner's user row before checking
membership. The view supplies an add-validation callback, so invalid add-only
fields are ignored when toggling off without making an unlocked state pre-read.

```mermaid
sequenceDiagram
    autonumber
    actor Client
    participant View as views.toggle_watchlist_item
    participant Service as WatchlistService
    participant DB as PostgreSQL
    participant Signals as signals.py
    participant Cache as core/cache.py
    participant Redis as Redis cache

    Client->>View: POST toggle/media_id with optional add fields
    View->>View: Authenticate and resolve media
    View->>Service: toggle_watchlist_item(user, media, validate_add)
    Service->>DB: BEGIN transaction
    Service->>DB: Lock owner user row with SELECT FOR UPDATE
    Service->>DB: Check live membership in owner's lists
    DB-->>Service: Present or absent

    alt Media is already present
        Service->>DB: Delete membership from all owner's lists
        Note over View,Service: Do not validate add-only fields
    else Media is absent
        Service->>View: Invoke validate_add callback under the lock
        View-->>Service: Validated watchlist_id and status
        Service->>DB: Resolve owned target or create/get default list
        Service->>DB: Get or create membership
    end

    Note over Service,DB: Nested service calls share the outer transaction
    DB-->>Signals: Synchronous model save/delete signals
    Signals->>Service: invalidate(affected_watchlist_ids)
    Service->>Cache: invalidate_namespaces for affected scopes
    Cache->>Cache: Register transaction.on_commit callback
    Service->>DB: Write activity record when membership changed

    alt Transaction succeeds
        Service->>DB: COMMIT
        Cache->>Redis: Replace affected namespace generation tokens
        Service-->>View: in_watchlist and optional item_id
        View-->>Client: Serialized response
    else Validation, persistence or activity logging fails
        Service->>DB: ROLLBACK
        Note over Cache,Redis: Discard callbacks; no generation change
        Service-->>View: Raise error
        View-->>Client: Error response
    end
```

The signal arrows summarize the model operations above; they occur during each
save/delete, before the service returns. With an enclosing transaction,
`on_commit` waits for the **outermost** successful commit. An error before any
write simply skips the write/signal steps.

Other service mutations use the same owner-first locking discipline. Admin and
direct ORM writes emit invalidation signals but do **not** automatically acquire
the service's owner lock or create service activity records.

## 4. Read paths and namespace caching

```mermaid
flowchart TD
    Read["WatchlistService read method"] --> Kind{"Read type?"}

    Kind -->|"Detail, items, owner lists,<br/>by-media lists, search or personal state"| Live["Live queryset<br/>Apply relevant access/filter rules"]
    Live --> DB[("PostgreSQL")]
    DB --> Result["Result for output/page serializer"]

    Kind -->|"Statistics"| Access["get_watchlist_detail<br/>Live permission check, without loading items"]
    Access --> Allowed{"Allowed?"}
    Allowed -->|"No"| Denied["403, or 404 if missing"]
    Allowed -->|"Yes"| Stats["cached_namespace<br/>scope: watchlist:ID<br/>TTL: 60 seconds"]
    Stats --> StatsHit{"Cache hit outside a transaction?"}
    StatsHit -->|"Yes"| StatsData["Cached status counts and total"]
    StatsHit -->|"No"| Aggregate["WatchlistItem.objects<br/>for_watchlist_id().statistics()<br/>Load PostgreSQL; cache only outside transactions"]
    Aggregate --> StatsData
    StatsData --> Result

    Kind -->|"Public or trending discovery"| Eligible{"Common variant<br/>and outside a transaction?"}
    Eligible -->|"Yes"| RankCache["cached_namespace<br/>scope: discovery<br/>Params include kind, limit and days when relevant"]
    RankCache --> RankHit{"Cached ranked IDs?"}
    RankHit -->|"Yes"| Hydrate["Reload current public rows with in_bulk<br/>Fetch owner and full item_count<br/>Restore cached ID order"]
    RankHit -->|"No"| Rank["Query PostgreSQL for ranked IDs"]
    Eligible -->|"No: bypass cache"| Rank
    Rank -->|"Cache IDs only when eligible"| Hydrate
    Hydrate --> Result
```

### Cache rules

| Data | Scope / parameters | TTL |
| --- | --- | --- |
| Status statistics | `watchlist:<id>` | 60 seconds |
| Public ranking IDs | `discovery`, `kind=public`, `limit` | 5 minutes |
| Trending ranking IDs | `discovery`, `kind=trending`, `days`, `limit` | 15 minutes |

- Prefix: `watchlists:v1`. Namespace generation tokens have a 30-day TTL.
- Public caching is limited to `limit` values `20`, `50`, `100` without
  `exclude_user`; trending additionally requires `days` to be `7` or `30`.
- `cached_namespace()` bypasses both cache reads and writes inside transactions.
- Invalidation replaces a generation token **after commit**. Old cached values
  become unreachable through the new generation and expire naturally.
- Item moves invalidate statistics for both source and destination. Status-only
  saves with explicit `update_fields` invalidate statistics without discovery.
  Saves without explicit fields conservatively invalidate discovery too.
- Model save/delete signals also cover ordinary admin operations and cascades.
  Bulk create/update bypasses signals and requires explicit invalidation.

### Privacy boundary

`visible_to()` allows owners to read their own lists and allows public lists.
Followers-only access requires a current follow and no block in either direction.
The profile-public collection is stricter: `UserService` also enforces profile
privacy and bidirectional blocks. These are intentionally distinct code paths;
public discovery is not automatically subject to the profile-collection policy.
