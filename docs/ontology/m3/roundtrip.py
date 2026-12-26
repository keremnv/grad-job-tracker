"""Validate current production-shaped Cassis types with independent Java UIMA."""
import argparse
from hashlib import sha256
from pathlib import Path
import subprocess
import tempfile
import cassis
from jobwatch.analysis import cas_analysis,projection

parser=argparse.ArgumentParser()
parser.add_argument('--uima-jar',type=Path,required=True)
parser.add_argument('--slf4j-jar',type=Path,required=True)
args=parser.parse_args()
jars=[args.uima_jar.resolve(),args.slf4j_jar.resolve()]
for path,expected in zip(jars,['d4139ca434ea572edd2314bcb55331d15c9b21a5100f5b94a08c208ea907fbdb',
                               'd3ef575e3e4979678dc01bf1dcce51021493b4d11fb7f1be8ad982877c16a1c0']):
    assert sha256(path.read_bytes()).hexdigest()==expected
def snap(c):
    def span(s):return (s.begin,s.end,s.get_covered_text())
    return (c.sofa_string,[(b.ordinal,b.fieldPath,span(b),span(b.heading) if b.heading else None) for b in c.select('gjw.SourceBlock')],
            [(span(b),span(b.cue),span(b.target),b.cue.kind,b.target.kind,b.target.value) for b in c.select('gjw.Binding')])
with tempfile.TemporaryDirectory() as tmp:
    d=Path(tmp)
    source={'retained_document':'synthetic','record':{'content':'<h2>🎓 Graduate intake</h2><p>Application deadline: 29 November 2027<br>Start date: June 2028</p><p>Required: 2:1</p>'}}
    p=projection.project(source)
    ts=cas_analysis.typesystem()
    ts.to_xml(d/'types.xml')
    (d/'m3.xmi').write_text(cas_analysis.annotate(p)['xmi'])
    subprocess.run(['java','-cp',':'.join(map(str,jars)),str(Path(__file__).with_name('RoundTrip.java').resolve()),'m3.xmi'],cwd=d,check=True)
    before=cassis.load_cas_from_xmi(d/'m3.xmi',typesystem=ts)
    after=cassis.load_cas_from_xmi(d/'java-m3.xmi',typesystem=ts)
    assert snap(before)==snap(after)
    print(f'PASS: document text, source blocks, offsets, heading links and {len(before.select("gjw.Binding"))} bindings.')
