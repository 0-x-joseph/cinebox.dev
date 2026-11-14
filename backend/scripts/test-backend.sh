#!/usr/bin/env bash
set -euo pipefail
# Keep setsid's PID equal to the process group we track for interruption cleanup.
set +m
cd "$(dirname "$0")/.."

case "${1-}" in
    -h|--help)
        cat <<'HELP'
Usage: bash scripts/test-backend.sh [Django test labels/options]

Runs tests using disposable PostgreSQL 16 and Redis 7 containers.
Requires Linux, Bash, Docker, ss, setsid, GNU coreutils and backend/.venv dependencies.
Uses host networking with random loopback ports, without Docker port publishing.
All test arguments are forwarded to manage.py test --noinput.
Containers and volumes are removed on exit, including with --keepdb.

Options (environment variables):
  TEST_PYTHON    Python executable (default: .venv/bin/python).
  TEST_CHECKS   Set to 1 to run system checks, migration-drift checks and migrations.
  TEST_COVERAGE Set to 1 to erase old coverage data and collect parallel coverage.

Example (same checks as CI):
  TEST_CHECKS=1 TEST_COVERAGE=1 bash scripts/test-backend.sh --parallel 8
  .venv/bin/python -m coverage combine
  .venv/bin/python -m coverage report
HELP
        exit 0
        ;;
esac

fail() {
    printf '%s\n' "$*" >&2
    exit 1
}

test_python=${TEST_PYTHON:-.venv/bin/python}
test_checks=${TEST_CHECKS:-0}
test_coverage=${TEST_COVERAGE:-0}
[[ $test_checks == 0 || $test_checks == 1 ]] || fail 'TEST_CHECKS must be 0 or 1.'
[[ $test_coverage == 0 || $test_coverage == 1 ]] || fail 'TEST_COVERAGE must be 0 or 1.'
[[ $(uname -s) == Linux ]] || fail 'This script requires Linux host networking.'
for command in docker ss shuf setsid timeout; do
    command -v "$command" >/dev/null || fail "Required command not found: $command"
done
command -v "$test_python" >/dev/null || fail "Python executable not found: $test_python"

