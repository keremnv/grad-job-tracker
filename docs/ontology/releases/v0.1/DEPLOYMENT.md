# Coordinated upgrade · application 1.1.0 and Ontology v0.1.0

**Operator plan for separate approval.** Use the [acceptance checklist](ACCEPTANCE.md), [deployment register](../DEPLOYMENTS.md) and [15→24 runbook](../../m6/workstreams/integration-identity/PRODUCTION_UPGRADE_RUNBOOK.md) together. The last recorded pair is `a38b15e` at 0015. Stop if the approved preflight finds different releases, schema, grants or schedules. The existing 06:15 UTC schedule is the initial baseline.

## Before the window

1. Review the PR, qualify the exact merge tree and pin the full main commit. Rebuild the application with `build_release.py --ontology` and the model-free agent with `build_agent_release.py` from that SHA. Verify both archives and the dependency locks. Rehearse installation on representative ARM64 with Python 3.12. Confirm the deployed bootstrap installer accepts the candidate, including its wheelhouse. Stage only code artifacts with separate approval.
2. Confirm the operator, maintenance window, rollback authority, approved board IDs and permission boundary. Record existing active and enabled units, timers, drop-ins, release links, package versions and role grants. Check space for a second database and the backup service limit of three starts per six hours. Reserve room for both manual backups, retries and the next scheduled backup.
3. Obtain a recent successful v15 archive and its matching manifest by **exact object versions** after separate owner approval for the private data. Verify the versions, sizes, checksum and manifest linkage. Rehearse locally with the actual release code. Use an isolated, short private path for the Docker socket and a new work directory per attempt. Keep all copies outside Git.

```sh
umask 077
.venv/bin/python docs/ontology/m6/workstreams/integration-identity/rehearse_upgrade.py \
  --work "$PRIVATE/trial" --archive "$PRIVATE/database.dump" \
  --manifest "$PRIVATE/database.json" --release-python "$RELEASE_PYTHON"
```

The rehearsal needs the checked-out history, local PostgreSQL 17.11 with pgvector 0.8.7 and an application-only Python environment. Confirm exit 0, empty problems, exact original and upgraded restores, preserved owner records and sequences, unchanged online access and all four interruption checks. Record only aggregate times and outcomes. Remove temporary copies after verification. A synthetic trial must also cover the proposed grant, recovery of its view, scope denials and the two workers.

4. Agree the collection baseline. Production collection has been partial every day since 2 December 2026, with four recurring source failures and three attempts each morning. All four belong to one Workday tenant that is refusing requests. See the cause and recommendation in [section E](ACCEPTANCE.md). Pause or accept those sources first, and record the accepted set. Checkpoint F compares against it. The capture override disables the retries, which sometimes recover a source.

## Window and recovery checkpoints

**Completed 30 December 2026, 17:20–17:26 UTC** ([register](../DEPLOYMENTS.md)). The plan below was written for an earlier window that day.

**Original proposed window: Wednesday 30 December 2026, 07:00–08:30 UTC.** It starts after the 06:15 collection, any retries and the old 05:30 report, and ends three hours before the 11:30 discovery probe. The midnight backup falls outside the six-hour limit of three backup starts, which leaves two manual backups and one retry. If all three are used, clear the start limit with `systemctl reset-failed jobwatch-backup.service` before the noon backup. Noon is then the first scheduled backup on the new schema. The next collection, on 31 December, is the first pilot run.

Plan **30–60 minutes** of service interruption and reserve **90 minutes** including contingency. The dated archive took 165.4 seconds locally. The 28 December backup took 145 seconds. Those figures exclude live transfer, draining, ARM64 installation and health checks. Rebudget from the fresh rehearsal and stop if the remaining window cannot accommodate recovery.

| Checkpoint | Proceed only when |
| --- | --- |
| A · Freeze | Pause scheduled writers, path triggers, integrations and owner actions. Preserve backup health monitoring. Check queued jobs, active database sessions and locks. Wait for all `activating` oneshots. Recheck before each installer. |
| B · Recovery point | Take the old-release backup after the freeze. Verify the fresh receipt and exact archive/manifest pair. Repeat the isolated rehearsal on this pair. Capture counts, audit watermark and ledger checksums privately. |
| C · Application | Install the verified application and check the completion marker and `current` link. Keep writers stopped. No compatible backup is available between the link switch and migration. |
| D · Migration | Run 0016–0024 atomically, then confirm 0024, original checksums, unchanged owner data and expected grants. On connection loss re-read the ledger before retrying. A five-second lock timeout stops the attempt. |
| E · Protection | Immediately take a v24 backup with the new tool. Verify receipt, checksum and object versions. Install the paired agent and tunnel. Check both links, allowed reads, denied writes and schema overview. The old runtime cannot serve that overview at v24. |
| F · Daily baseline | Resume only approved units, preserving disabled tunnels and any source-activation hold. Check health and the next scheduled collection and backups. Independently restore the first v24 backup. Record exact installed versions and checks in the register. |
| G · Restricted capability | After separate approval, set the exact Greenhouse ID in the protected configuration and install the worker override. Install both worker reporters. Leave the Workday ID, worker trigger and alarm out until the sponsorship gate passes. After the first successful run, create the [worker alarm](worker-alarms.tf) and allow its ARN in the alert topic policy. Do not apply the protected Terraform root. Test one failed and one successful report. Verify daily processing and receipts. Keep results local until the access gate passes. Check the optional grant separately, including the visibility of all listing states. |
| H · Cadence | Consider the evening pass only after provider budgets, measured headroom and overlap checks pass. The timer is a separate approval and reversible drop-in. Confirm next elapses and compare the first week with baseline. |

**Rollback.** Before migration commit, verify v15 and restore prior links and unit definitions. After commit, retain v24 and repair forward with its compatible backup and agent. For data damage, preserve the failed database and take a final backup if possible. Restore beside it, reconcile all changes since the frozen watermark and obtain owner approval before swapping. Maintain private evidence of the recovery decision.

**Pilot stop.** Pause both condition workers on failure or material evidence drift. With separate operator authority, revoke the new Research privileges and remove only the five optional pilot views after checking dependencies. Remove the worker alarms. Remove the capture override and restore the previous collection policy. Remove the evening timer override independently if cadence fails. Preserve all historical evidence and verify the next daily run. Never use an old backup tool against the upgraded ledger.
