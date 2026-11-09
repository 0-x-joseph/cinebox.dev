#!/bin/sh
# One test entry point; no Compose stack, deployment .env, or persistent database.
set -eu
cd "$(dirname "$0")/.."

case "${1-}" in
    -h|--help)
        cat <<'HELP'
Usage: sh scripts/test-backend.sh [Django test labels/options]

Starts disposable PostgreSQL 16 and Redis 7 containers on random loopback ports,
runs Django tests with test-only settings, then removes its containers and volumes.
Requires a local Docker daemon and backend/.venv with project dependencies.
Set TEST_PYTHON to use another Python interpreter. The first run may pull images.

Examples:
  sh scripts/test-backend.sh
  sh scripts/test-backend.sh apps.watchlists
  sh scripts/test-backend.sh apps.chat.tests.PresenceRedisIntegrationTests
  sh scripts/test-backend.sh --parallel 4

All test arguments are forwarded to manage.py test. Databases are always disposable,
even with --keepdb. Existing application services are not used or stopped.
HELP
        exit 0
        ;;
esac

PYTHON=${TEST_PYTHON:-.venv/bin/python}
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "Python not found: $PYTHON. Install project dependencies or set TEST_PYTHON." >&2
    exit 1
fi

# Python supervises containers/signals; Django runs as a separate manage.py process
# so Python 3.14's parallel-test workers never re-execute this setup code.
exec "$PYTHON" - "$@" <<'PY'
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def wait_ready(container, label, *command):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        result = subprocess.run(
            ["docker", "exec", container, *command],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
        )
        if result.returncode == 0:
            return
        time.sleep(0.5)
    subprocess.run(["docker", "logs", container], check=False)
    raise RuntimeError(f"{label} did not become ready within 60 seconds.")


def host_port(container, port):
    info = json.loads(docker("inspect", container))[0]
    return info["NetworkSettings"]["Ports"][f"{port}/tcp"][0]["HostPort"]


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


