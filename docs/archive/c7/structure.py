"""C2 structural adapter extracted for the C7 experiment."""

import hashlib
import html
import io
import re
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
    if (
        hashlib.sha256(jar).hexdigest()
        != "dc872bc1b4d3eac29b70112b5978972875b25d277a7a41c67f00846063c7dd6d"
    ):
        raise ValueError("Expected DKPro segmentation 2.5.0")
    with ZipFile(io.BytesIO(jar)) as stream:
        root = ET.fromstring(stream.read("desc/type/LexicalUnits.xml"))
    # Pull only the self-contained structure types, without unrelated POS dependencies.
    types = root.find(NS + "types")
    for node in list(types):
        if node.findtext(NS + "name") not in {
            PREFIX + t for t in ("Div", "Heading", "Paragraph")
        }:
            types.remove(node)
    for node in root.findall(NS + "imports"):
        root.remove(node)
    ts = cassis.load_typesystem(io.BytesIO(ET.tostring(root)))
    ts.create_type(name="gjw.ListItem", supertypeName=PREFIX + "Div")
    block = ts.create_type(name="gjw.SourceBlock", supertypeName="uima.tcas.Annotation")
    cue = ts.create_type(name="gjw.Cue", supertypeName="uima.tcas.Annotation")
    for t, fields in [
        (
            block,
            dict(
                version=STRING,
                fieldPath=STRING,
                ordinal="uima.cas.Integer",
                structure=PREFIX + "Div",
                heading=PREFIX + "Heading",
            ),
        ),
        (cue, dict(kind=STRING, block="gjw.SourceBlock")),
    ]:
        for name, target in fields.items():
            ts.create_feature(domainType=t, name=name, rangeType=target)
    return ts


def rows(r):
    if r.get("lists") is not None:
        for i, group in enumerate(r["lists"]):
            path = f"lists[{i}]"
            title = group.get("text", "")
            # Explicitly reset context even if the next list has no title.
            yield "heading", path + ".text", 0, title, 1
            soup = BeautifulSoup(group["content"], "html.parser")
            for br in soup.find_all("br"):
                br.replace_with("\n")
            for j, li in enumerate(soup.find_all("li")):
                yield "li", path + ".content", j, li.get_text(), 0
    else:
        # Greenhouse fixtures have exactly one layer of escaped HTML.
        soup = BeautifulSoup(html.unescape(r["content"]), "html.parser")
        for br in soup.find_all("br"):
            br.replace_with("\n")
        for i, el in enumerate(
            soup.find_all(["h1", "h2", "h3", "h4", "h5", "h6", "li", "p"])
        ):
            if el.find_parent(["li", "p"]):
                continue
            rank = int(el.name[1]) if el.name.startswith("h") else 0
            yield "heading" if rank else el.name, "content", i, el.get_text(), rank


def build(r, ts):
    cas = cassis.Cas(typesystem=ts)
    blocks = list(rows(r))
    cas.sofa_string = "\n".join(b[3] for b in blocks)
    stack, offset = [], 0
    kinds = {
        "heading": PREFIX + "Heading",
        "li": "gjw.ListItem",
        "p": PREFIX + "Paragraph",
    }
    for kind, path, ordinal, text, rank in blocks:
        while rank and stack and stack[-1][0] >= rank:
            stack.pop()
        end = offset + len(text)
        if text:
            structure = ts.get_type(kinds[kind])(begin=offset, end=end, divType=kind)
            anchor = ts.get_type("gjw.SourceBlock")(
                begin=offset,
                end=end,
                version=r["id"],
                fieldPath=path,
                ordinal=ordinal,
                structure=structure,
                heading=stack[-1][1] if stack else None,
            )
            cas.add(structure)
            cas.add(anchor)
            if rank:
                stack.append((rank, structure))
            for pattern, label in [
                (r"\b2:1\b", "grade"),
                (r"equivalent experience", "alternative"),
                (r"rolling basis", "rolling"),
                (r"no deadline", "no_deadline"),
            ]:
                for match in re.finditer(pattern, text, re.I):
                    cas.add(
                        ts.get_type("gjw.Cue")(
                            begin=offset + match.start(),
                            end=offset + match.end(),
                            kind=label,
                            block=anchor,
                        )
                    )
        offset = end + 1
    return cas
