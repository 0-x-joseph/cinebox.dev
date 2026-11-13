#!/bin/sh
set -eu
cd "$(dirname "$0")/.."

case "${1-}" in
    -h|--help)
        cat <<'HELP'
Usage: sh scripts/test-backend.sh [Django test labels/options]

Runs tests using disposable PostgreSQL 16 and Redis 7 containers.
Requires Linux, a local Docker daemon and backend/.venv dependencies.
Uses host networking with random loopback ports, without Docker port publishing.
Set TEST_PYTHON to select another interpreter. All test arguments are forwarded.
Containers and volumes are removed on exit, including with --keepdb.
HELP
        exit 0
        ;;
esac

exec "${TEST_PYTHON:-.venv/bin/python}" - "$@" <<'PY'
import os
import signal
import socket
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


def interrupted(signum, frame):
    raise SystemExit(128 + signum)


def main():
    run_id = uuid.uuid4().hex
    label = f"ft-transcendence.test-run={run_id}"
    password = uuid.uuid4().hex
    test_process = None
    for signum in (signal.SIGHUP, signal.SIGINT, signal.SIGTERM):
        signal.signal(signum, interrupted)

    try:
        print("Starting isolated PostgreSQL and Redis...", flush=True)
        with socket.socket() as postgres_socket, socket.socket() as redis_socket:
            postgres_socket.bind(("127.0.0.1", 0))
            redis_socket.bind(("127.0.0.1", 0))
            postgres_port = str(postgres_socket.getsockname()[1])
            redis_port = str(redis_socket.getsockname()[1])
            postgres = docker(
                "create", "--name", f"backend-test-postgres-{run_id}", "--label", label,
                "--network", "host", "--tmpfs", "/var/lib/postgresql/data:rw",
                "--env", "POSTGRES_USER=backend_tests",
                "--env", "POSTGRES_DB=backend_tests",
                "--env", f"POSTGRES_PASSWORD={password}", "postgres:16-alpine",
                "postgres", "-c", "listen_addresses=127.0.0.1", "-p", postgres_port,
            )
            redis = docker(
                "create", "--name", f"backend-test-redis-{run_id}", "--label", label,
                "--network", "host", "--tmpfs", "/data:rw", "redis:7-alpine",
                "redis-server", "--bind", "127.0.0.1", "--port", redis_port,
                "--save", "", "--appendonly", "no", "--requirepass", password,
                "--maxmemory-policy", "noeviction",
            )
        docker("start", postgres, redis)
        wait_ready(postgres, "PostgreSQL", "pg_isready", "-h", "127.0.0.1", "-p",
                   postgres_port, "-U", "backend_tests", "-d", "backend_tests")
        wait_ready(
            redis, "Redis", "redis-cli", "-h", "127.0.0.1", "-p", redis_port,
            "--no-auth-warning", "-a", password, "ping",
        )
        redis_url = f"redis://:{password}@127.0.0.1:{redis_port}"

        env = os.environ | {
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
        }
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