def main():
    if not shutil.which("docker"):
        raise RuntimeError("Docker is required to start the test dependencies.")
    for module in ("django", "psycopg", "redis"):
        if importlib.util.find_spec(module) is None:
            raise RuntimeError(
                f"Missing Python dependency: {module}. "
                "Install project dependencies first."
            )
    docker("info", "--format", "{{.ServerVersion}}")

    run_id = uuid.uuid4().hex
    label = f"ft-transcendence.test-run={run_id}"
    password = uuid.uuid4().hex
    test_process = None
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, interrupted)

    try:
        print("Starting isolated PostgreSQL and Redis...", flush=True)
        postgres = docker(
            "create", "--name", f"backend-test-postgres-{run_id}", "--label", label,
            "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data:rw",
            "--env", "POSTGRES_USER=backend_tests",
            "--env", "POSTGRES_DB=backend_tests",
            "--env", f"POSTGRES_PASSWORD={password}", "postgres:16-alpine",
        )
        redis = docker(
            "create", "--name", f"backend-test-redis-{run_id}", "--label", label,
            "--publish", "127.0.0.1::6379", "--tmpfs", "/data:rw", "redis:7-alpine",
            "redis-server", "--save", "", "--appendonly", "no",
            "--requirepass", password, "--maxmemory-policy", "noeviction",
        )
        docker("start", postgres, redis)
        wait_ready(postgres, "PostgreSQL", "pg_isready", "-h", "127.0.0.1",
                   "-U", "backend_tests", "-d", "backend_tests")
        wait_ready(
            redis, "Redis", "redis-cli", "--no-auth-warning", "-a", password, "ping",
        )
        postgres_port, redis_port = host_port(postgres, 5432), host_port(redis, 6379)
        redis_url = f"redis://:{password}@127.0.0.1:{redis_port}"

        env = os.environ.copy()
        env.update({
            "DJANGO_SETTINGS_MODULE": "core.settings",
            "DJANGO_READ_DOT_ENV_FILE": "false",
            "PYTHONDONTWRITEBYTECODE": "1",
            "SECRET_KEY": "isolated-backend-tests-only-012345678901234567890123456789",
            "DEBUG": "false", "ENVIRONMENT": "dev",
            "ALLOWED_HOSTS": "localhost,127.0.0.1,testserver",
            "DB_HOST": "127.0.0.1", "DB_PORT": postgres_port,
            "DB_NAME": "backend_tests", "DB_USER": "backend_tests",
            "DB_PASSWORD": password,
            "REDIS_CHANNEL_URL": f"{redis_url}/0",
            "PRESENCE_REDIS_URL": f"{redis_url}/0",
            "REDIS_CACHE_URL": f"{redis_url}/1",
            "CELERY_BROKER_URL": f"{redis_url}/2",
            "ACCOUNT_EMAIL_VERIFICATION": "optional",
            "SESSION_COOKIE_SECURE": "true", "JWT_AUTH_SECURE": "true",
            "TMDB_API_KEY": "test-placeholder", "TMDB_BASE_URL": "http://127.0.0.1:9",
            "AI_SERVICE_URL": "http://127.0.0.1:9",
            "AI_SERVICE_SECRET": "isolated-backend-test-ai-secret-only",
            "EMAIL_HOST": "127.0.0.1", "EMAIL_PORT": "9",
            "EMAIL_HOST_USER": "", "EMAIL_HOST_PASSWORD": "",
            "EMAIL_USE_TLS": "false", "EMAIL_USE_SSL": "false",
            "GOOGLE_CLIENT_ID": "", "GOOGLE_CLIENT_SECRET": "",
            "FORTY_TWO_CLIENT_ID": "", "FORTY_TWO_CLIENT_SECRET": "",
            "AWS_ACCESS_KEY_ID": "test-placeholder",
            "AWS_SECRET_ACCESS_KEY": "test-placeholder",
            "AWS_STORAGE_BUCKET_NAME": "backend-tests",
            "AWS_S3_REGION_NAME": "us-east-1",
            "AWS_EC2_METADATA_DISABLED": "true",
            "SEAWEEDFS_ENDPOINT": "http://127.0.0.1:9",
            "SEAWEEDFS_PUBLIC_URL": "http://127.0.0.1:9",
            "SEAWEEDFS_ASSET_HOST": "localhost",
            "NO_PROXY": "localhost,127.0.0.1",
        })
        print(
            f"Dependencies ready: PostgreSQL 127.0.0.1:{postgres_port}; "
            f"Redis 127.0.0.1:{redis_port}", flush=True,
        )
        test_process = subprocess.Popen(
            [sys.executable, "manage.py", "test", "--noinput", *sys.argv[1:]],
            env=env, start_new_session=True,
        )
        result = test_process.wait()
        return result if result >= 0 else 128 - result
    finally:
        for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
            signal.signal(signum, signal.SIG_IGN)
        if test_process is not None and test_process.poll() is None:
            os.killpg(test_process.pid, signal.SIGTERM)
            try:
                test_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                os.killpg(test_process.pid, signal.SIGKILL)
                test_process.wait()
        print("Removing this run's test containers...", flush=True)
        # The unique label also finds containers created just before an interruption.
        try:
            owned = docker(
                "ps", "--all", "--quiet", "--filter", f"label={label}",
            ).split()
            if owned:
                subprocess.run(
                    ["docker", "rm", "--force", "--volumes", *owned],
                    stdout=subprocess.DEVNULL, check=True, timeout=30,
                )
        except (subprocess.SubprocessError, OSError) as exc:
            print(
                f"Cleanup failed; inspect containers labelled {label}: {exc}",
                file=sys.stderr,
            )


try:
    raise SystemExit(main())
except (RuntimeError, subprocess.SubprocessError, OSError) as exc:
    print(f"Test setup failed: {exc}", file=sys.stderr)
    raise SystemExit(1)
PY
