# Production upgrade from migration 15 to 24, and recovery

**For the owner or an operator the owner names. Nothing here has been run on production.** It needs a separate explicit GO, after the
[reviewed sequence](../../MAINLINE_M6G.md) is complete. The database steps were rehearsed on synthetic data. [Earlier v23 results](rehearsal-result.json). The `systemctl`,
S3 and installer steps were not.

Starting point on record: release `a38b15e`, migration 15, deployed on 29 November 2026 (`docs/DISCOVERY_M0_M1_IMPLEMENTATION_REPORT.md`, section 7).
`docs/AWS_PRODUCTION_HANDOVER.md` and the maintenance guide still say migration 14. Step 2 checks which is true.

## What to expect

- Migrations 16 to 24 run in **one transaction**. If anything fails, the database stays at 15.
- They add 48 empty tables. Of the existing definitions, only three constraints on `sources` and `discovered_boards` change, to allow more providers.
- Migration 24 adds condition claims and four views. It requires no new tables. Keep read grants and evidence processing outside this upgrade pending separate approval.
- The upgrade gives up after waiting 5 seconds for a table that another session holds. Everything that uses the database must therefore be stopped.
- **Between installing and migrating, no backup is possible**: each release refuses the other's version. Take the backup first.
- The old agent runtime fails on one request after the migration: the overview of all tables becomes too large for it. Upgrade it in the same window.
- The new features stay off. The scheduled collector does not record receipts, and a release ships only `psycopg`, so the analysis and crawler code cannot run on the host.

Set these in each shell. The archives' hashes are printed when they are built.

```sh
COMMIT=...            # full approved SHA on main containing #8 to #16
APP_KEY=artifacts/$COMMIT.tar.gz;          APP_SHA256=...
AGENT_KEY=artifacts/$COMMIT-agent.tar.gz;  AGENT_SHA256=...
BUCKET=...            # from the private configuration
```

## 1. Before the window, on the operator's computer

1. Full test runs on `$COMMIT`: `scripts/test_postgres.sh` and the offline suite.
2. Build both artifacts from the same commit with `infra/aws/scripts/build_release.py` and `build_agent_release.py`. Upload them only after approval.
3. Download a recent backup and its manifest by their exact S3 versions into a new private directory, then rehearse on it:

   ```sh
   umask 077; mkdir "$PRIVATE"
   aws s3api get-object --profile grad-jobwatch --region eu-north-1 --bucket "$BUCKET" --key "$DUMP_KEY" --version-id "$DUMP_VERSION" "$PRIVATE/database.dump"
   aws s3api get-object --profile grad-jobwatch --region eu-north-1 --bucket "$BUCKET" --key "$MANIFEST_KEY" --version-id "$MANIFEST_VERSION" "$PRIVATE/database.json"
   .venv/bin/python docs/ontology/m6/workstreams/integration-identity/rehearse_upgrade.py \
     --work "$PRIVATE/rehearsal" --archive "$PRIVATE/database.dump" --manifest "$PRIVATE/database.json"
   ```

   Use the reviewed lock-test correction in the rehearsal script. It uses local containers without a network. The report has names, counts and timings, no stored text. The directory holds private data: never commit or share it.

**Checkpoint A.** Exit status 0 and `"problems": []`. If the backup is not at version 15, it stops and says so. Note the upgrade and restore times; they are the only
measurements at real size.

## 2. Record the present state (host, root)

```sh
umask 077; LOG=/root/jobwatch-upgrade-$COMMIT; mkdir "$LOG"
readlink -f /opt/jobwatch/current /opt/jobwatch-agent-runtime /opt/jobwatch-tunnel | tee "$LOG/releases"
systemctl list-unit-files 'jobwatch-*' --no-legend | tee "$LOG/unit-files"
systemctl list-units 'jobwatch-*' --all --no-legend | tee "$LOG/units"
df -h /var/lib/jobwatch-postgresql | tee "$LOG/disk"

cat > "$LOG/state.sql" <<'SQL'
SELECT max(version) AS version FROM jobwatch.schema_migrations;
SELECT status,count(*) FROM jobwatch.sources GROUP BY 1 ORDER BY 1;
SELECT status,count(*) FROM jobwatch.postings GROUP BY 1 ORDER BY 1;
SELECT (SELECT count(*) FROM jobwatch.posting_versions) AS versions,(SELECT count(*) FROM jobwatch.posting_events) AS events,
  (SELECT count(*) FROM jobwatch.applications) AS applications,(SELECT count(*) FROM jobwatch.triage) AS triage,
  (SELECT count(*) FROM jobwatch.leads) AS leads,(SELECT count(*) FROM jobwatch.verifications) AS verifications,
  (SELECT count(*) FROM jobwatch.agent_evidence_observations) AS observations,
  (SELECT max(id) FROM jobwatch.owner_audit) AS last_audit_id,clock_timestamp()::timestamptz(0) AS at;
SQL
```

## 3. Stop everything that uses the database

