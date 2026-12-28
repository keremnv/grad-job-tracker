BEGIN;
SET LOCAL TIME ZONE 'UTC';
INSERT INTO "Source" VALUES ('s','fixture','board');
INSERT INTO "RecruitmentListing" VALUES ('l','s','native1');
DO $$
DECLARE
  r jsonb; ctx jsonb; item jsonb; loc jsonb; detail jsonb;
  v text; x text; a text; e text; n integer:=0; m integer:=0;
BEGIN
  FOR r IN SELECT value FROM jsonb_array_elements(convert_from(decode('FIXTURE_HEX','hex'),'UTF8')::jsonb) LOOP
    ctx:=r->'context';
    v:=ctx->>'listing_version';
    x:=ctx->>'run';
    INSERT INTO "ListingVersion" VALUES (v,'l');
    INSERT INTO "DocumentVersion" VALUES (v,ctx->>'projected_sha256',ctx->>'recipe');
    INSERT INTO "ListingVersion_documents" VALUES (v,v);
    INSERT INTO "Transformation" VALUES (x,ctx->>'transformation',ctx->>'revision');
    INSERT INTO "Execution" VALUES (x,x,'2026-10-01 10:00+01');
    INSERT INTO "Execution_input_documents" VALUES (x,v);
    IF ctx ? 'grade_codes_sha256' THEN
      INSERT INTO "Execution_reference_versions" VALUES (x,ctx->>'grade_codes_sha256');
    END IF;
    FOR item IN SELECT value FROM jsonb_array_elements(r->'candidates') LOOP
      n:=n+1;
      a:='a'||n;
      INSERT INTO "Assertion"(assertion_id,about,basis,produced_by,recorded_at,record_order)
        VALUES(a,v,'system_interpretation',x,'2026-10-01 10:00+01',n);
      detail:=item->'detail';
      IF item->>'type'='QualificationClaim' THEN
        INSERT INTO "QualificationClaim"(qualification_claim_id,assertion,modality,wording,classification_code)
          VALUES(a,a,(detail->>'modality')::"Modality",detail->>'wording',detail->>'classification_code');
        IF (SELECT jsonb_strip_nulls(to_jsonb(q)-'qualification_claim_id'-'assertion') FROM "QualificationClaim" q
            WHERE q.assertion=a) IS DISTINCT FROM detail THEN RAISE EXCEPTION 'grade mismatch'; END IF;
      ELSE
        INSERT INTO "TimingClaim"(timing_claim_id,assertion,kind,wording,earliest,latest,precision_label)
          VALUES(a,a,(detail->>'kind')::"TimingKind",detail->>'wording',(detail->>'earliest')::date,
                 (detail->>'latest')::date,detail->>'precision_label');
        IF (SELECT jsonb_strip_nulls(to_jsonb(t)-'timing_claim_id'-'assertion') FROM "TimingClaim" t
            WHERE t.assertion=a) IS DISTINCT FROM detail THEN RAISE EXCEPTION 'timing mismatch'; END IF;
      END IF;
      FOR loc IN SELECT value FROM jsonb_array_elements(item->'evidence') LOOP
        m:=m+1;
        e:='e'||m;
        INSERT INTO "EvidenceLocator" VALUES(e,v,ctx->>'source_path',loc->>'exact_quote',
          (loc->>'start_offset')::int,(loc->>'end_offset')::int,loc->>'offset_unit');
        INSERT INTO "Assertion_support" VALUES(a,e);
        IF NOT EXISTS (SELECT FROM "EvidenceLocator" l JOIN "Assertion_support" s ON s.support_evidence_locator_id=l.evidence_locator_id
          WHERE l.evidence_locator_id=e AND s."Assertion_assertion_id"=a AND l.document=v
          AND l.offset_unit='unicode_codepoint' AND l.exact_quote=substr(r->>'text',l.start_offset+1,l.end_offset-l.start_offset)
          AND l.exact_quote=loc->>'exact_quote') THEN RAISE EXCEPTION 'locator mismatch'; END IF;
      END LOOP;
    END LOOP;
  END LOOP;
  IF n<>4 OR m<>12 THEN RAISE EXCEPTION 'missing fixture'; END IF;
END $$;
-- These should fail at publication. They succeed even with C1 supplements.
DELETE FROM "Assertion_support" WHERE "Assertion_assertion_id"='a1';
DELETE FROM "QualificationClaim" WHERE assertion='a2';
INSERT INTO "QualificationClaim" VALUES ('extra','a3','required','unrelated');
UPDATE "EvidenceLocator" SET end_offset=-1 WHERE evidence_locator_id='e10';
INSERT INTO "Assertion_supersedes" VALUES ('a1','a2'),('a2','a1');
UPDATE "TimingClaim" SET earliest='2027-01-01',latest='2026-12-31' WHERE assertion='a4';
ROLLBACK;
