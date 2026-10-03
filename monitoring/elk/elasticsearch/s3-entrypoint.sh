#!/bin/sh
set -eu

printf '%s' "${S3_ACCESS_KEY}" \
  | /usr/share/elasticsearch/bin/elasticsearch-keystore add \
      -x -f s3.client.seaweed.access_key

printf '%s' "${S3_SECRET_KEY}" \
  | /usr/share/elasticsearch/bin/elasticsearch-keystore add \
      -x -f s3.client.seaweed.secret_key

exec /usr/local/bin/docker-entrypoint.sh "$@"