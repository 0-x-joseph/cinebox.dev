#!/bin/sh
# Run from any directory. Never use deployment credentials or the existing DB.
set -eu
cd "$(dirname "$0")/.."

case "${1-}" in
    ''|-*)
        set -- apps.authentication.tests.test_security_hardening \
            apps.chat.tests.ChatConsumerTests apps.chat.tests.PresenceConsumerTests \
            apps.social.tests.test_security "$@"
        ;;
esac

exec env \
    DJANGO_READ_DOT_ENV_FILE=false \
    DB_HOST='' \
    SECRET_KEY='local-security-tests-only-012345678901234567890123456789' \
    ALLOWED_HOSTS='localhost,127.0.0.1,testserver' \
    DEBUG=false ENVIRONMENT=dev ACCOUNT_EMAIL_VERIFICATION=optional \
    SESSION_COOKIE_SECURE=true JWT_AUTH_SECURE=true \
    TMDB_API_KEY=local-placeholder TMDB_BASE_URL='http://127.0.0.1:9' \
    AI_SERVICE_URL='http://127.0.0.1:9' \
    AI_SERVICE_SECRET='local-security-test-ai-secret-only' \
    CELERY_BROKER_URL='redis://127.0.0.1:9/0' \
    EMAIL_HOST=127.0.0.1 EMAIL_PORT=9 EMAIL_HOST_USER='' EMAIL_HOST_PASSWORD='' \
    GOOGLE_CLIENT_ID='' GOOGLE_CLIENT_SECRET='' \
    FORTY_TWO_CLIENT_ID='' FORTY_TWO_CLIENT_SECRET='' \
    AWS_ACCESS_KEY_ID=local-placeholder AWS_SECRET_ACCESS_KEY=local-placeholder \
    SEAWEEDFS_ENDPOINT='http://127.0.0.1:9' SEAWEEDFS_PUBLIC_URL='http://127.0.0.1:9' \
    .venv/bin/python manage.py test --noinput "$@"
