---
type: reference
title: Object Storage and Seed Data
description: SeaweedFS buckets, identities, bucket policy, Django storage aliases, GDPR private objects, Elasticsearch snapshots, AI seed modes/download, and safe reset rules.
tags: [devops, seaweedfs, s3, storage, seeds, gdpr, elasticsearch]
verified:
  - by: openwiki/0.9.0
    at: 2026-11-14T22:41:06.395Z
sources:
  - id: openwiki-source-aeb130751573f902b32af591
    resource: repo://apps/ai/data/seed/00_init_test_db.sql
  - id: openwiki-source-60270d3012188214d7ad364e
    resource: repo://apps/ai/docker-compose.full.yml
  - id: openwiki-source-60ea4ceeb86c298babae3cb0
    resource: repo://apps/ai/docker-compose.yml
  - id: openwiki-source-374c6a250af3012fde5a920c
    resource: repo://apps/ai/Makefile
  - id: openwiki-source-c365aafa3492e4db935425c5
    resource: repo://apps/ai/scripts/download_seed.py
  - id: openwiki-source-f26b2c9e25825c706f8b7591
    resource: repo://apps/ai/tools/weight_calibration/README.md
  - id: openwiki-source-12caf5b148888694138675ad
    resource: repo://backend/apps/gdpr/services/exporter.py
  - id: openwiki-source-b806128bb2abc96e7a5e4eb5
    resource: repo://backend/apps/users/avatar.py
  - id: openwiki-source-97e04711b96681c627ec19a9
    resource: repo://backend/apps/users/management/commands/bootstrap_bucket_policy.py
  - id: openwiki-source-abcb16541cb8f8456de51c4f
    resource: repo://backend/apps/users/serializers.py
  - id: openwiki-source-cd61ad921db961c66b16a3df
    resource: repo://backend/core/settings.py
  - id: openwiki-source-a1d6287d1de0de2f8acd517c
    resource: repo://backend/core/storage.py
  - id: openwiki-source-54c42b3fc23534d2132942d3
    resource: repo://docker-compose.ai-full.yml
  - id: openwiki-source-b79fbbd921df689b4bbdc82f
    resource: repo://docker-compose.yml
  - id: openwiki-source-11e5975254724e2026e17a90
    resource: repo://monitoring/elk/elasticsearch/elasticsearch.yml
  - id: openwiki-source-c8dace78595d256644091b32
    resource: repo://monitoring/elk/seaweedfs/setup-object-storage.sh
  - id: openwiki-source-f3e4305791c8d8309bd9f0bc
    resource: repo://monitoring/elk/setup/elasticsearch-setup.sh
generated: { by: "opencode", at: "2026-11-14T22:41:06.395Z" }
---

# Object Storage and Seed Data

SeaweedFS provides one S3-compatible gateway for public assets, private GDPR archives, and Elasticsearch snapshots. The AI
catalog is restored from gzipped PostgreSQL seeds rather than object storage. Both are local-state concerns that
`docker compose down -v` does not fully remove.

## SeaweedFS runtime

`object-storage` runs `chrislusf/seaweedfs:4.47` with:

```text
server -dir=/data -s3 -iam=true
```

- S3 gateway published only on `127.0.0.1:8333`.
- Data in the `object_storage_data` named volume.
- Healthcheck requires the master HTTP endpoint and an S3 gateway response of 200/400/403.
- Filer/volume/master are internal; only the S3 gateway is published.

`seaweed-setup` is a one-shot `seaweedfs` container running
`monitoring/elk/seaweedfs/setup-object-storage.sh`. It waits for `s3.bucket.list`, then creates:

| Bucket | Purpose |
|---|---|
| `cinebox-media` | Avatars, static files, GDPR private exports |
| `cinebox-elasticsearch-snapshots` | Elasticsearch snapshot repository |

## Identities and permissions

Three S3 identities are configured:

