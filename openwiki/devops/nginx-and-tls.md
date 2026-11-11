---
type: reference
title: Nginx Edge and TLS
description: Nginx image/config/entrypoint — HTTP-to-HTTPS redirect, self-signed TLS bootstrap, every location/upstream, headers, timeouts, SSE/WebSocket behavior, static and object-storage routing, and exposure boundaries.
tags: [devops, nginx, tls, reverse-proxy, sse, websocket]
verified:
  - by: openwiki/0.7.2
    at: 2026-11-10T23:48:54.228Z
sources:
  - id: openwiki-source-95b448254fe546d1ba9c9ca4
    resource: repo://backend/apps/chat/middleware.py
  - id: openwiki-source-701a782de38eaaa9423bd9ff
    resource: repo://infrastructure/nginx/Dockerfile
  - id: openwiki-source-013cdca54feb2b95f7b5520b
    resource: repo://infrastructure/nginx/entrypoint.sh
  - id: openwiki-source-00b3214d059d7a24dca31843
    resource: repo://infrastructure/nginx/nginx.conf
  - id: openwiki-source-62ef6c1127c2a48885b676d5
    resource: repo://monitoring/prometheus/prometheus.yml
generated: { by: "opencode", at: "2026-11-10T23:48:54.228Z" }
---

# Nginx Edge and TLS

The `nginx` service is the only public entry point. It terminates TLS on 443, redirects port 80 to HTTPS, routes API,
admin, WebSocket, static/avatar, object-storage, and frontend traffic, and applies a 10 MB request-body limit. The image is
`nginx:1.27-alpine` plus OpenSSL; the config is `infrastructure/nginx/nginx.conf`.

## TLS bootstrap

`infrastructure/nginx/entrypoint.sh`:

1. Creates `/etc/nginx/certs`.
2. If `tls.crt` or `tls.key` is missing, generates a 2048-bit RSA self-signed certificate valid 365 days with
   `CN=localhost` and SAN `DNS:localhost, IP:127.0.0.1`.
3. Starts `nginx -g "daemon off;"`.

There is no automatic renewal and no ACME integration. A real deployment must mount a trusted certificate/key or replace
the entrypoint path. The Compose `certs` volume persists the generated files.

The TLS server listens on 443 with `ssl_protocols TLSv1.2 TLSv1.3`; no explicit cipher list, OCSP stapling, or HTTP/2
directive is configured. `Strict-Transport-Security "max-age=31536000"` is added to HTTPS responses.

## HTTP → HTTPS

Port 80 returns `301 https://$host$request_uri`, preserving path and query. Compose publishes `8080:80` and `443:443`;
there is no separate plain-HTTP API entry.

## Locations

| Location | Upstream | Behavior |
|---|---|---|
| `^~ /static/` | `object-storage:8333` | Rewrites `/static/<path>` → `/cinebox-media/static/<path>`; `access_log off`, `expires 7d`, `Cache-Control: public` |
| `^~ /avatars/` | `object-storage:8333` | Rewrites to `/cinebox-media/avatars/<path>`; `access_log off`, `expires 30d`, `Cache-Control: public` |
| `/ws/` | `api:8000` | HTTP/1.1 upgrade, `Upgrade`/`Connection` mapping, 3600 s read/send timeouts |
| `^~ /api/v1/ai/` | `api:8000` | `proxy_buffering off`, `proxy_cache off`, 3600 s read/send timeouts (SSE) |
| `^~ /api/` | `api:8000` | Standard proxy (60 s nginx defaults) |
| `^~ /admin/` | `api:8000` | Django admin + dj-control-room |
| `^~ /cinebox-media/` | `object-storage:8333` | Direct bucket path for media/presigned downloads |
| `/` | `front-end:3000` | Next.js pages and route handlers |

All proxied locations set `Host`, `X-Real-IP`, `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Forwarded-Host` (except
`/cinebox-media/`, which sets Host and proto only). Django trusts the forwarded proto/host because nginx overwrites them
on inbound traffic.

`resolver 127.0.0.11 valid=10s ipv6=off` resolves service names at request time, so API/frontend restarts do not require
an nginx reload. `client_max_body_size` is 10 MB.

## Why `/api/v1/ai/` is special

Chat is SSE. If nginx buffers the upstream response, tokens arrive in bursts or only at the end. The location disables
`proxy_buffering` and `proxy_cache` and extends read/send timeouts to one hour. Django also returns
`X-Accel-Buffering: no` on the streaming response, and the Next proxy reasserts `cache-control: no-cache, no-transform`
and `x-accel-buffering: no`. The full path is nginx → Django relay → Next route handler → browser.

## WebSocket upgrade

`map $http_upgrade $connection_upgrade` maps an `Upgrade` request to `upgrade` and no header to `close`. The `/ws/`
location sets both headers, so the Channels handshake survives. Timeouts are one hour for long-lived chat/presence
sockets.

The nginx comment says the JWT travels in `Sec-WebSocket-Protocol`; the backend middleware actually reads the
`access-token` **cookie**. nginx forwards `Sec-WebSocket-Protocol` implicitly as a normal header, but it is not the auth
mechanism. Query-string tokens are rejected by Django.

## Static and object storage

- `/static/` and `/avatars/` rewrite into the `cinebox-media` bucket and are public; the bucket policy grants anonymous
  reads only on those prefixes.
- `/cinebox-media/` exposes the bucket path directly; this is used by public media URLs and by presigned GDPR downloads.
  A presigned URL still carries its own signature/expiry; the prefix is not publicly listable.
- Admin/Swagger assets are collected to the shared `staticfiles` volume/S3 and served through `/static/`.

## Exposure boundaries

- nginx is the only service publishing 443/8080.
- `/metrics` is **not** routed by nginx; Prometheus scrapes `api:8000/metrics` and `ai-api:8000/metrics` on the Compose
  network.
- `/api/`, `/admin/`, `/ws/`, and `/` are public through nginx; `/cinebox-media/` is public for object reads.
- Prometheus/Grafana/Alertmanager/Kibana/Elasticsearch/Logstash/SeaweedFS bind to loopback in Compose.
- There is no custom 502/504 error page; upstream failures return nginx’s default response.
- `/admin` without the trailing slash falls through to the frontend location, not the API admin location.

## Failure behavior

| Symptom | Likely nginx cause |
|---|---|
| 502 on all API calls | `api` container down/unhealthy or DNS resolution failing |
| 504 on chat | upstream/AI timeout beyond 3600 s or proxy buffering misconfigured |
| WebSocket closes immediately | missing upgrade headers or backend 4401 auth failure |
| Static/avatar 403 | bucket policy/identity, not nginx; verify public prefixes |
| Large upload 413 | `client_max_body_size` 10 MB |
| Browser TLS warning | expected self-signed localhost cert; install a trusted cert for real use |
| `/metrics` 404 through nginx | intentional; scrape the service network directly |

## Related pages

- [Compose Topology and Startup](compose-topology.md)
- [Object Storage and Seed Data](storage-and-seeds.md)
- [Runbooks, Backup, and Recovery](runbooks-and-backup.md)
- [Deployment and Infrastructure](../architecture/infrastructure.md)
