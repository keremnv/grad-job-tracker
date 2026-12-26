#!/usr/bin/env bash
# Explicit operator step; never called by cloud-init, collection or deploy_release.
set -euo pipefail
[[ ${EUID} == 0 ]] || { echo 'Root required to select migration OS identity' >&2; exit 2; }
# Every scheduled job that writes: an open session on a table makes the whole upgrade time out and roll back.
for name in collect backup discover-refresh discover-probe auto-stage auto-validate auto-activate corroborator; do
  # A running oneshot service is 'activating', which `systemctl is-active` does not count as active.
  state=$(systemctl show --property=ActiveState --value "jobwatch-$name.service")
  if [[ $state != inactive && $state != failed ]] || systemctl is-active --quiet "jobwatch-$name.timer"; then
    echo "Pause jobwatch-$name before schema migration" >&2; exit 2
  fi
done
exec runuser -u jobwatch-migrator -- env \
  JOBWATCH_MIGRATION_DATABASE_URL='host=/run/jobwatch-postgresql dbname=jobwatch user=jobwatch_migrator' \
  /opt/jobwatch/current/venv/bin/jobwatch-db-migrate
