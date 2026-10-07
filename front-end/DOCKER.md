# Frontend Docker handoff

Production Next.js service, listening on port 3000 as a non-root user.
The image contains standalone server output, public assets, and static chunks;
local `.env` files are excluded. Builds need internet access for npm and Google fonts.

## Integrate into the team's root Compose file

Copy the `frontend` service from `my-app/compose.yaml` into the root
`docker-compose.yml`, changing `build.context` to `./my-app`.
Keep it on the same Compose network as `api` and `nginx` (currently the default
network on `main`). `BACKEND_ORIGIN=http://api:8000` matches the backend service;
do not append `/api/v1` because the existing Next.js proxy adds it.
Optionally add `depends_on: [api]` to the frontend service.

In the existing Nginx HTTPS server, route frontend requests to:

```nginx
location / {
    proxy_pass http://frontend:3000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_buffering off;
}
```

Preserve existing backend locations such as `/api/`, `/admin/`, and backend
static/media routes. `/backend/` must reach Next.js, which proxies API requests.
Nginx should depend on `frontend` with `condition: service_healthy`.
The frontend host port is loopback-only for local checks; remove `ports` when
Nginx is the only entry point. No database, credentials, or TLS bypass belongs
in the frontend container. Keep backend `ALLOWED_HOSTS` configured for `api`.

## Standalone local check

From `my-app`, with a backend reachable from Docker:

```sh
FRONTEND_BACKEND_ORIGIN=http://host.docker.internal:8000 docker compose up --build -d
docker compose ps
curl --fail http://localhost:3000/
docker compose down
```

`host.docker.internal` is provided by Docker Desktop. On Linux, provide a
reachable backend address or configure the host-gateway mapping. The default
`api` hostname only resolves when integrated into the backend's Compose network.
Use the backend's actual HTTP port; for HTTPS, supply a trusted certificate chain.

`FRONTEND_BACKEND_ORIGIN` is a runtime setting (no rebuild needed).
`FRONTEND_PORT` changes the local published port. The health check tests the
frontend only; verify sign-in and media loading against the real backend after
integration. Rebuild after source changes; there are no development bind mounts.
