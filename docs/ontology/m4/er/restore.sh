#!/usr/bin/env bash
# Restore PUBLIC posting evidence from a verified backup into a disposable, network-less container.
# Usage: restore.sh BACKUP.dump EXPECTED_SHA256 PRIVATE_SOCKET_DIR CONTAINER_NAME
# Owner tables' rows are never restored. The host reaches PostgreSQL through a Unix socket only.
set -euo pipefail
dump=$(realpath "$1"); sha=$2; sock=$(realpath -m "$3"); name=$4
image=jobwatch-postgres-vector:17.11-0.8.7
printf '%s  %s\n' "$sha" "$dump" | sha256sum -c --quiet
if docker container inspect "$name" >/dev/null 2>&1; then echo "Container $name already exists" >&2; exit 2; fi
mkdir -p "$sock"; chmod 777 "$sock"   # keep the parent directory private (0700)
docker run -d --pull never --name "$name" --network none --label jobwatch.m4-er=1 \
  -e POSTGRES_HOST_AUTH_METHOD=trust -v "$dump:/backup.dump:ro" -v "$sock:/var/run/postgresql" "$image" >/dev/null
for _ in {1..120}; do docker exec "$name" pg_isready -q -h 127.0.0.1 -U postgres && break; sleep .5; done
q() { docker exec -i "$name" psql -X -q -v ON_ERROR_STOP=1 -U postgres -d "$1"; }
echo 'CREATE DATABASE jobwatch' | q postgres
echo 'CREATE EXTENSION IF NOT EXISTS vector' | q jobwatch
# Whitelist table data. A table added by a later migration stays empty unless it is named here.
keep='schema_migrations|employers|sources|collection_runs|postings|posting_versions|posting_events'
docker exec "$name" pg_restore -l /backup.dump \
  | grep -vE ' (ACL|DEFAULT ACL|EXTENSION|FK CONSTRAINT|COMMENT) ' \
  | awk -v keep="^(${keep})\$" '/ TABLE DATA /{ if ($7 !~ keep) next } {print}' \
  | docker exec -i "$name" sh -c 'cat > /tmp/list'
docker exec "$name" pg_restore --exit-on-error --no-owner --no-acl -U postgres -d jobwatch -L /tmp/list /backup.dump
# Backups older than migration 0016 lack this table. Same definition; filled from providers' applyUrl.
q jobwatch <<'SQL'
CREATE TABLE IF NOT EXISTS jobwatch.listing_version_application_urls (
  listing_version_id uuid PRIMARY KEY REFERENCES jobwatch.posting_versions(id),
  application_url text NOT NULL CHECK (jobwatch.url_identity(application_url,true) IS NOT NULL));
INSERT INTO jobwatch.listing_version_application_urls
SELECT id,u FROM (SELECT id, coalesce(e->>'applyUrl', e#>>'{legacy_row,raw,applyUrl}') u
  FROM (SELECT id, convert_from(evidence,'UTF8')::jsonb e FROM jobwatch.posting_versions
        WHERE split_part(posting_key,':',1) IN ('lever','ashby')) x) y
WHERE jobwatch.url_identity(u,true) IS NOT NULL ON CONFLICT DO NOTHING;
ANALYZE;
SQL
echo "restored: host=$sock dbname=jobwatch user=postgres"
