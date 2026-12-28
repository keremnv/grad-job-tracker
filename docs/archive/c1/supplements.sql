-- Empty, isolated C1 experiment schema only. Run before inserting any data.
-- All absolute instants must enter with explicit UTC offsets. Retain the original wording.
-- C1-S01  Preserve absolute instants
ALTER TABLE "Execution" ALTER executed_at TYPE timestamptz;
ALTER TABLE "Observation" ALTER observed_at TYPE timestamptz, ALTER recorded_at TYPE timestamptz;
ALTER TABLE "Assertion" ALTER recorded_at TYPE timestamptz, ALTER effective_from TYPE timestamptz, ALTER effective_until TYPE timestamptz;
ALTER TABLE "TimingClaim" ALTER instant TYPE timestamptz;
-- C1-S02  One detail per assertion within each detail table
ALTER TABLE "IdentityClaim" ADD UNIQUE (assertion);
ALTER TABLE "ProgrammeMembershipClaim" ADD UNIQUE (assertion);
ALTER TABLE "RoleClaim" ADD UNIQUE (assertion);
ALTER TABLE "QualificationClaim" ADD UNIQUE (assertion);
ALTER TABLE "ConditionClaim" ADD UNIQUE (assertion);
ALTER TABLE "LocationClaim" ADD UNIQUE (assertion);
ALTER TABLE "TimingClaim" ADD UNIQUE (assertion);
ALTER TABLE "CompensationClaim" ADD UNIQUE (assertion);
-- C1-S03  Exactly one identity target
ALTER TABLE "IdentityClaim" ADD CHECK (num_nonnulls(employer, opportunity, programme) = 1);
-- C1-S04  Distinguishable replay order
ALTER TABLE "Assertion" ALTER record_order TYPE bigint, ADD UNIQUE (record_order);
-- C1-S05  Observation evidence shape
ALTER TABLE "Observation" ADD CHECK ((outcome='seen') = (seen_version IS NOT NULL)),
  ADD CHECK (outcome <> 'absent_in_scope' OR coverage_ref IS NOT NULL);
