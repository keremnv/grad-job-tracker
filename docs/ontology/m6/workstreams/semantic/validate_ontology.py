"""Check Ossie v0.6 against the pinned schema and generate its tables. No database or network."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

import jsonschema
import ohi_linkml
import yaml

ROOT = Path(__file__).resolve().parents[5]
p = argparse.ArgumentParser(description=__doc__)
p.add_argument('--ossie-schema', type=Path, required=True)
schema = p.parse_args().ossie_schema.read_bytes()
assert sha256(schema).hexdigest() == '6533a58e345b918303182dc553c5a3ad3ecf79d9b24408d57487b0f9bde45630'
raw = (ROOT / 'src/jobwatch/analysis/graduate-job-watch.ossie.yaml').read_text()
BASE = '8b401365307eef4747a768549944a33c62611b96'   # Ossie v0.5, the commit this branch starts from
model = yaml.safe_load(raw)
old = yaml.safe_load(subprocess.check_output(['git', '-C', str(ROOT), 'show', BASE + ':src/jobwatch/analysis/graduate-job-watch.ossie.yaml'], text=True))
jsonschema.Draft202012Validator(json.loads(schema)).validate(model)
# Everything from v0.5 keeps its place and meaning, except the one concept that has never had a stored row.
pairs = list(zip(old['concepts'], model['concepts']))
assert [a['name'] for a, b in pairs if a != b] == ['ConditionClaim']
before, after = next((a, b) for a, b in pairs if a['name'] == 'ConditionClaim')
assert after['relationships'][:-2] == before['relationships'] and [r['name'] for r in after['relationships'][-2:]] == ['availability', 'condition_text']
assert set(before['requires']) - set(after['requires']) == {'ConditionClaim.modality'} and set(after['requires']) <= set(before['requires'])
with tempfile.TemporaryDirectory() as d:
    out = Path(d) / 'schema.yaml'
    with ohi_linkml.load_ossie(raw, schema_id='https://example.org/gjw/v0.6') as imported:
        assert not imported.not_imported.get('warnings'), imported.not_imported
        assert not any(i['severity'].lower() == 'error' for i in imported.report['issues'])
        out.write_text(imported.serialize())
    sql = subprocess.check_output([str(Path(sys.executable).with_name('gen-sqltables')), str(out)], text=True)
table = re.search(r'CREATE TABLE "ConditionClaim" \((.*?)\n\);', sql, re.S)[1]
print(table.strip())
assert 'availability' in table and not re.search(r'(modality|availability|condition_text) [^,]*NOT NULL', table) and re.search(r'kind [^,]*NOT NULL', table)
print('PASS: schema valid; only ConditionClaim changed; generated table has both optional values.')
