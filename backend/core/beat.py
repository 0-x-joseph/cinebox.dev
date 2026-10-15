"""Beat scheduler progress and container health probe.

Beat does not implement worker control commands. A live PID alone also misses a
stalled scheduler, so write a heartbeat only after each successful scheduler tick.
Compose bounds the sleep between ticks to 30 seconds; the probe allows 90 seconds.
"""

import os
import stat
import sys
import time
from pathlib import Path

from celery.beat import PersistentScheduler
from redis import Redis

BEAT_RUNTIME_DIR = Path(
    os.environ.get(
        "CELERY_BEAT_RUNTIME_DIR",
        str(Path(__file__).resolve().parent.parent / "run" / "celery"),
    )
)
BEAT_PID_FILE = BEAT_RUNTIME_DIR / "celerybeat.pid"
BEAT_HEARTBEAT_FILE = BEAT_RUNTIME_DIR / "celerybeat-heartbeat"
HEARTBEAT_MAX_AGE = 90


def check_runtime_directory():
    """Reject shared/symlinked runtime directories before trusting probe files."""
    info = BEAT_RUNTIME_DIR.lstat()
    if (
        not stat.S_ISDIR(info.st_mode)
        or info.st_uid != os.getuid()
        or info.st_mode & 0o077
    ):
        raise RuntimeError(
            "Beat runtime directory must be owned by this user, mode 0700."
        )


class HeartbeatScheduler(PersistentScheduler):
    def __init__(self, *args, **kwargs):
        BEAT_RUNTIME_DIR.mkdir(mode=0o700, parents=True, exist_ok=True)
        check_runtime_directory()
        super().__init__(*args, **kwargs)

    def tick(self, *args, **kwargs):
        interval = super().tick(*args, **kwargs)
        BEAT_HEARTBEAT_FILE.touch()
        return interval


def check_beat_health():
    check_runtime_directory()
    pid = int(BEAT_PID_FILE.read_text().strip())
    if pid <= 0:
        raise ValueError("Invalid Beat PID.")
    os.kill(pid, 0)
    age = time.time() - BEAT_HEARTBEAT_FILE.stat().st_mtime
    if not 0 <= age <= HEARTBEAT_MAX_AGE:
        raise RuntimeError("Beat scheduler heartbeat is stale.")
    with Redis.from_url(
        os.environ["CELERY_BROKER_URL"],
        socket_connect_timeout=2,
        socket_timeout=2,
    ) as broker:
        if not broker.ping():
            raise RuntimeError("Beat cannot reach its broker.")


if __name__ == "__main__":
    try:
        check_beat_health()
    except Exception as exc:
        print(f"Beat health check failed: {exc}", file=sys.stderr)
        sys.exit(1)