Record what was enabled, so that exactly this can be restored. The backup health check stays on.

```sh
systemctl list-unit-files 'jobwatch-*.timer' 'jobwatch-*.path' --state=enabled --no-legend | awk '$1!="jobwatch-backup-health.timer"{print $1}' > "$LOG/enabled-timers"
systemctl list-unit-files 'jobwatch-agent-*.service' --state=enabled --no-legend | awk '{print $1}' > "$LOG/enabled-services"
# list-unit-files does not list enabled tunnels, because they are instances of a template. The agent installer refuses to run while one is on.
for name in read owner evidence; do
  [[ $(systemctl is-enabled "jobwatch-tunnel@$name.service") == enabled ]] && echo "jobwatch-tunnel@$name.service" >> "$LOG/enabled-services"
done
cat "$LOG/enabled-timers" "$LOG/enabled-services"     # compare with the maintenance guide before continuing
xargs -r systemctl disable --now < "$LOG/enabled-timers"
xargs -r systemctl disable --now < "$LOG/enabled-services"

for name in collect backup discover-refresh discover-probe auto-stage auto-validate auto-activate corroborator auto-deactivation-report calendar; do
  echo "$name $(systemctl show --property=ActiveState --value "jobwatch-$name.service")"
done
```

**Checkpoint B.** Every line says `inactive` or `failed`. `activating` means that the job is still running: wait for it, do not stop it.
Do not use `systemctl is-active` for this. It calls a running job of this type inactive. The installer has that weakness, and changing it would
add to the instance replacement that Terraform already proposes, so this check has to be made by hand.

No owner changes from here on, including through psql.

## 4. Back up with the old release

```sh
sudo -u postgres psql -X -h /run/jobwatch-postgresql -d jobwatch -f - < "$LOG/state.sql" | tee "$LOG/state-before"
systemctl start jobwatch-backup.service; systemctl show --property=Result --value jobwatch-backup.service
```

Download this backup by its exact versions and repeat the rehearsal command from step 1 on it.

**Checkpoint C.** Version 15 in `state-before`, backup result `success`, and `"problems": []` for **this** backup. If not, go to step 8 without changing anything.

## 5. Install the application release

```sh
bash /opt/jobwatch/current/infra/aws/scripts/fetch_release.sh "$APP_KEY" "$APP_SHA256" "$COMMIT"
readlink -f /opt/jobwatch/current
```

**Checkpoint D.** `current` points to `$COMMIT`. To undo, point it back as shown in "Going back" below.

## 6. Migrate

```sh
bash /opt/jobwatch/current/infra/aws/scripts/migrate_local.sh
sudo -u postgres psql -X -h /run/jobwatch-postgresql -d jobwatch -f - < "$LOG/state.sql" | tee "$LOG/state-after"
diff "$LOG/state-before" "$LOG/state-after"
```

**Checkpoint E.** The only differences are the version, 15 to 24, and the time. If the command failed, the database is still at 15: read the message, remove the cause
and run it again. `SQLSTATE 55P03` means that another session holds a table. If the connection was lost, read the version before anything else.

Take a backup now with the new release, as in step 4. **Checkpoint F:** result `success`. This is the first backup that covers all 68 tables. Restore it in a
separate target within the next days, as `docs/AWS_BACKUP_POLICY.md` requires.

## 7. Install the agent runtime

Fetch the archive and check its hash as in earlier releases, then:

```sh
python3.12 /opt/jobwatch/current/infra/aws/scripts/install_agent_runtime.py "$AGENT_ARCHIVE" --sha256 "$AGENT_SHA256" --commit "$COMMIT"
```

## 8. Start again and watch

```sh
xargs -r systemctl enable --now < "$LOG/enabled-services"
xargs -r systemctl enable --now < "$LOG/enabled-timers"
systemctl start jobwatch-mcp-health.service jobwatch-backup-health.service
systemctl --failed 'jobwatch-*'
```

**Checkpoint G**, over the next day: no failed units, the CloudWatch alarms are OK, the 06:15 collection has published, both scheduled backups have receipts, and
the daily report line has a new field, `identity_attention_count`. If that is above 0, a monitored source has a dispute against it. It keeps being collected;
decide whether to pause it.

## Going back

| Situation | Action |
| --- | --- |
| Migration failed | Database unchanged. Fix and repeat, or point `current` to the old release and do step 8 |
| Migrated, and the new release misbehaves | Point `current` to the old release. Collection, owner changes, search, reports and activation work with it on the new tables. **Backups do not**, so take them with the new release's tool until fixed (below) |
| Data is wrong or damaged | Return to the backup from step 4 (below). Last resort: later changes must be repeated by hand |

Old release, with backups from the new one at least every 12 hours. The backup alarm goes off after about 14 hours without a receipt.

