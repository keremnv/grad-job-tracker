# Deployed-version register

Each entry records a dated deployment report. Verify the live state with separate authority before planning against it. The current development target appears in the [roadmap](README.md).

| Date | Application and agent | Package | Ledger | Operational evidence |
| --- | --- | --- | --- | --- |
| 27 October 2026 | V1 database release followed by agent/calendar integration `41f640b` | 1.0.0 | See dated reports | [V1 release](../../archive/V1_RELEASE_REPORT.md) and [integration](../../archive/INTEGRATION_RELEASE.md) |
| 25 November 2026 | `1365c22e7687983c827b06731b5108187b0ebb5e` | 1.0.0 | 0014 | [Rollout](../../archive/FINAL_PRODUCTION_ROLLOUT_REPORT.md) |
| 29 November 2026 | Both `a38b15eb946d1ddc8335eedc0e29ef2b47b579b0` | 1.0.0 | 0015 | [Deployment §7](../../archive/DISCOVERY_M0_M1_IMPLEMENTATION_REPORT.md). Daily collection around 06:15 UTC. Existing research access, no operational ontology release. |
| 28 December 2026 | Unchanged, `a38b15e` | 1.0.0 | 0015 | Settings only, approved by the owner. Paused the Lloyds main careers, undergraduate and higher apprentice boards and lowered the automatic activation limit from 60 to 57. Checked afterwards: 57 boards monitored, three paused, graduate board still monitored, no extra requests. Undo by resuming the boards and removing the limit setting |
| 30 December 2026 | Both `83566aae040a35fe13bb974efcb9db6815cf10be`. Archives: app `9d4d341b…e297eb`, agent `3f386c8d…f0cec3` (SHA-256) | 1.1.0, ontology 0.1.0 | 0024 | Approved by the owner on the day, 17:20–18:50 UTC, after the 07:00 window was missed. Services paused about 17:20 to 17:26. A backup taken before the upgrade was rehearsed locally on ARM64 first: no problems, exact restore. Existing data and the first 15 checksums unchanged after migration. New backup taken at 0024. Enabled: response capture and right-to-work reading for one Greenhouse board. With capture on, daily collection no longer retries by itself. Unchanged: five services, ten timers or paths, agent permissions. Not enabled: agent access to readings, new alarm, sponsorship, evening collection. Health checks passed, no failed units, no tunnel errors, no rollback |

The 30 December entry is current. The December development work, earlier local release pairs and the two Teamtailor observations are outside the deployment register.

For each future change append a dated entry with operator approval reference, exact application and agent SHAs and hashes, package and ontology versions, ledger and checksum verification, enabled scope, timers, roles and views, backup/recovery receipt references, health results and any rollback. Recheck actual installed links and active units after a rollback and append the resulting state. Keep host details, owner rows, secret values and versioned object keys private.
