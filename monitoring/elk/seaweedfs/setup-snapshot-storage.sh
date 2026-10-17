#!/bin/sh
set -eu

echo "waiting for SeaweedFS..."

until printf '%s\n' "s3.bucket.list" "exit" \
  | weed shell -master=object-storage:9333 >/dev/null 2>&1; do
  sleep 3
done

echo "Creating the Elasticsearch snapshot bucket if needed..."


printf '%s\n' \
  "s3.bucket.create -name cinebox-elasticsearch-snapshots" \
  "exit" \
  | weed shell -master=object-storage:9333 >/dev/null

echo "Configuring the Elasticsearch snapshot identity..."


printf '%s\n' \
  "s3.configure -user=elasticsearch-snapshots -actions=Read,Write,List,Tagging -buckets=cinebox-elasticsearch-snapshots -access_key=${ELASTIC_S3_ACCESS_KEY} -secret_key=${ELASTIC_S3_SECRET_KEY} -apply" \
  "exit" \
  | weed shell -master=object-storage:9333 >/dev/null

echo "SeaweedFS snapshot storage setup completed."


echo "Creating Cinebox media bucket if needed..."

printf '%s\n' \
  "s3.bucket.create -name cinebox-media" \
  "exit" \
  | weed shell -master=object-storage:9333 >/dev/null

echo "Configuring Cinebox application S3 identity..."

printf '%s\n' \
  "s3.configure -user=cinebox-app -actions=Read,Write,List,Tagging -buckets=cinebox-media -access_key=${S3_ACCESS_KEY} -secret_key=${S3_SECRET_KEY} -apply" \
  "exit" \
  | weed shell -master=object-storage:9333 >/dev/null