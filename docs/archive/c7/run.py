"""Offline integration test. Requires the C1 toolchain, C3 dependencies and PostgreSQL binaries."""

import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import extract

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent
if not __debug__:
    raise RuntimeError("Tests require assertions")


def generate(tmp):
    tool = os.environ.get("C1_PYTHON", sys.executable)
    src = DOCS / "c1/recruitment.ossie.yaml"
    schema = tmp / "schema.yaml"
    subprocess.run(
        [
            tool,
            "-c",
            """import ohi_linkml,sys,pathlib
with ohi_linkml.load_ossie(pathlib.Path(sys.argv[1]).read_text(),schema_id='https://example.org/gjw/c1') as m:
    assert not m.not_imported.get('warnings')
    pathlib.Path(sys.argv[2]).write_text(m.serialize())""",
            src,
            schema,
        ],
        check=True,
    )
    return subprocess.check_output(
        ["gen-sqltables", "--dialect", "postgresql", schema], text=True
    )


def lit(v):
    if v is None:
        return "NULL"
    return "'" + str(v).replace("'", "''") + "'"


def program(data):
    sql = []

    def add(table, *values, columns=""):
        sql.append(
            f'INSERT INTO "{table}" {columns} VALUES ('
            + ",".join(map(lit, values))
            + ");"
        )

    def stamp(step):
        return (
            datetime(2026, 12, 1, tzinfo=timezone.utc) + timedelta(hours=step)
        ).isoformat()

    for key in "ABC":
        add("Source", key, "html" if key == "B" else "lever", key)
        add("RecruitmentListing", key, key, "local-" + key)
    for route in ("M27", "D27"):
        add("RecruitmentOpportunity", route, "2027 intake " + route)
    # Fixed fixture registry. Only verified per-job routes can resolve automatically.
    registry = {
        "https://apply.example.org/jobs/" + route: route for route in ("M27", "D27")
    }
    for k in ("identity", "qualification", "timing", "review"):
        add("Transformation", k, k, "0.1" if k in ("qualification", "timing") else "1")

    def run(k, v, step):
        x = v + "-" + k
        add("Execution", x, k, stamp(step))
        add("Execution_input_documents", x, v)
        return x

    def support(a, v, role, span):
        eid = a + "-" + role
        path = span["path"] + "#" + str(span.get("ordinal", 0))
        add(
            "EvidenceLocator",
            eid,
            v,
            path,
            span["exact_quote"],
            span["start_offset"],
            span["end_offset"],
            "unicode_codepoint",
        )
        add("Assertion_support", a, eid)

    order = 0

    def claim(a, v, x, step, scope="graduate", reason=None):
        nonlocal order
        order += 1
        add(
            "Assertion",
            a,
            v,
            "human_correction" if reason else "system_interpretation",
            x,
            stamp(step),
            None,
            None,
            order,
            scope,
            reason,
        )

    for v, step in [("A1", 1), ("C1", 1), ("B1", 2), ("A2", 6), ("B2", 7)]:
        out = data[v]
        raw = out["raw"]
        r = json.loads(raw)
        for name, body, rep in [
            (v + "-raw", raw, "canonical JSON"),
            (v, out["text"], "C7-1 projection"),
        ]:
            add("DocumentVersion", name, extract.digest(body), rep)
            add("payload", name, body)
        add("DocumentVersion_derived_from", v, v + "-raw")
        add("ListingVersion", v, v[0], r["title"], None, r["apply"])
        for d in (v, v + "-raw"):
            add("ListingVersion_documents", v, d)
        add("envelope", v, json.dumps(out["result"]))
        x = run("identity", v, step)
        add("Execution_input_documents", x, v + "-raw")
        a = v + "-link"
        claim(a, v, x, step)
        add("IdentityClaim", a, a, "accepted", None, registry[r["apply"]], None)
        pos = raw.index(r["apply"])
        support(
            a,
            v + "-raw",
            "route",
            dict(
                path="apply",
                exact_quote=r["apply"],
                start_offset=pos,
                end_offset=pos + len(r["apply"]),
            ),
        )
        for k, result in out["result"].items():
            x = run(k, v, step)
            assert result["context"]["projected_sha256"] == out["text_hash"]
            if k == "qualification":
                add(
                    "Execution_reference_versions",
                    x,
                    result["context"]["grade_codes_sha256"],
                )
            for i, item in enumerate(result["candidates"]):
                if item["review_scope"]:
                    continue
                a = x + str(i)
                claim(a, v, x, step)
                fields = item["detail"]
                table = item["type"]
                pk = (
                    "qualification_claim_id"
                    if table == "QualificationClaim"
                    else "timing_claim_id"
                )
                add(
                    table,
                    a,
                    a,
                    *fields.values(),
                    columns="(" + ",".join([pk, "assertion", *fields]) + ")",
                )
                for role, loc in zip(
                    ["cue", "target", "binding"], item["evidence"], strict=True
                ):
                    support(a, v, role, loc)
                if "heading" in loc:
                    support(a, v, "heading", loc["heading"])
    # Simulate a reviewer recognising the heading without changing the employer document.
    x = run("review", "B1", 5)
    old = "B1-timing0"
    item = data["B1"]["result"]["timing"]["candidates"][0]
    assert item["evidence"][2]["heading"]["exact_quote"] == "Placement only"
    claim(
        "fix", "B1", x, 5, "placement", "Deadline applies to the placement section only"
    )
    sql.append(f"""INSERT INTO "TimingClaim" SELECT 'fix','fix',kind,wording,earliest,latest,precision_label,instant,zone_name
        FROM "TimingClaim" WHERE assertion='{old}';
        INSERT INTO "Assertion_support" SELECT 'fix',support_evidence_locator_id FROM "Assertion_support"
        WHERE "Assertion_assertion_id"='{old}';""")
    add("Assertion_supersedes", "fix", old)
    for i, (step, key, outcome, seen) in enumerate(
        [
            (1, "A", "seen", "A1"),
            (1, "C", "seen", "C1"),
            (2, "B", "seen", "B1"),
            (3, "A", "seen", "A1"),
            (4, "B", "inadequate_coverage", None),
            (6, "A", "seen", "A2"),
            (7, "B", "seen", "B2"),
            (8, "A", "absent_in_scope", None),
            (9, "A", "seen", "A2"),
        ]
    ):
        add(
            "Observation",
            str(i),
            key,
            str(step),
            None,
            outcome,
            "fixture" if outcome == "absent_in_scope" else None,
            seen,
            stamp(step),
            stamp(step),
        )
    return "\n".join(sql)


