"""Start a disposable real HTTP/WS API with isolated PostgreSQL and Redis.

Run: .venv/bin/python scripts/security_lab.py [--port 18765]
Stop with Ctrl-C or SIGTERM to this launcher. Only its own containers are stopped.
"""

import argparse
import json
import os
import secrets
import signal
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=18765)
    args = parser.parse_args()
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", args.port))
    runtime = Path(tempfile.mkdtemp(prefix="cinebox-security-", dir="/tmp/opencode"))
    runtime.chmod(0o700)
    label = runtime.name
    config = {
        "api_port": args.port,
        "db_password": secrets.token_urlsafe(24),
        "secret_key": secrets.token_urlsafe(48),
        "ai_secret": secrets.token_urlsafe(48),
        "postgres_container": f"{label}-pg",
        "redis_container": f"{label}-redis",
    }
    containers = []
    server = None

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGTERM, stop)
    try:
        docker(
            "run",
            "-d",
            "--rm",
            "--name",
            config["postgres_container"],
            "--label",
            "cinebox.security-lab=true",
            "-p",
            "127.0.0.1::5432",
            "--tmpfs",
            "/var/lib/postgresql/data:rw",
            "-e",
            "POSTGRES_DB=security_lab",
            "-e",
            "POSTGRES_USER=security_lab",
            "-e",
            f"POSTGRES_PASSWORD={config['db_password']}",
            "postgres:16-alpine",
        )
        containers.append(config["postgres_container"])
        docker(
            "run",
            "-d",
            "--rm",
            "--name",
            config["redis_container"],
            "--label",
            "cinebox.security-lab=true",
            "-p",
            "127.0.0.1::6379",
            "redis:7-alpine",
            "redis-server",
            "--save",
            "",
            "--appendonly",
            "no",
        )
        containers.append(config["redis_container"])
        for key, container, port in (
            ("postgres_port", config["postgres_container"], "5432/tcp"),
            ("redis_port", config["redis_container"], "6379/tcp"),
        ):
            config[key] = int(docker("port", container, port).rsplit(":", 1)[1])
        (runtime / "config.json").write_text(json.dumps(config, indent=2))
        (runtime / "launcher.pid").write_text(str(os.getpid()))
        env = {
            **os.environ,
            "DJANGO_SETTINGS_MODULE": "scripts.security_lab_settings",
            "CINEBOX_SECURITY_LAB_DIR": str(runtime),
            "PYTHONPATH": str(ROOT),
        }
        for _ in range(60):
            ready = subprocess.run(
                [
                    "docker",
                    "exec",
                    config["postgres_container"],
                    "pg_isready",
                    "-U",
                    "security_lab",
                    "-d",
                    "security_lab",
                ],
                capture_output=True,
            )
            if ready.returncode == 0:
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Lab PostgreSQL did not become ready")
        subprocess.run(
            [sys.executable, "manage.py", "migrate", "--noinput"],
            cwd=ROOT,
            env=env,
            check=True,
        )
        # Local catalog fixture only. Test accounts/resources are created over HTTP.
        subprocess.run(
            [
                sys.executable,
                "manage.py",
                "shell",
                "-c",
                "from apps.media.models import Media; "
                "Media.objects.create(tmdb_id=990001, media_type='movie', "
                "title='Security Lab Fixture', overview='Synthetic local fixture', "
                "release_date='2026-01-01', vote_average=7.0)",
            ],
            cwd=ROOT,
            env=env,
            check=True,
        )
        print(
            json.dumps(
                {"runtime": str(runtime), "url": f"http://127.0.0.1:{args.port}"}
            ),
            flush=True,
        )
        server = subprocess.Popen(
            [
                str(ROOT / ".venv/bin/daphne"),
                "-v",
                "0",
                "-b",
                "127.0.0.1",
                "-p",
                str(args.port),
                "core.asgi:application",
            ],
            cwd=ROOT,
            env=env,
        )
        (runtime / "server.pid").write_text(str(server.pid))
        return server.wait()
    except KeyboardInterrupt:
        return 0
    finally:
        signal.signal(signal.SIGTERM, signal.SIG_IGN)
        if server is not None and server.poll() is None:
            server.terminate()
            try:
                server.wait(timeout=10)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()
        for container in reversed(containers):
            subprocess.run(["docker", "stop", container], capture_output=True)


if __name__ == "__main__":
    sys.exit(main())
