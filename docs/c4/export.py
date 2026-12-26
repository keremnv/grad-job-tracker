"""Use C3 Python environment. Arguments: C3 directory and synthetic C2 fixture directory."""

import json
import runpy
import sys
from pathlib import Path

folder = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(folder))
sys.argv[1] = "recruitment.ossie.yaml"
probe = runpy.run_path(str(folder / "check.py"))
rows = []
for i, name in [(0, "qualification"), (5, "timing")]:
    doc = probe["fixture"](i)
    result = probe["execute"](doc)[name]
    assert len(result["candidates"]) == 2 and not result["unresolved"]
    rows.append(dict(text=doc["cas"].sofa_string, **result))
Path("cases.json").write_text(json.dumps(rows))
