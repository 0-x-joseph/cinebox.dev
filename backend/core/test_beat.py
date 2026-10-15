import os
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from django.test import SimpleTestCase

from core import beat


class BeatRuntimeTests(SimpleTestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.directory = Path(temp.name) / "celery"
        self.directory.mkdir(mode=0o700)
        self.pid_file = self.directory / "celerybeat.pid"
        self.heartbeat_file = self.directory / "celerybeat-heartbeat"
        for name, value in (
            ("BEAT_RUNTIME_DIR", self.directory),
            ("BEAT_PID_FILE", self.pid_file),
            ("BEAT_HEARTBEAT_FILE", self.heartbeat_file),
        ):
            replacement = patch.object(beat, name, value)
            replacement.start()
            self.addCleanup(replacement.stop)

    def prime_probe(self):
        self.pid_file.write_text(str(os.getpid()))
        self.heartbeat_file.touch()

    def test_private_runtime_directory_is_accepted(self):
        beat.check_runtime_directory()

    def test_group_or_world_access_is_rejected(self):
        for mode in (0o755, 0o750, 0o707):
            with self.subTest(mode=mode):
                self.directory.chmod(mode)
                with self.assertRaisesRegex(RuntimeError, "mode 0700"):
                    beat.check_runtime_directory()

    def test_directory_owned_by_another_uid_is_rejected(self):
        with patch("core.beat.os.getuid", return_value=os.getuid() + 1):
            with self.assertRaisesRegex(RuntimeError, "owned by this user"):
                beat.check_runtime_directory()

    def test_symlinked_runtime_directory_is_rejected(self):
        link = self.directory.parent / "symlink"
        link.symlink_to(self.directory, target_is_directory=True)
        with patch.object(beat, "BEAT_RUNTIME_DIR", link):
            with self.assertRaisesRegex(RuntimeError, "mode 0700"):
                beat.check_runtime_directory()

    def test_scheduler_creates_private_runtime_directory(self):
        self.directory.rmdir()
        with patch.object(beat.PersistentScheduler, "__init__", return_value=None):
            beat.HeartbeatScheduler()
        self.assertEqual(self.directory.stat().st_mode & 0o777, 0o700)

    def test_tick_only_touches_heartbeat_after_success(self):
        scheduler = beat.HeartbeatScheduler.__new__(beat.HeartbeatScheduler)
        with patch.object(beat.PersistentScheduler, "tick", return_value=30):
            self.assertEqual(scheduler.tick(), 30)
        self.assertTrue(self.heartbeat_file.exists())
        self.heartbeat_file.unlink()
        with patch.object(
            beat.PersistentScheduler, "tick", side_effect=RuntimeError("broker down")
        ):
            with self.assertRaisesRegex(RuntimeError, "broker down"):
                scheduler.tick()
        self.assertFalse(self.heartbeat_file.exists())

    @patch("core.beat.Redis.from_url")
    def test_healthy_probe_checks_pid_heartbeat_and_broker(self, redis):
        self.prime_probe()
        with patch.dict(os.environ, {"CELERY_BROKER_URL": "redis://localhost:6379/0"}):
            beat.check_beat_health()
        redis.return_value.__enter__.return_value.ping.assert_called_once_with()
        redis.assert_called_once_with(
            "redis://localhost:6379/0", socket_connect_timeout=2, socket_timeout=2
        )

    @patch("core.beat.Redis.from_url")
    def test_stale_heartbeat_fails_before_broker_probe(self, redis):
        self.prime_probe()
        old = time.time() - beat.HEARTBEAT_MAX_AGE - 5
        os.utime(self.heartbeat_file, (old, old))
        with self.assertRaisesRegex(RuntimeError, "heartbeat is stale"):
            beat.check_beat_health()
        redis.assert_not_called()

    def test_nonpositive_pid_is_rejected(self):
        self.pid_file.write_text("0")
        with self.assertRaisesRegex(ValueError, "Invalid Beat PID"):
            beat.check_beat_health()
