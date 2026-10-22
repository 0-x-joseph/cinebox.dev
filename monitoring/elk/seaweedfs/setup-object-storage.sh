#!/bin/sh
set -eu

run_shell() {
  printf '%s\n' "$1" "exit" |
    weed shell -master=object-storage:9333
}

configure_identity() {
  run_shell "$1" >/dev/null
}

echo "waiting for SeaweedFS..."

until printf '%s\n' "s3.bucket.list" "exit" \
  | weed shell -master=object-storage:9333 >/dev/null 2>&1; do
  sleep 3
done


ensure_bucket() {
  bucket="$1"

  if run_shell "s3.bucket.list" |
    grep -Fq -- "$bucket"; then
    echo "Bucket  $bucket already exists"
  else
    echo "Creating bucket: $bucket"
    run_shell "s3.bucket.create -name $bucket"
  fi
}

ensure_bucket "cinebox-media"
ensure_bucket "cinebox-elasticsearch-snapshots"


configure_identity "s3.configure \
  -user=cinebox-bootstrap \
  -actions=Admin,Read,Write,List,Tagging \
  -buckets=cinebox-media \
  -access_key=${S3_BOOTSTRAP_ACCESS_KEY} \
  -secret_key=${S3_BOOTSTRAP_SECRET_KEY} \
  -apply"

echo "Configuring Django identity..."

configure_identity "s3.configure \
  -user=cinebox-app \
  -actions=Read,Write,List,Tagging \
  -buckets=cinebox-media \
  -access_key=${S3_ACCESS_KEY} \
  -secret_key=${S3_SECRET_KEY} \
  -apply"

echo "Configuring Elasticsearch identity..."

configure_identity "s3.configure \
  -user=elasticsearch-snapshots \
  -actions=Read,Write,List,Tagging \
  -buckets=cinebox-elasticsearch-snapshots \
  -access_key=${ELASTIC_S3_ACCESS_KEY} \
  -secret_key=${ELASTIC_S3_SECRET_KEY} \
  -apply"

echo "SeaweedFS identities configured."