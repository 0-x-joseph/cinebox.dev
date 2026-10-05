#!/bin/sh
set -eu

printf '%s' "${ELASTIC_S3_ACCESS_KEY}" \
  | /usr/share/elasticsearch/bin/elasticsearch-keystore add \
      -x -f s3.client.seaweed.access_key

printf '%s' "${ELASTIC_S3_SECRET_KEY}" \
  | /usr/share/elasticsearch/bin/elasticsearch-keystore add \
      -x -f s3.client.seaweed.secret_key

exec /usr/local/bin/docker-entrypoint.sh "$@"