def test(data):
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        db = tmp / "db"
        ddl = generate(tmp)
        subprocess.run(
            ["initdb", "-D", db, "--locale=C", "-A", "trust", "-E", "UTF8"],
            check=True,
            stdout=subprocess.DEVNULL,
        )
        script = (
            (HERE / "read.sql")
            .read_text()
            .replace("-- INSERT FIXTURE", program(data))
            .replace("-- C4 FINDINGS", (DOCS / "c4/findings.sql").read_text())
            .replace("REPORT_PATH", str(tmp / "report"))
        )
        sql = (
            "BEGIN;\n"
            + ddl
            + "\n"
            + (DOCS / "c1/supplements.sql").read_text()
            + "\n"
            + script.removeprefix("BEGIN;")
        )
        r = subprocess.run(
            ["postgres", "--single", "-j", "-D", db, "postgres"],
            input=sql,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=True,
        )
        err = re.search("ERROR:|FATAL:|PANIC:", r.stdout)
        if err:
            raise RuntimeError(r.stdout[err.start() : err.start() + 750])
        print((tmp / "report").read_text())
        # Isolated single-user sessions roll back the schema on every failed test.
        cases = [
            (
                "-- INSERT FIXTURE",
                "UPDATE \"EvidenceLocator\" SET end_offset=end_offset+1 WHERE evidence_locator_id='A1-timing0-binding';",
                "publication failed",
            ),
            (
                "-- INSERT FIXTURE",
                'DELETE FROM "Assertion_support" WHERE "Assertion_assertion_id"=\'fix\';',
                "publication failed",
            ),
            (
                "-- INSERT FIXTURE",
                "UPDATE payload SET body=body||' ' WHERE id='A1-raw';",
                "digest mismatch",
            ),
            ("AND newer.recorded_at<=at_cut(n)", "", "unexpected days at 2"),
            (
                'OR EXISTS(SELECT FROM "Assertion" a WHERE a.about=c.v AND a.recorded_at=at_cut(n))',
                "",
                "replay diverged at 5",
            ),
            ("mode='complete' OR g IN (1,30)", "TRUE", "collapsed collection history"),
        ]
        for needle, mutation, expected in cases:
            if needle == "-- INSERT FIXTURE":
                damaged = sql.replace(
                    "CREATE VIEW faults AS", mutation + "\nCREATE VIEW faults AS"
                )
            else:
                assert needle in sql
                damaged = sql.replace(needle, mutation)
            result = subprocess.run(
                ["postgres", "--single", "-j", "-D", db, "postgres"],
                input=damaged,
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                check=True,
            )
            errors = re.findall(r"ERROR: +([^\n]+)", result.stdout)
            assert errors and expected in errors[0], (expected, errors[:1])
            print("caught", expected)


if __name__ == "__main__":
    retained = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv) > 1 else []
    test(extract.batch(retained))
