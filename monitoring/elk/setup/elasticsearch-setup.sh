#!/bin/sh
set -eu

echo "Waiting for Elasticsearch..."

until curl --silent --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  http://elasticsearch:9200 >/dev/null; do
  sleep 5
done

echo "Configuring Kibana service password..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request POST \
  --header "Content-Type: application/json" \
  --data "{\"password\":\"${KIBANA_SYSTEM_PASSWORD}\"}" \
  http://elasticsearch:9200/_security/user/kibana_system/_password

echo "Creating 30-day retention policy..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request PUT \
  --header "Content-Type: application/json" \
  --data '{
    "policy": {
      "phases": {
        "hot": { "actions": {} },
        "delete": {
          "min_age": "30d",
          "actions": { "delete": {} }
        }
      }
    }
  }' \
  http://elasticsearch:9200/_ilm/policy/cinebox-logs-30d

echo "Creating CineBox log index template..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request PUT \
  --header "Content-Type: application/json" \
  --data '{
    "index_patterns": ["cinebox-logstash*"],
    "template": {
      "settings": {
        "number_of_shards": 1,
        "number_of_replicas": 0,
        "index.lifecycle.name": "cinebox-logs-30d"
      }
    }
  }' \
  http://elasticsearch:9200/_index_template/cinebox-logs-template



echo "Registering the snapshot repository..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request PUT \
  --header "Content-Type: application/json" \
  --data '{
    "type": "s3",
    "settings": {
      "bucket": "cinebox-elasticsearch-snapshots",
      "client": "seaweed",
      "base_path": "elasticsearch-archives"
    }
  }' \
  http://elasticsearch:9200/_snapshot/cinebox-snapshots

echo "Creating the daily log archive policy..."

curl --silent --show-error --fail \
  --user "elastic:${ELASTIC_PASSWORD}" \
  --request PUT \
  --header "Content-Type: application/json" \
  --data '{
    "schedule": "0 0 2 * * ?",
    "name": "<cinebox-logs-{now/d}>",
    "repository": "cinebox-snapshots",
    "config": {
      "indices": ["cinebox-logstash*"],
      "include_global_state": false
    },
    "retention": {
      "expire_after": "90d",
      "min_count": 7,
      "max_count": 90
    }
  }' \
  http://elasticsearch:9200/_slm/policy/cinebox-daily-log-archive

  
echo "Elasticsearch setup completed."