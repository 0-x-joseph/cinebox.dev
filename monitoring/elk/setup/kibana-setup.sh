#!/bin/sh
set -eu

echo "Waiting for Kibana..."

until curl --silent --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  http://kibana:5601/api/status >/dev/null; do
  sleep 5
done

echo "Importing CineBox Kibana saved objects..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request POST \
  --header "kbn-xsrf: true" \
  --form file=@/setup/cinebox.ndjson \
  "http://kibana:5601/api/saved_objects/_import?overwrite=true"

echo "Kibana setup completed."