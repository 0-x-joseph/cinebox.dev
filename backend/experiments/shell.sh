#!/usr/bin/env bash
# Open an interactive Python shell wired to the SeaweedFS instance.
#
#   ./experiments/shell.sh          # interactive
#   ./experiments/shell.sh -c '...' # one-liner
#
# Why the env overrides are here: `backend/.env` sets AWS_STORAGE_BUCKET_NAME to
# a different bucket than docker-compose passes to the containers, so a bare
# `manage.py shell` would talk to the wrong one and silently write objects that
# are not covered by the public-read bucket policy.
#
# ENVIRONMENT=stag only lowers the log level (core/settings.py sets DEBUG outside
# prod/stag); botocore's debug output otherwise drowns an interactive shell.
set -euo pipefail
cd "$(dirname "$0")/.."

export ENVIRONMENT="${ENVIRONMENT:-stag}"
export AWS_ACCESS_KEY_ID="${SEAWEEDFS_ACCESS_KEY:-cinebox}"
export AWS_SECRET_ACCESS_KEY="${SEAWEEDFS_SECRET_KEY:-change-me}"
export AWS_STORAGE_BUCKET_NAME="${SEAWEEDFS_BUCKET:-cinebox-media}"
export AWS_S3_REGION_NAME="${SEAWEEDFS_REGION:-us-east-1}"
export SEAWEEDFS_ENDPOINT="${SEAWEEDFS_ENDPOINT_URL:-http://localhost:8333}"

exec .venv/bin/python manage.py shell "$@"