read -r run_id < /proc/sys/kernel/random/uuid
read -r password < /proc/sys/kernel/random/uuid
run_id=${run_id//-/}
password=${password//-/}
label="ft-transcendence.test-run=$run_id"
postgres="backend-test-postgres-$run_id"
redis="backend-test-redis-$run_id"
child_pid=

cleanup() {
    local status=$? owned deadline
    local -a containers=()
    trap - EXIT
    trap '' HUP INT TERM

    if [[ -n $child_pid ]]; then
        # Include Django's parallel workers, not just the parent interpreter.
        kill -TERM -- "-$child_pid" "$child_pid" 2>/dev/null || true
        deadline=$((SECONDS + 5))
        while kill -0 -- "-$child_pid" 2>/dev/null && (( SECONDS < deadline )); do
            sleep 0.1
        done
        kill -KILL -- "-$child_pid" "$child_pid" 2>/dev/null || true
        wait "$child_pid" 2>/dev/null || true
    fi

    printf '%s\n' "Removing this run's test containers..."
    if owned=$(timeout --kill-after=2s 10s docker ps --all --quiet --filter "label=$label"); then
        if [[ -n $owned ]]; then
            mapfile -t containers <<< "$owned"
            timeout --kill-after=2s 30s docker rm --force --volumes "${containers[@]}" >/dev/null ||
                printf 'Cleanup failed; inspect containers labelled %s\n' "$label" >&2
        fi
    else
        printf 'Cleanup failed; inspect containers labelled %s\n' "$label" >&2
    fi
    exit "$status"
}

trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

run_command() {
    local status=0
    # Waiting on a background process lets Bash handle signals immediately.
    setsid "$@" &
    child_pid=$!
    wait "$child_pid" || status=$?
    child_pid=
    return "$status"
}

pick_port() {
    local port sockets attempt
    for ((attempt = 0; attempt < 100; attempt++)); do
        port=$(shuf -i 20000-60999 -n 1) || return 1
        sockets=$(ss -Htan "sport = :$port") || return 1
        if [[ $port != "${1:-}" && -z $sockets ]]; then
            printf '%s\n' "$port"
            return
        fi
    done
    fail 'Could not find an unused TCP port.'
}

wait_ready() {
    local container=$1 service=$2 deadline=$((SECONDS + 60))
    shift 2
    while (( SECONDS < deadline )); do
        if [[ $(timeout --kill-after=1s 5s docker inspect --format '{{.State.Running}}' "$container") != true ]]; then
            timeout --kill-after=1s 5s docker logs "$container" >&2 || true
            fail "$service stopped before becoming ready."
        fi
        if timeout --kill-after=1s 5s docker exec "$container" "$@" >/dev/null 2>&1; then
            return
        fi
        sleep 0.5
    done
    timeout --kill-after=1s 5s docker logs "$container" >&2 || true
    fail "$service did not become ready within 60 seconds."
}

if [[ $test_coverage == 1 ]]; then
    run_command "$test_python" -m coverage erase
fi

printf '%s\n' 'Starting isolated PostgreSQL and Redis...'
postgres_port=$(pick_port)
redis_port=$(pick_port "$postgres_port")
run_command docker create --name "$postgres" --label "$label" \
    --network host --tmpfs /var/lib/postgresql/data:rw \
    --env POSTGRES_USER=backend_tests --env POSTGRES_DB=backend_tests \
    --env "POSTGRES_PASSWORD=$password" postgres:16-alpine \
    postgres -c listen_addresses=127.0.0.1 -p "$postgres_port" >/dev/null
run_command docker create --name "$redis" --label "$label" \
    --network host --tmpfs /data:rw redis:7-alpine \
    redis-server --bind 127.0.0.1 --port "$redis_port" \
    --save '' --appendonly no --requirepass "$password" \
    --maxmemory-policy noeviction >/dev/null
run_command docker start "$postgres" "$redis" >/dev/null
# Authenticate probes so a port claimed by another process cannot pass readiness.
wait_ready "$postgres" PostgreSQL env "PGPASSWORD=$password" \
    psql -h 127.0.0.1 -p "$postgres_port" -U backend_tests -d backend_tests \
    --no-password -tAc 'SELECT 1'
wait_ready "$redis" Redis redis-cli -h 127.0.0.1 -p "$redis_port" \
    --no-auth-warning -a "$password" -e ping
redis_url="redis://:$password@127.0.0.1:$redis_port"

export DJANGO_SETTINGS_MODULE=core.settings
export DJANGO_READ_DOT_ENV_FILE=false PYTHONDONTWRITEBYTECODE=1
export SECRET_KEY=isolated-backend-tests-only-012345678901234567890123456789
export DEBUG=false ENVIRONMENT=dev ALLOWED_HOSTS=localhost,127.0.0.1,testserver
export DB_HOST=127.0.0.1 DB_PORT="$postgres_port"
export DB_NAME=backend_tests DB_USER=backend_tests DB_PASSWORD="$password"
export REDIS_CHANNEL_URL="$redis_url/0" PRESENCE_REDIS_URL="$redis_url/0"
export REDIS_CACHE_URL="$redis_url/1" CELERY_BROKER_URL="$redis_url/2"
export ACCOUNT_EMAIL_VERIFICATION=optional SESSION_COOKIE_SECURE=true JWT_AUTH_SECURE=true
export TMDB_API_KEY=test-placeholder TMDB_BASE_URL=http://127.0.0.1:9
export AI_SERVICE_URL=http://127.0.0.1:9 AI_SERVICE_SECRET=isolated-backend-test-ai-secret-only
export EMAIL_HOST=127.0.0.1 EMAIL_PORT=9 EMAIL_HOST_USER='' EMAIL_HOST_PASSWORD=''
export EMAIL_USE_TLS=false EMAIL_USE_SSL=false
export GOOGLE_CLIENT_ID='' GOOGLE_CLIENT_SECRET='' FORTY_TWO_CLIENT_ID='' FORTY_TWO_CLIENT_SECRET=''
export AWS_ACCESS_KEY_ID=test-placeholder AWS_SECRET_ACCESS_KEY=test-placeholder
export AWS_STORAGE_BUCKET_NAME=backend-tests AWS_S3_REGION_NAME=us-east-1 AWS_EC2_METADATA_DISABLED=true
export SEAWEEDFS_ENDPOINT=http://127.0.0.1:9 SEAWEEDFS_PUBLIC_URL=http://127.0.0.1:9
export SEAWEEDFS_ASSET_HOST=localhost NO_PROXY=localhost,127.0.0.1

printf 'Dependencies ready: PostgreSQL 127.0.0.1:%s; Redis 127.0.0.1:%s\n' "$postgres_port" "$redis_port"
if [[ $test_checks == 1 ]]; then
    mkdir -p logs
    run_command "$test_python" manage.py check
    run_command "$test_python" manage.py makemigrations --check --dry-run
    run_command "$test_python" manage.py migrate --noinput
fi

if [[ $test_coverage == 1 ]]; then
    run_command "$test_python" -m coverage run manage.py test --noinput "$@"
else
    run_command "$test_python" manage.py test --noinput "$@"
fi
