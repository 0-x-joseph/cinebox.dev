"""Opt-in loopback penetration-test lab. NEVER use for a deployment."""

# ruff: noqa: F403, F405
import json
import os
from copy import deepcopy
from pathlib import Path

# Do not load deployment .env files, even indirectly through core.settings.
os.environ["DJANGO_READ_DOT_ENV_FILE"] = "false"
os.environ.update(
    SECRET_KEY="isolated-local-security-lab-key-not-for-deployment-0123456789",
    ALLOWED_HOSTS="localhost,127.0.0.1",
    DB_HOST="",
    TMDB_API_KEY="local-placeholder",
    TMDB_BASE_URL="http://127.0.0.1:9",
    AI_SERVICE_URL="http://127.0.0.1:9",
    AI_SERVICE_SECRET="isolated-local-security-lab-ai-secret-not-for-deployment",
    GOOGLE_CLIENT_ID="",
    GOOGLE_CLIENT_SECRET="",
    FORTY_TWO_CLIENT_ID="",
    FORTY_TWO_CLIENT_SECRET="",
    AWS_ACCESS_KEY_ID="local-placeholder",
    AWS_SECRET_ACCESS_KEY="local-placeholder",
    SEAWEEDFS_ENDPOINT="http://127.0.0.1:9",
    SEAWEEDFS_PUBLIC_URL="http://127.0.0.1:9",
    DEBUG="false",
    ENVIRONMENT="dev",
    JWT_AUTH_SECURE="false",
    SESSION_COOKIE_SECURE="false",
    ACCOUNT_EMAIL_VERIFICATION="optional",
)

from core.settings import *  # noqa: E402

LAB_DIR = Path(os.environ["CINEBOX_SECURITY_LAB_DIR"]).resolve()
if LAB_DIR.parent != Path("/tmp/opencode") or not LAB_DIR.name.startswith(
    "cinebox-security-"
):
    raise RuntimeError("A dedicated /tmp/opencode/cinebox-security-* lab is required")
LAB_CONFIG = json.loads((LAB_DIR / "config.json").read_text())
SECRET_KEY = LAB_CONFIG["secret_key"]
AI_SERVICE_SECRET = LAB_CONFIG["ai_secret"]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": "security_lab",
        "USER": "security_lab",
        "PASSWORD": LAB_CONFIG["db_password"],
        "HOST": "127.0.0.1",
        "PORT": LAB_CONFIG["postgres_port"],
    }
}
_redis = f"redis://127.0.0.1:{LAB_CONFIG['redis_port']}"
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": f"{_redis}/0",
        "KEY_PREFIX": "security-lab",
    }
}
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [f"{_redis}/1"]},
    }
}
CELERY_BROKER_URL = f"{_redis}/2"
CELERY_RESULT_BACKEND = f"{_redis}/2"
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True
EMAIL_BACKEND = "django.core.mail.backends.filebased.EmailBackend"
EMAIL_FILE_PATH = LAB_DIR / "mail"
DEFAULT_FROM_EMAIL = "security-lab@example.invalid"
CSRF_TRUSTED_ORIGINS = [f"http://127.0.0.1:{LAB_CONFIG['api_port']}"]
CORS_ALLOWED_ORIGINS = CSRF_TRUSTED_ORIGINS
STORAGES = {
    name: {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
        "OPTIONS": {"location": str(LAB_DIR / name)},
    }
    for name in ("default", "gdpr_exports")
}
STORAGES["staticfiles"] = {
    "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
}
STATIC_ROOT = LAB_DIR / "static"
LOGGING = deepcopy(LOGGING)
LOGGING["handlers"]["file"]["filename"] = str(LAB_DIR / "app.log")
