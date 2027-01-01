# Graduate Job Watch changelog

Capability releases, application packages and deployments have separate identifiers. See the [versioned roadmap](docs/ontology/releases/README.md) and [deployment register](docs/ontology/releases/DEPLOYMENTS.md).

## Application v1.2.0 · 1 January 2027

[Deployed](docs/ontology/releases/DEPLOYMENTS.md) with database migration 0025. Twelve boards were added during the deployment: Databricks and eleven SuccessFactors sites.

- Collect SuccessFactors careers sites from their public job feed: one request per site, whole feed or nothing, up to 16 MB. Needs migration 0025. Checked against saved feeds from 11 UK employers. Missing adverts are never treated as closed.
- Ignore the feed's expiry date. Every advert carried the request date plus 30 days, so it is not a deadline.
- Accept reviewed job links on Databricks' own site, and allow job feeds up to 16 MB. Its feed was 7.6 MB, close to the old 8 MiB limit.
- Ask Workday for less. Workday boards are read last, 20 seconds apart, with 2 seconds between pages. After one rate limit, no other Workday board is asked that day. On sites with more than 40 jobs, open only pages whose address names an early-career role, 40 at most, and record how many were not read.

## Application v1.1.1 · 31 December 2026

[Deployed](docs/ontology/releases/DEPLOYMENTS.md) without a database migration. Eight boards were added during the deployment.

- Record why a collection failed: rate limited, challenged, refused, not found, server error, timed out, network error or invalid response. Report the counts in the operational log.
- After a rate limit or a bot challenge, make no further request to that host in the same scan. A refusal stops only that board on a shared provider, or the whole tenant on Workday. Record the skipped boards as `not_asked`.
- Email the owner on a board's third failed day in a row and weekly after that, not on its first bad day. Still email at once when at least half the boards fail or a result is unknown. Every failure stays in the log with its count of failed days.
- Accept reviewed job links on Squarepoint's, mthree's, Mako's and Hudson River Trading's own sites.
- Stop reading a Workday site once too many job pages are unavailable, instead of asking for every remaining page.
- Mark the Research connection unhealthy when its tunnel key is rejected as expired or invalidated. The health check can now read the system log to see this.

## Application v1.1.0 · Ontology v0.1 · 30 December 2026

[Deployed](docs/ontology/releases/DEPLOYMENTS.md) with right-to-work reading on one Greenhouse board. The other options below remain off.

- Prepare opt-in HTTP receipt capture for one monitored Greenhouse source in the existing scan. Report per-source request attempts and captured bytes.
- Add bounded, resumable condition analysis of current screened versions. Distinguish captured Greenhouse members from retained Workday records. Preserve historical evidence and explicit uncertainty. Prepare the separate Research-only grant and an ARM64 application profile with pinned dependencies.
- Start the pilot with work authorisation, on provisional AI review evidence. Sponsorship needs a separate activation. Citizenship and clearance are deferred. Withheld kinds appear as `not_qualified`. Show when each listing was last seen.
- Publish every condition worker outcome through separate reporter units and propose one missing-success alarm per worker. Record the cause of the recurring Workday collection failures.
- Prepare twice-daily collection subject to the [acceptance gates](docs/ontology/releases/v0.1/ACCEPTANCE.md). Complete the [Teamtailor experiment](docs/ontology/releases/v0.1/TEAMTAILOR.md). Hold activation pending demonstrated value and provider qualification.
- Keep education and entity resolution experimental. Neither is part of this release.

## Development baseline · M1–M6g · December 2026

[Consolidated through PR #17](docs/ontology/m6/MAINLINE_M6G.md) at main `6fb7a7e`. Migrations 0016–0024 add the ontology foundation, acquisition records, analysis artifacts, versioned research views, registration evidence and condition claims. Separate optional grants and identity history remain gated. Corrected the populated recovery lock test.

## Application v1.0.0 · October 2026

[Initial release](docs/archive/V1_RELEASE_REPORT.md) and [agent and calendar integrations](docs/archive/INTEGRATION_RELEASE.md). Subsequent November maintenance added broader discovery, Workday support and activation safeguards. [Latest recorded upgrade](docs/archive/DISCOVERY_M0_M1_IMPLEMENTATION_REPORT.md) at `a38b15e`, migration 0015.
