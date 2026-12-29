# Core integration experiment 01 · CAS interchange and revisions

20 December 2026 · Isolated feasibility test · No production changes

**Working choice.** Start in Python with Cassis. Keep XMI plus the type descriptor as a tested batch boundary for Java components. Introduce a Java processing stage if it improves a defined task. No network service is needed for this experiment. No runtime performance or extraction quality comparison has been made.

### What passed

Python 3.12 and Hamilton ran blocks → analysis → inspect_blocks. Cassis created and read a single text view. A Java 21 batch loaded that type system and each XMI into Apache UIMA and wrote it again. Python compared every selected block's text, begin/end, local path, version ID, kind and linked heading values against the pre-serialisation projection on both paths.

| Retained input | Blocks | Heading links | Python XMI bytes |
| --- | ---: | ---: | ---: |
| Palantir, Lever lists only | 11 | 8 | 2847 |
| Graphcore, Greenhouse content | 36 | 26 | 11759 |
| Cambridge Consultants, Greenhouse content | 28 | 25 | 7813 |
| Synthetic duplicate grade with a non-BMP character before it | 4 | 2 | 816 |

The Palantir engineering-background item retained its “What We Require” heading. Graphcore's experience alternative stayed in the same block as its degree clause. Cambridge Consultants' rolling policy survived as text. For the synthetic example, two identical grade mentions remained linked to different headings. Java only read and reserialised the data. This test did not compare Java and Python extractors.

### What the backend needs from provenance

Use a small indexed path from assertion to execution, immutable input versions and supporting locators. Record supersession separately. Keep the detailed explanation available to agents. A UI search can use current projections. A correction can look up affected historical claims by locator. A new rule that might discover previously missed claims requires broader dependency analysis.

The in-memory SQLite illustration below intentionally assigned both synthetic grades the same modality. A correction scoped to the second heading found one prior assertion and superseded it. Both claims were required at cutoff 1. At cutoff 2 only the second became preferred. The manual correction stands in for an interpretation decision. This tests the readback and impact lookup, not automated interpretation or the PostgreSQL design.

### Limits and next check

This is a custom minimal Block descriptor, not the full DKPro Core type system. The heading rule uses the most recent heading, which need not govern every subsequent paragraph. Ordinals refer to parsed text blocks, not raw HTML offsets. Only selected elements are included. No raw advert is committed. Compare the direct and annotated paths on identical blocks with required, preferred, conditional and missing-context cases, with original field and version locators. Require the same content to produce different interpretations when context justifies it.

### Reproduction

Save the three code blocks under the indicated names. Install dkpro-cassis 0.12.0, beautifulsoup4 4.15.0 and sf-hamilton 1.90.0. Use org.apache.uima:uimaj-core:3.6.1 and org.slf4j:slf4j-api:1.7.36 as uima.jar and slf.jar. Run in an empty temporary directory with assertions enabled.

For the original inputs, take the parsed native evidence for the following version IDs, in order. Build inputs.json as an array of objects with id set to the version UUID and lists (Lever) or content (Greenhouse) copied unchanged from the record.

- fe42f68d-a0d9-425b-980b-3dc023d664eb
- 84d4cbd6-039f-431b-9350-62ab820807d3
- 5b473af5-e5d9-4917-be4d-f6c4ebf4522d

For a self-contained run without retained records, use the following synthetic substitutes. Counts in the table above apply to the original inputs.

```json
[{"id":"a","lists":[{"text":"What We Require","content":"<li>Engineering background</li>"}]},
 {"id":"b","content":"&lt;h2&gt;Skills&lt;/h2&gt;&lt;p&gt;Equivalent experience&lt;/p&gt;"},
 {"id":"c","content":"&lt;p&gt;Applications on a rolling basis&lt;/p&gt;"}]
```

```sh
python probe.py
java -cp 'uima.jar:slf.jar' RoundTrip.java [0-3].xmi
python probe.py --verify-java
python revision.py
```

#### probe.py

