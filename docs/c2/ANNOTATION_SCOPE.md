# C2 · Which annotations earn their place?

20 December 2026 · Working decision · [C1 model](../c1/recruitment.ossie.yaml) · [Structural probe](README.md)

**Default to levels 2 and 3 for selected concepts.** Normalise the mentions needed for retrieval and recognise the language that changes their meaning. Use level 4 selectively when pairing the wrong mentions could change a filter, date, identity or comparison. Preserve uncertain and unpaired mentions. Explore level 5 for alternative pathways after measuring errors. Defer general eligibility logic at level 6.

These levels describe capabilities. A deterministic rule may identify and link a label and value in one pass. Authoritative structured fields can bypass CAS analysis. In a simple case the mapping itself can make the association. Store a reusable CAS relationship if the association needs inspection, evaluation or reuse. Never infer that an unpaired cue applies to the whole listing.

## Work backwards from C1

| C1 detail | Normalised mention (2) | Context cue (3) | Selective link (4) and first-pass boundary |
| --- | --- | --- | --- |
| IdentityClaim | Organisation, source identifiers | Hiring, agency, client wording | Link employer role to organisation where explicit. Matching to canonical identity is C5. |
| ProgrammeMembershipClaim | Programme, intake | Programme heading, track | Link intake to programme only with scoped evidence. Retain alternatives for review. |
| RoleClaim | Role kind, occupation candidate | Graduate, intern, placement language | Bind to the advertised position if other positions are discussed. A reference to later graduate conversion does not reclassify an internship. |
| TimingClaim | Date, month, window, year with original precision | Opens, deadline, employment start, graduation, rolling, early closure | Prioritise event-to-date. Distinguish a policy from a dated event. Never manufacture a day or timezone. |
| LocationClaim | Place, work pattern | Offered, possible placement, residence, office mention | Bind availability to a place before declaring an offered location. Defer automatic exclusion on ambiguous scope. |
| QualificationClaim | Degree level, classification, comparator, academic subject | Required, preferred, accepted, waived, enrolment, exception | Prioritise modality-to-target. Keep alternative clauses intact. A grade alone cannot imply a minimum. |
| CompensationClaim | Amount, currency, period | Base, bonus, allowance, site | Bind component, period and site before comparison. Never combine separate offices. |
| ConditionClaim | Experience quantity, clearance, sponsorship, duration | Negation, already held, eligible to obtain, desirable | Bind negation and modality to the exact condition before filtering. Leave complex conditions to the agent. |

Only timing and grade examples below are exercised. The other rows define a backlog. Responsibilities remain inspectable as text. Observations, source identity keys, timestamps of collection and execution history come from operational records.

## C2 to C3 handoff

C2 supplies the input version, projected representation and recipe, exact text, field or structural path, span offsets with units, candidate normalisation and any evidenced link to a cue. Retain heading ancestry and explicit breaks such as HTML br. A versioned projection must change when the processing recipe changes. Represent links between occurrences, including when their values repeat. Keep the original evidence accessible.

C3 consumes these and any structured fields under a versioned mapping. It decides whether to emit a scoped claim, preserve conflicting readings, or leave interpretation unresolved. Cite both cue and target. Confidence in a grade mention is separate from confidence that it is mandatory. C4 checks storage constraints. The first two contracts should cover timing and qualification. Keep a direct interpretation baseline using the same contextual text. Compare binding correctness, supported claims, false exclusions, abstentions and processing cost on held-out cases before promoting a rule.

## Small experiment

Five synthetic examples and one paragraph from the retained Graphcore internship were checked. A pair of examples had the same unordered grades and modality cues with opposite pairings. A repeated grade kept separate associations. A bare grade and a conditional alternative produced no automatic links. The real paragraph yielded June 2027 as the start month and 29 November 2026 as the application deadline date. The fixture does not resolve what midnight means or assert that the role was open until then.

The earlier text projection used get_text() without inserting separators for br elements. In this paragraph that merged labels into adjacent values. The probe explicitly preserves these line boundaries. Input is a selected paragraph, not a full document.

Cassis and a Java UIMA XMI round trip preserved all eight emitted links across the six fixtures. Java reserialises the CAS. Python checks the cue and target spans. This is a narrow representation and rule test using fixture-specific vocabulary, not evidence of general accuracy. Level 3 still retains text and offsets, so an agent or C3 can derive the same relationships later. The benefit under test is making them explicit once for repeated use.

