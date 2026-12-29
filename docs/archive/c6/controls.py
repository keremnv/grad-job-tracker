from pathlib import Path
from subprocess import run
import tempfile

s = Path("replay.sql").read_text()
for n, a, b, expected in [
    ("miss new evidence", "ARRAY[old_scope,e.subject]", "ARRAY[old_scope,CASE WHEN e.step=4 THEN NULL ELSE e.subject END]", "cache mismatch 4"),
    ("miss old subject", "ARRAY[old_scope,e.subject]", "ARRAY[CASE WHEN e.step=5 THEN NULL ELSE old_scope END,e.subject]", "cache mismatch 5"),
    ("ignore policy", "IF e.op='policy' THEN", "IF false THEN", "cache mismatch 8"),
    ("count mirrors", "count(DISTINCT a.origin)<", "count(a.claim)<", "unexpected interpretation 9"),
]:
    with tempfile.TemporaryDirectory() as d:
        Path(d, "replay.sql").write_text(s.replace(a,b))
        p=run(["sh",str(Path("run.sh").resolve())],cwd=d,text=True,capture_output=True)
        if not p.returncode or expected not in p.stdout:
            raise RuntimeError((n,p.stdout,p.stderr))
        print(n,expected)
