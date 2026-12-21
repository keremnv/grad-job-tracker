"""Convert an approved private manifest of saved HTML responses to a frozen graph."""

import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

from jevcrawl.segment.blocks import segment_html
from jevcrawl.segment.links import canonical_url


def convert(folder, site):
    allowed = set(site["hosts"])
    prefixes = {h: [p.lower() for p in v] for h, v in site.get("prefixes", {}).items()}

    def ok(url):
        u = urlsplit(url)
        if not (u.scheme == "https" and u.netloc in allowed and u.username is None):
            return False
        need = prefixes.get(u.netloc)
        path = u.path.lower()
        return need is None or any(path == p or path.startswith(p + "/") for p in need)

    pages = {}
    for record in site["records"]:
        url = canonical_url(record["url"])
        final = canonical_url(record.get("final", url))
        if url in pages or not ok(url) or not ok(final):
            raise ValueError("duplicate or out of scope URL")
        state = record["state"]
        if state not in ("ok", "failed", "partial", "unresolved"):
            raise ValueError(state)
        if state == "failed" and record["targets"]:
            raise ValueError("failed response with targets")
        title, links, digest = "", [], None
        if state != "failed":
            path = (folder / record["file"]).resolve()
            if not path.is_relative_to(folder.resolve()):
                raise ValueError("outside capture")
            data = path.read_bytes()
            digest = hashlib.sha256(data).hexdigest()
            if digest != record["sha256"]:
                raise ValueError("capture digest mismatch")
            page = segment_html(data.decode("utf8"), url, final_url=final)
            if page.needs_js and state == "ok":
                raise ValueError("review possible JS shell")
            title = page.title
            links = [
                dict(url=a.url, anchor=a.text, context=a.context)
                for a in page.links
                if ok(a.url)
            ]
        pages[url] = dict(
            title=title,
            links=links,
            state=state,
            targets=record["targets"],
            sha256=digest,
            requests=record["requests"],
            bytes=record["bytes"],
        )
    root = canonical_url(site["root"])
    if root not in pages:
        raise ValueError("missing root")
    return dict(
        root=root, group=site["group"], known=site.get("known", []), redact=site.get("redact", []), pages=pages
    )


if __name__ == "__main__":
    manifest = Path(sys.argv[1])
    print(
        json.dumps(
            [convert(manifest.parent, s) for s in json.loads(manifest.read_text())]
        )
    )
