# C2 · Document and annotation contract 0.1

20 December 2026 · Python-first experiment · [C1 decision](../c1/PROPERTY_DECISIONS.md) · [Earlier interchange probe](../CORE_CAS_PROBE.md)

[Annotation scope and relationship experiment](ANNOTATION_SCOPE.md) · C1 coverage, selective Level 4 links and the C3 handoff.

**Proposed analysis unit.** One immutable, derived text projection per input document version and projection recipe. Preserve the original payload separately. Structured values can map directly to C1. An annotation addresses the projected text and points back to its source field. A heading provides context, not proof of an obligation.

| Type | Origin | Function |
| --- | --- | --- |
| Div, Heading, Paragraph | DKPro Core segmentation 2.5.0, selected definitions from LexicalUnits.xml | Structural spans, with Div as base |
| gjw.ListItem | Local Div subtype | Preserve a distinct item, even if its wording repeats |
| gjw.SourceBlock | Local annotation | Bind a structural span to the retained input version, field path, zero-based ordinal and optional heading reference |
| gjw.Cue | Local experimental annotation | Link an exact phrase, kind and block. A cue is an observation about text, not a qualification or timing conclusion. |

## Handoff to C3

- A grade cue links to its item and governing heading. Cite both when deriving modality. Do not infer mandatory status from a bare grade.
- Keep an experience alternative in its full clause. Resolve what it modifies before publishing any exception.
- Keep rolling and no-deadline cues independent. Neither establishes present availability.
- A source block can be useful without cues. Preserve the underlying text for agent inspection. Keep structured source values available to the independent direct mapping path.

## Results and scope

Loaded the three original DKPro XML type definitions from the published archive into Cassis, added local types, created annotations with Python and wrote XMI. Used Java UIMA as an independent reader and writer. Compared text, type, offsets, source paths, ordinals, version IDs, linked heading spans and cue-to-block links on both round trips.

| Retained fixture | Blocks | Heading links | Narrow cue rules fired |
| --- | ---: | ---: | --- |
| Palantir Lever lists | 11 | 8 | None |
| Graphcore Greenhouse content | 36 | 26 | Equivalent experience |
| Cambridge Consultants Greenhouse content | 28 | 25 | No deadline and rolling basis |
| Synthetic repeated grade | 5 | 2 | Three grades |

All comparisons passed. The control used identical grade text in a required list, a preferred list and an untitled list. The final item had no heading despite the previous list. A non-BMP character preceded the first grade. The Palantir case had no matching cue, which says nothing about the presence of other requirements.

**Limits.** This proves selected type interoperability. It does not test DKPro readers, semantic accuracy, native Java extraction or performance. This fixture uses the original version ID plus paths and parsed block ordinals. Before publication add an immutable derived representation ID, recipe version, explicit offset units and verified backreferences. Test nested lists, heading scope, links, tables, malformed HTML, missing segments and competing source fields. The fixture has one text view. It does not guarantee lossless input coverage. Do not interpret successful round trips as correct headings.

## Reproduce

