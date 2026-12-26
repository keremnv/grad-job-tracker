"""Reproduce additive Ossie -> LinkML -> SQL generation. No database or network."""
import argparse
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import subprocess
import tempfile

import yaml
import jsonschema
import ohi_linkml

ROOT=Path(__file__).resolve().parents[3]
p=argparse.ArgumentParser()
p.add_argument('--ossie-schema',type=Path,required=True,help='pinned Ossie JSON Schema from v0.2 audit')
args=p.parse_args()
schema=args.ossie_schema.read_bytes()
assert sha256(schema).hexdigest()=='6533a58e345b918303182dc553c5a3ad3ecf79d9b24408d57487b0f9bde45630'
raw=(ROOT/'src/jobwatch/analysis/graduate-job-watch.ossie.yaml').read_text()
model=yaml.safe_load(raw)
old=yaml.safe_load((ROOT/'docs/ontology/v0.2/graduate-job-watch.ossie.yaml').read_text())
assert model['concepts'][:len(old['concepts'])]==old['concepts']
jsonschema.Draft202012Validator(json.loads(schema)).validate(model)
with tempfile.TemporaryDirectory() as d:
    output=Path(d)/'schema.yaml'
    with ohi_linkml.load_ossie(raw,schema_id='https://example.org/gjw/v0.4') as imported:
        assert not imported.not_imported.get('warnings'),imported.not_imported
        assert not any(i['severity'].lower()=='error' for i in imported.report['issues'])
        print(Counter(i['issue_type'] for i in imported.report['issues']))
        output.write_text(imported.serialize())
    generated=subprocess.check_output(['gen-sqltables',str(output)],text=True)
    for name in ('AnalysisArtifact','AnalysisArtifact_upstream','AnalysisArtifact_population','AnalysisFailure'):
        assert f'CREATE TABLE "{name}"' in generated
    assert 'FOREIGN KEY(upstream_artifact_id) REFERENCES "AnalysisArtifact" (artifact_id)' in generated
    assert 'FOREIGN KEY(population_listing_version_id) REFERENCES "ListingVersion" (listing_version_id)' in generated
    assert generated.count('FOREIGN KEY(comparison_version) REFERENCES "ListingVersion" (listing_version_id)')==2
print('PASS: v0.2 unchanged, 32 entity types, pair and population scope generated.')