```python
import html, json, sys
from pathlib import Path
import cassis
from bs4 import BeautifulSoup
from hamilton import driver

_ts = cassis.TypeSystem()
_block = _ts.create_type(name="gjw.Block", supertypeName="uima.tcas.Annotation")
for _name in ("version", "path", "kind"):
    _ts.create_feature(domainType=_block, name=_name, rangeType="uima.cas.String")
_ts.create_feature(domainType=_block, name="heading", rangeType=_block)

def blocks(record: dict) -> list:
    rows = []
    if record.get("lists"):
        for i, group in enumerate(record["lists"]):
            path = f"lists[{i}]"
            rows.append(("heading", path+".text", group["text"]))
            li = BeautifulSoup(group["content"],"html.parser").find_all("li")
            rows.extend(("item", f"{path}.content/li[{j}]", el.get_text())
                        for j, el in enumerate(li))
    else:
        soup = BeautifulSoup(html.unescape(record["content"]),"html.parser")
        for i, el in enumerate(soup.find_all(["h1","h2","h3","h4","h5","h6","li","p"])):
            if el.find_parent(["p","li"]): continue
            rows.append(("heading" if el.name.startswith("h") else el.name,
                         f"content/block[{i}]", el.get_text()))
    return rows

def analysis(blocks: list, record: dict) -> str:
    cas = cassis.Cas(typesystem=_ts)
    cas.sofa_string = "\n".join(row[2] for row in blocks)
    offset, parent = 0, None
    for kind, path, text in blocks:
        b = _block(begin=offset,end=offset+len(text),version=record["id"],
                   path=path,kind=kind,heading=None if kind=="heading" else parent)
        cas.add(b)
        if kind=="heading": parent = b
        offset += len(text)+1
    return cas.to_xmi()

def inspect_blocks(analysis: str) -> list:
    cas = cassis.load_cas_from_xmi(analysis, typesystem=_ts)
    def info(b):
        return (b.version,b.kind,b.path,b.begin,b.end,b.get_covered_text())
    return [(info(b),info(b.heading) if b.heading else None)
            for b in cas.select("gjw.Block")]

def _run():
    _ts.to_xml(Path("types.xml"))
    graph = driver.Builder().with_modules(sys.modules[__name__]).build()
    records = json.loads(Path("inputs.json").read_text())
    records.append({"id":"synthetic","lists":[
        {"text":title,"content":"<li>2:1</li>"} for title in ["🎓 Required","Preferred"]]})
    for i, record in enumerate(records):
        result = graph.execute(["blocks","analysis","inspect_blocks"],inputs={"record":record})
        rows = result["blocks"]
        ref, offset, expected = None, 0, []
        for kind,path,text in rows:
            data = (record["id"],kind,path,offset,offset+len(text),text)
            expected.append((data,None if kind=="heading" else ref))
            if kind=="heading": ref=data
            offset+=len(text)+1
        assert expected and result["inspect_blocks"]==expected
        p=Path(f"{i}.xmi")
        p.write_text(result["analysis"])
        if "--verify-java" in sys.argv:
            assert inspect_blocks(Path("java-"+p.name).read_text())==expected
        print(i,len(rows),sum(bool(h) for _,h in expected),p.stat().st_size)
        for d,h in expected:
            if any(k in d[-1] for k in ["Engineering background","Equivalent experience","rolling basis","2:1"]):
                print(d[2], d[-1][:45], h[-1][:42] if h else None)

if __name__=="__main__": _run()
```

#### RoundTrip.java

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
        var block = cas.getTypeSystem().getType("gjw.Block");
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

#### revision.py

```python
from probe import inspect_blocks
from pathlib import Path
import sqlite3
rows = inspect_blocks(Path("3.xmi").read_text())
db = sqlite3.connect(":memory:")
db.executescript("""
CREATE TABLE claim(id TEXT PRIMARY KEY, modality TEXT, recorded INTEGER, replaces TEXT REFERENCES claim);
CREATE TABLE support(claim_id TEXT REFERENCES claim, version TEXT, path TEXT,
 PRIMARY KEY (claim_id, version, path));
""")
for i,(item,heading) in enumerate((p for p in rows if p[1]),1):
    assert item[-1]=="2:1"
    db.execute("INSERT INTO claim VALUES (?,?,1,NULL)",(str(i),"required"))
    for block in (heading,item):
        db.execute("INSERT INTO support VALUES (?,?,?)",(str(i),block[0],block[2]))
# A correction to the interpretation of the second heading. No new employer observation.
affected=db.execute("SELECT claim_id FROM support WHERE version=? AND path=?",
                    ("synthetic","lists[1].text")).fetchall()
assert affected==[("2",)]
db.execute("INSERT INTO claim VALUES ('3','preferred',2,'2')")
db.execute("INSERT INTO support SELECT '3',version,path FROM support WHERE claim_id='2'")
def visible(t):
    return db.execute("""SELECT id,modality FROM claim c WHERE recorded<=?
      AND NOT EXISTS (SELECT 1 FROM claim r WHERE r.replaces=c.id AND r.recorded<=?)
      ORDER BY id""",(t,t)).fetchall()
assert visible(1)==[("1","required"),("2","required")]
assert visible(2)==[("1","required"),("3","preferred")]
print(visible(1),visible(2))
```