```sh
OLD=/opt/jobwatch/releases/a38b15eb946d1ddc8335eedc0e29ef2b47b579b0     # check against $LOG/releases
ln -sfn "$OLD" /opt/jobwatch/.next && mv -T /opt/jobwatch/.next /opt/jobwatch/current
sudo -u jobwatch-backup env JOBWATCH_MIGRATION_DATABASE_URL='host=/run/jobwatch-postgresql dbname=jobwatch user=jobwatch_migrator' \
  /opt/jobwatch/releases/$COMMIT/venv/bin/python /opt/jobwatch/releases/$COMMIT/infra/aws/scripts/database_backup.py backup --upload --receipt /var/lib/jobwatch-backup/latest.json
```

### Return to a backup

Never restore over `jobwatch`. Restore beside it and swap the names. The replaced database is kept.

1. Stop everything (step 3). Take a last backup of the present state with the new release's tool, even if the data is wrong.
2. Check that the volume has room for a second database. Put the downloaded archive and manifest where the database accounts can read them:

   ```sh
   install -d -o root -g jobwatch-db -m 0750 "$RESTORE"
   install -o root -g jobwatch-db -m 0640 database.dump database.json "$RESTORE/"
   sha256sum "$RESTORE/database.dump"; grep -o '"archive_sha256": *"[0-9a-f]*"' "$RESTORE/database.json"
   ```

3. Create the target. Add the access line above the others in `/etc/jobwatch/pg_hba.conf`: `local jobwatch_recovery jobwatch_migrator peer map=jobwatch`

   ```sh
   R=/opt/jobwatch/releases/$COMMIT; PSQL='sudo -u postgres psql -Xq -v ON_ERROR_STOP=1 -h /run/jobwatch-postgresql'
   $PSQL -d postgres -c 'SELECT pg_reload_conf()' -c 'CREATE DATABASE jobwatch_recovery'
   $PSQL -d jobwatch_recovery < "$R/sql/postgresql/vector_extension.sql"
   $PSQL -d jobwatch_recovery -c 'REVOKE CREATE ON SCHEMA public FROM PUBLIC' -c 'REVOKE CREATE ON DATABASE jobwatch_recovery FROM PUBLIC'
   sudo -u postgres env PYTHONPATH=$R/infra/aws/scripts $R/venv/bin/python - "$RESTORE/database.json" <<'PY'
   import json, sys
   import psycopg
   from psycopg.rows import dict_row
   from database_backup import prepare_recovery_roles
   with psycopg.connect('host=/run/jobwatch-postgresql dbname=jobwatch_recovery user=postgres', row_factory=dict_row) as conn:
       prepare_recovery_roles(conn, json.load(open(sys.argv[1])))
   PY
   ```

4. Restore. It checks every row, definition, privilege and sequence against the manifest and prints `"exact_rows_schema_and_sequences": true`.

   ```sh
   sudo -u jobwatch-migrator env JOBWATCH_MIGRATION_DATABASE_URL='host=/run/jobwatch-postgresql dbname=jobwatch_recovery user=jobwatch_migrator' \
     $R/venv/bin/python $R/infra/aws/scripts/database_backup.py restore "$RESTORE/database.dump" --manifest "$RESTORE/database.json" --confirm-fresh-target
   ```

5. List what was changed after that backup. `last_audit_id` and `at` are in `$LOG/state-before`.

   ```sh
   $PSQL -d jobwatch -v last="$LAST_AUDIT_ID" -v since="$AT" <<'SQL'
   SELECT id,at,actor,table_name,op FROM jobwatch.owner_audit WHERE id>:'last'::bigint ORDER BY id;
   SELECT id,recorded_at,actor,kind FROM jobwatch.verifications WHERE recorded_at>:'since'::timestamptz ORDER BY recorded_at;
   SELECT observation_id,recorded_at,kind FROM jobwatch.agent_evidence_observations WHERE recorded_at>:'since'::timestamptz ORDER BY recorded_at;
   SQL
   ```

   **Decision for the owner:** accept this loss and repeat the changes, or repair forward instead.

6. Swap, point `current` to the release that matches the backup, and remove the extra access line.

   ```sh
   $PSQL -d postgres -c 'ALTER DATABASE jobwatch RENAME TO jobwatch_failed' -c 'ALTER DATABASE jobwatch_recovery RENAME TO jobwatch'
   ```

7. Repeat the owner's changes, one at a time, with the recipes in `sql/postgresql/owner_workflows.sql`. The full earlier and later values are in `owner_audit.old_row` and
   `new_row` of `jobwatch_failed`. They include private notes: read them in a private terminal only. Do not copy the audit rows themselves.
   Agent evidence has to be submitted again; it must not be inserted as if it had been received then.
8. Do step 8. The collector finds current listings again. Listings that appeared and disappeared in between exist only in `jobwatch_failed`, so keep that database until
   the owner decides otherwise.

If the host itself is lost, the same steps 2 to 4 apply on a new server with PostgreSQL 17 and pgvector 0.8.7. Passwords, `pg_hba.conf`, systemd units and tunnel
credentials are not in a backup and have to be set up again.