| Identity | Access key env | Actions | Bucket |
|---|---|---|---|
| `cinebox-bootstrap` | `S3_BOOTSTRAP_ACCESS_KEY/SECRET` | `Admin,Read,Write,List,Tagging` | `cinebox-media` |
| `cinebox-app` | `S3_ACCESS_KEY/SECRET` | `Read,Write,List,Tagging` | `cinebox-media` |
| `elasticsearch-snapshots` | `ELASTIC_S3_ACCESS_KEY/SECRET` | `Read,Write,List,Tagging` | `cinebox-elasticsearch-snapshots` |

Why three:

- Bootstrap applies the bucket policy during `migrate` and is not used by the runtime app.
- Application credentials cannot administer IAM/policies.
- Elasticsearch snapshots are isolated to their own bucket and identity, so a snapshot credential cannot read/write user
  media or GDPR archives.

The setup script prints no credentials. Compose requires all six key values.

## Bucket policy

`python manage.py bootstrap_bucket_policy` (run by the `migrate` job, using the bootstrap keys) creates the bucket if
missing and applies:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "PublicReadAssets",
    "Effect": "Allow",
    "Principal": "*",
    "Action": ["s3:GetObject"],
    "Resource": [
      "arn:aws:s3:::cinebox-media/avatars/*",
      "arn:aws:s3:::cinebox-media/static/*"
    ]
  }]
}
```

`gdpr-private-data/*` is deliberately excluded. `--dry-run` prints the policy without applying it. Policy normalization
ignores statement/order differences, so a rerun is idempotent.

## Django storage aliases

All three aliases target the same bucket:

| Alias | Prefix | Auth/visibility | Used by |
|---|---|---|---|
| `default` | `avatars` | Public, `file_overwrite=False`, no query auth | `AvatarService`/`AvatarField` |
| `staticfiles` | `static` | Public, `file_overwrite=True` | `collectstatic`, Swagger/Redoc assets |
| `gdpr_exports` | `gdpr-private-data` | Private, `querystring_auth=True`, 3600 s | GDPR archive storage |

Settings:

- `AWS_ACCESS_KEY_ID`/`AWS_SECRET_ACCESS_KEY` fall back from `SEAWEEDFS_ACCESS_KEY`/`SEAWEEDFS_SECRET_KEY`.
- `AWS_S3_ENDPOINT_URL` is the internal gateway (`http://object-storage:8333` in Compose).
- `AWS_S3_CUSTOM_DOMAIN` comes from `SEAWEEDFS_ASSET_HOST` (public host, default `localhost`).
- `AWS_S3_URL_PROTOCOL` is hardcoded `https:`.
- `AWS_QUERYSTRING_AUTH` is false globally; the GDPR alias overrides it.
- `STATIC_URL` is relative (`static/`), so nginx serves `/static/` from the S3 gateway.
- `SEAWEEDFS_PUBLIC_URL` is used by the GDPR presigner and must match the browser-facing origin.

Avatar keys are `<user-hex16>/<uuid>.<ext>` under `avatars`; `AvatarField` builds the URL via the storage alias and falls
back to the legacy OAuth `User.avatar` URL. Nginx rewrites `/avatars/` to `/cinebox-media/avatars/`.

## GDPR private objects and presigning

`ExportStorageService.store` writes `<user-hex16>/<export-uuid>/<random>.json.gz` under `gdpr-private-data`. The object is
readable only through:

- the authenticated `/api/v1/gdpr/<uuid>/download/` view, or
- a presigned GET URL generated by boto3 with `SEAWEEDFS_PUBLIC_URL`, path-style addressing, and the application S3 keys,
  with a TTL of `min(GDPR_PRESIGNED_URL_TTL, remaining export lifetime)`.

The URL is a bearer capability. Expiry or object deletion (revoke/purge) invalidates it; a completed download cannot be
recalled. Bucket listing is not granted to anonymous users.

## Elasticsearch snapshots

`monitoring/elk/setup/elasticsearch-setup.sh` registers:

```json
{
  "type": "s3",
  "settings": {
    "bucket": "cinebox-elasticsearch-snapshots",
    "client": "seaweed",
    "base_path": "elasticsearch-archives"
  }
}
```

`monitoring/elk/elasticsearch/elasticsearch.yml` points the `seaweed` client at `http://object-storage:8333`, region
`us-east-1`, path-style access. The SLM policy snapshots `cinebox-logstash*` daily at 02:00, retains 90 days/min 7/max 90,
and excludes global state. Snapshots are independent of the app bucket policy.

## AI catalog seeds

| Mode | Seed | Data dir (root Compose) | Approx. catalog |
|---|---|---|---|
| Standard | `apps/ai/data/seed/cinebox_seed.sql.gz` | `./data/pgdata` | ~6,284 titles |
| Full | `apps/ai/data/seed-full/cinebox_seed_full.sql.gz` | `./data/pgdata-full` | ~32,671 titles |

PostgreSQL’s `docker-entrypoint-initdb.d` runs the files only when the data directory is empty. The seed directory also
contains `00_init_test_db.sql`, which creates `cinebox_ai_test` and enables pgvector there. The dumps exclude
`conversations` and `interactions` table data, so seeds do not contain user chat/behavior.

`make weights-calibrate` writes synthetic datasets and a versioned artifact under the Git-ignored
`data/weight_calibration/` directory. That output is an offline experiment result, not a catalog seed: it is never
restored into PostgreSQL by Compose and does not contain user data or production vectors.

Root full mode uses `docker-compose.ai-full.yml`:

```yaml
services:
  ai-db:
    volumes:
      - ./data/pgdata-full:/var/lib/postgresql/data
      - ./apps/ai/data/seed-full:/docker-entrypoint-initdb.d:ro
```

The standalone `apps/ai/docker-compose.full.yml` uses `./data/pgdata` + `./data/seed-full` instead. Do not confuse the
two modes.

## Full seed download

`apps/ai/scripts/download_seed.py`:

- Defaults: repo `bneayoub/ft_transcendence`, tag `ai-seed-v2`, asset `cinebox_seed_full.sql.gz`, destination
  `data/seed-full/cinebox_seed_full.sql.gz`, pinned SHA-256.
- Cache hit when the existing file hash matches.
- Tries anonymous public download, then GitHub API with `GITHUB_TOKEN`/`GH_TOKEN`, then `gh release download`.
- Strips `Authorization` on cross-host/signed redirects.
- Downloads to `.tmp`, verifies SHA-256, atomically renames; failures remove the temp file.
- `--skip-cache` forces redownload; `--url` overrides the release URL.

`make seed-download` delegates to this script. `make up-full` runs it first, then starts Compose with the full override.

## Reset and provenance

- A seed restore **replaces** the catalog and does not carry interactions/conversations.
- To re-seed, stop `ai-db`, remove the relevant `data/pgdata*` directory, and restart. `down -v` does not remove those bind
  mounts.
- `make reset-data` deletes named volumes (including `object_storage_data`) after typing `DELETE`; it does not remove AI
  bind mounts.
- Removing `object_storage_data` deletes avatars, static objects, GDPR archives, and Elasticsearch snapshots. Back up
  before any reset.
- Demo `SeedBatch`/`SeedRecord` tombstones live in `backend-db`, not object storage.

## Safe backup pointers

- PostgreSQL dumps for both DBs: see [Runbooks, Backup, and Recovery](runbooks-and-backup.md).
- Object storage has no application-level backup job; archive the named volume while stopped, or copy buckets with
  SeaweedFS/S3 tooling.
- Elasticsearch snapshots are already in the snapshot bucket; back that bucket up separately.
- Do not back up `gdpr-private-data` unless retention policy requires it.

## Related pages

- [Runbooks, Backup, and Recovery](runbooks-and-backup.md)
- [AI Ingestion, Schema, and Seeds](../ai/ingestion-and-data.md)
- [Privacy and GDPR Data Exports](../workflows/privacy-and-data-exports.md)
- [Deployment and Infrastructure](../architecture/infrastructure.md)