## Reproduce

Save probe.py and RoundTrip.java from the [structural probe](README.md) beside the following binding.py in a fresh test directory. Use the same dependencies and segmentation.jar. The new descriptor adds gjw.Mention and gjw.Binding. The minimal probe uses projected text offsets only, pending integration with SourceBlock. Run with assertions enabled.

```sh
python binding.py
java -cp 'uima.jar:slf.jar' RoundTrip.java bind*.xmi
python binding.py --java
```

To include the sixth fixture, provide the original inputs.json described in the earlier experiment and add --retained to both Python commands. The existing Java helper reports heading links, which are unused in this test.

```python
"""Small scope test, run beside probe.py. No domain assertions are published."""
from pathlib import Path
import re, json, html, sys
from bs4 import BeautifulSoup
import cassis
from probe import descriptor, STRING

ts = descriptor()
mention = ts.create_type(name="gjw.Mention", supertypeName="uima.tcas.Annotation")
link = ts.create_type(name="gjw.Binding", supertypeName="uima.tcas.Annotation")
for name in ("kind","value"):
    ts.create_feature(domainType=mention,name=name,rangeType=STRING)
for name in ("cue","target"):
    ts.create_feature(domainType=link,name=name,rangeType=mention)
ts.to_xml(Path("types.xml"))
patterns = {
    "date": r"June 2027|29th November 2026",
    "grade": r"2:[12]",
    "event": r"Start date|Application deadline",
    "modality": r"Required|Preferred"
}
values = {"June 2027":"2027-06","29th November 2026":"2026-11-29",
          "2:1":"UK_2_1","2:2":"UK_2_2"}
def snapshot(cas):
    def key(m):
        return m.kind,m.value,m.begin,m.end,m.get_covered_text()
    return ([key(m) for m in cas.select("gjw.Mention")],
            [(key(b.cue),key(b.target)) for b in cas.select("gjw.Binding")])

def test(i,text,expected):
    cas=cassis.Cas(typesystem=ts)
    cas.sofa_string=text
    for kind,pat in patterns.items():
        for m in re.finditer(pat,text):
            value=values.get(m[0],m[0].lower())
            cas.add(mention(kind=kind,value=value,begin=m.start(),end=m.end()))
    for line in re.finditer(r"[^\n]+",text):
        tokens=[m for m in cas.select("gjw.Mention")
                if line.start()<=m.begin and m.end<=line.end()]
        if len(tokens)!=2: continue
        cue,target=tokens
        if (cue.kind,target.kind) not in {("event","date"),("modality","grade")}: continue
        if not re.fullmatch(r"(Start date|Application deadline|Required|Preferred)\s*:\s*(Midnight,\s*)?"+re.escape(target.get_covered_text()),line[0].strip()): continue
        cas.add(link(begin=cue.begin,end=target.end,cue=cue,target=target))
    ms,bs=snapshot(cas)
    pairs=[(a[1],b[1]) for a,b in bs]
    assert pairs==expected,(i,pairs)
    p=Path(f"bind{i}.xmi")
    p.write_text(cas.to_xmi())
    assert snapshot(cassis.load_cas_from_xmi(p,typesystem=ts))==(ms,bs)
    if "--java" in sys.argv:
        assert snapshot(cassis.load_cas_from_xmi(Path("java-"+p.name),typesystem=ts))==(ms,bs)
    print(i,pairs)
    return sorted(m[1] for m in ms)

a=test(0,"Required: 2:1\nPreferred: 2:2",[("required","UK_2_1"),("preferred","UK_2_2")])
b=test(1,"Preferred: 2:1\nRequired: 2:2",[("preferred","UK_2_1"),("required","UK_2_2")])
assert a==b
test(2,"Required: 2:1 or 2:2 with experience",[])
test(3,"2:1",[])
test(4,"Required: 2:1\nPreferred: 2:1",[("required","UK_2_1"),("preferred","UK_2_1")])
if "--retained" in sys.argv:
    record=json.loads(Path("inputs.json").read_text())[1]
    assert record["id"]=="84d4cbd6-039f-431b-9350-62ab820807d3"
    p=BeautifulSoup(html.unescape(record["content"]),"html.parser").find("p")
    for br in p.find_all("br"): br.replace_with("\n")
    test(5,p.get_text(),[("start date","2027-06"),("application deadline","2026-11-29")])
```
