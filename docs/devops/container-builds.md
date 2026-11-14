# Container builds and runtime roles

These notes describe the repository Dockerfiles. Run commands from the repository root. This is a source review,
not a claim that every image has been rebuilt or every recovery path tested.

## Backend

Source: [Dockerfile](../../backend/docker/Dockerfile).

- Uses Python 3.14 slim and Poetry-managed dependencies.
- Runs as the non-root `app` user; runtime/log directories are created with appropriate ownership.
- The same image has four roles: migrations/bootstrap, Daphne HTTP/WebSocket API, Celery worker and Celery Beat.
  Compose selects their commands. Four runtime roles do not mean four independently designed microservices.
- Role-specific health checks belong in Compose: worker and Beat do not serve the API HTTP readiness endpoint.

## Frontend

Source: [Dockerfile](../../front-end/Dockerfile).

- The builder installs dependencies with `npm ci` and runs the Next.js production build.
- A separate runtime stage copies the standalone server, static output and public assets.
- The final container runs `node server.js` as the non-root `node` user on port 3000.
- Multi-stage copying avoids carrying the whole build workspace into the runtime image.
- `BACKEND_ORIGIN` is a server-side address used by the Next.js proxy, not a browser-reachable container hostname.

## AI

Source: [Dockerfile](../../apps/ai/Dockerfile).

- Uses Python 3.11 builder/runtime stages, with dependencies installed into a copied virtual environment.
- CPU-only PyTorch avoids shipping the much larger CUDA stack for this CPU deployment.
- Text and CLIP embedding models are downloaded during image build so normal startup can use cached models offline.
- Runs Uvicorn as non-root `appuser`. Its image healthcheck calls `/health/ready` every ten seconds.
- Model weights increase image size and build/download cost. Cached embedding weights do not remove the need for
  provider credentials and network access for live Gemini/Groq generation.

## Nginx

Source: [Dockerfile](../../infrastructure/nginx/Dockerfile).

- Uses nginx Alpine plus OpenSSL and the repository configuration/entrypoint.
- Generates a localhost self-signed certificate only when the persisted certificate/key is missing.
- Certificate persistence is not renewal; expired certificates need replacement.

## Explain these distinctions during evaluation

| Concept | Meaning here |
|---|---|
| Image | Built filesystem and default process configuration |
| Container | Running instance of an image |
| Named volume | Docker-managed persistent data, removed by `down -v` |
| Bind mount | Host path mapped into a container; AI PostgreSQL directories survive `down -v` |
| Healthcheck | Periodically reports health; an unhealthy state alone does not restart a running container |
| Dependency condition | Controls initial startup ordering; not continuous orchestration of dependency failures |
| Restart policy | Restarts a process/container after exit according to policy; not a readiness probe |
| Build versus publish | Local Compose builds images; CI publishes images to GHCR |

## Coverage limits

Root Beat health is disabled. Nginx has no own healthcheck. Exporters cover both PostgreSQL instances and three of the
four Redis instances. No Docker/container resource exporter is configured, so process metrics are not container metrics.
These are implementation boundaries, not features that documentation alone can resolve.