Save the code blocks as probe.py and RoundTrip.java. Use the Python and Java dependencies and three-record inputs.json from the [earlier probe](../CORE_CAS_PROBE.md). An empty JSON array runs just the control. Download [DKPro segmentation 2.5.0](https://repo.maven.apache.org/maven2/org/dkpro/core/dkpro-core-api-segmentation-asl/2.5.0/dkpro-core-api-segmentation-asl-2.5.0.jar) as segmentation.jar. The script verifies its digest and extracts only the three definitions. Use a fresh directory and leave Python assertions enabled.

```sh
python probe.py inputs.json
java -cp 'uima.jar:slf.jar' RoundTrip.java [0-9]*.xmi
python probe.py inputs.json --java
```

### probe.py

```python
"""C2 review fixture. Run in a disposable working directory, with assertions enabled."""
import hashlib
import html
import io
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from zipfile import ZipFile

import cassis
from bs4 import BeautifulSoup

PREFIX = "de.tudarmstadt.ukp.dkpro.core.api.segmentation.type."
NS = "{http://uima.apache.org/resourceSpecifier}"
STRING = "uima.cas.String"

def descriptor():
    jar = Path("segmentation.jar").read_bytes()
    if hashlib.sha256(jar).hexdigest() != "dc872bc1b4d3eac29b70112b5978972875b25d277a7a41c67f00846063c7dd6d":
        raise ValueError("Expected DKPro segmentation 2.5.0")
    with ZipFile(io.BytesIO(jar)) as stream:
        root = ET.fromstring(stream.read("desc/type/LexicalUnits.xml"))
    # Pull only the self-contained structure types, without unrelated POS dependencies.
    types = root.find(NS+"types")
    for node in list(types):
        if node.findtext(NS+"name") not in {PREFIX+t for t in ("Div","Heading","Paragraph")}:
            types.remove(node)
    for node in root.findall(NS+"imports"):
        root.remove(node)
    ts = cassis.load_typesystem(io.BytesIO(ET.tostring(root)))
    item = ts.create_type(name="gjw.ListItem", supertypeName=PREFIX+"Div")
    block = ts.create_type(name="gjw.SourceBlock", supertypeName="uima.tcas.Annotation")
    cue = ts.create_type(name="gjw.Cue", supertypeName="uima.tcas.Annotation")
    for t, fields in [(block, dict(version=STRING, fieldPath=STRING, ordinal="uima.cas.Integer",
                                   structure=PREFIX+"Div", heading=PREFIX+"Heading")),
                      (cue, dict(kind=STRING, block="gjw.SourceBlock"))]:
        for name, target in fields.items():
            ts.create_feature(domainType=t, name=name, rangeType=target)
    return ts

def rows(r):
    if r.get("lists") is not None:
        for i, group in enumerate(r["lists"]):
            path = f"lists[{i}]"
            title = group.get("text","")
            # Explicitly reset context even if the next list has no title.
            yield "heading", path+".text", 0, title, 1
            soup = BeautifulSoup(group["content"],"html.parser")
            for j, li in enumerate(soup.find_all("li")):
                yield "li", path+".content", j, li.get_text(), 0
    else:
        # Greenhouse fixtures have exactly one layer of escaped HTML.
        soup = BeautifulSoup(html.unescape(r["content"]),"html.parser")
        for i, el in enumerate(soup.find_all(["h1","h2","h3","h4","h5","h6","li","p"])):
            if el.find_parent(["li","p"]):
                continue
            rank = int(el.name[1]) if el.name.startswith("h") else 0
            yield "heading" if rank else el.name, "content", i, el.get_text(), rank

def build(r, ts):
    cas = cassis.Cas(typesystem=ts)
    blocks = list(rows(r))
    cas.sofa_string = "\n".join(b[3] for b in blocks)
    stack, offset = [], 0
    kinds = {"heading": PREFIX+"Heading","li":"gjw.ListItem","p":PREFIX+"Paragraph"}
    for kind, path, ordinal, text, rank in blocks:
        while rank and stack and stack[-1][0] >= rank:
            stack.pop()
        end = offset+len(text)
        if text:
            structure = ts.get_type(kinds[kind])(begin=offset,end=end,divType=kind)
            anchor = ts.get_type("gjw.SourceBlock")(
                begin=offset,end=end,version=r["id"],fieldPath=path,ordinal=ordinal,
                structure=structure,heading=stack[-1][1] if stack else None)
            cas.add(structure)
            cas.add(anchor)
            if rank:
                stack.append((rank,structure))
            for pattern,label in [(r"\b2:1\b","grade"),(r"equivalent experience","alternative"),
                                  (r"rolling basis","rolling"),(r"no deadline","no_deadline")]:
                for match in re.finditer(pattern,text,re.I):
                    cas.add(ts.get_type("gjw.Cue")(begin=offset+match.start(),end=offset+match.end(),
                                                    kind=label,block=anchor))
        offset = end+1
    return cas

def snapshot(cas):
    def span(x):
        return (x.type.name,x.begin,x.end,x.get_covered_text()) if x else None
    def block(b):
        assert span(b)[1:]==span(b.structure)[1:]
        return b.version,b.fieldPath,b.ordinal,span(b.structure),span(b.heading)
    return (cas.sofa_string, [block(b) for b in cas.select("gjw.SourceBlock")],
            [(c.kind,span(c),block(c.block)) for c in cas.select("gjw.Cue")])

def main():
    ts = descriptor()
    ts.to_xml(Path("types.xml"))
    records = json.loads(Path(sys.argv[1]).read_text()) if len(sys.argv)>1 else []
    records.append({"id":"control","lists":[{"text":h,"content":"<li>2:1</li>"}
                     for h in ["🎓 Required","Preferred",""]]})
    for i,record in enumerate(records):
        cas = build(record,ts)
        before = snapshot(cas)
        file = Path(f"{i}.xmi")
        file.write_text(cas.to_xmi())
        assert snapshot(cassis.load_cas_from_xmi(file,typesystem=ts))==before
        if "--java" in sys.argv:
            assert snapshot(cassis.load_cas_from_xmi(Path("java-"+file.name),typesystem=ts))==before
        if record["id"]=="control":
            assert [(b[-1][-1] if b[-1] else None) for _,_,b in before[2]]==["🎓 Required","Preferred",None]
        print(i,len(before[1]),sum(bool(b[-1]) for b in before[1]),[x[0] for x in before[2]])

if __name__=="__main__":
    main()
```

### RoundTrip.java

```java
import java.io.*;
import org.apache.uima.UIMAFramework;
import org.apache.uima.util.*;
import org.apache.uima.cas.*;
class RoundTrip {
    public static void main(String[] args) throws Exception {
        var types = UIMAFramework.getXMLParser().parseTypeSystemDescription(
            new XMLInputSource("types.xml"));
        CAS cas = CasCreationUtils.createCas(types, null, null);
        var block = cas.getTypeSystem().getType("gjw.SourceBlock");
        var heading = block.getFeatureByBaseName("heading");
        for (String name : args) {
            cas.reset();
            try (var in = new FileInputStream(name)) {
                CasIOUtils.load(in, cas);
            }
            int count = 0;
            for (var b : cas.getAnnotationIndex(block)) {
                b.getCoveredText();
                if (b.getFeatureValue(heading) != null) count++;
            }
            System.out.println(name + " heading links " + count);
            try (var out = new FileOutputStream("java-" + name)) {
                CasIOUtils.save(cas, out, SerialFormat.XMI);
            }
        }
    }
}
```
