"""Rule-based reference labels for captured pages. Policy independent and blind to every arm.

A page's targets are verified opportunity keys whose evidence is visible on that page: either the
page is a posting (URL pattern or JSON-LD JobPosting) or it lists posting links with row text.
Positive needs explicit UK location AND early-career wording AND technical family in the evidence.
Missing location is ambiguous, never positive. Output files belong in the private folder.
Override file (private): {"drop": ["key", ...], "add": {"url": ["key"]}} from manual review.
"""

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

from jevcrawl.segment.blocks import segment_html
from jevcrawl.segment.links import canonical_url
from selectolax.lexbor import LexborHTMLParser as HTMLParser

UK = re.compile(
    r"\b(?:uk|u\.k\.|united kingdom|great britain|england|scotland|wales|northern ireland|london|"
    r"manchester|edinburgh|glasgow|cambridge|oxford|bristol|birmingham|leeds|belfast|cardiff|"
    r"newcastle|sheffield|nottingham|reading|southampton|liverpool|leicester|basingstoke|"
    r"milton keynes|warwick|coventry|bath|exeter|guildford|slough|swindon|aberdeen|dundee|"
    r"brighton|york|derby|norwich|hull|stevenage|solihull|gaydon|halewood|whitley|"
    r"castle bromwich|banbury|crewe|warton|barrow|filton|rochester|bracknell|"
    r"wokingham|maidenhead|croydon|canary wharf|london heathrow)\b",
    re.I,
)
NON_UK = re.compile(
    r"\b(?:united states|usa|u\.s\.|new york|boston|san francisco|california|texas|austin|"
    r"singapore|india|hyderabad|bangalore|poland|warsaw|germany|berlin|munich|france|paris|"
    r"ireland|dublin|japan|tokyo|china|shanghai|canada|toronto|vancouver|australia|sydney|"
    r"brazil|sao paulo|mexico|netherlands|amsterdam|spain|madrid|sweden|stockholm|hungary|"
    r"budapest|romania|bucharest|portugal|lisbon|taiwan|korea|seoul|vietnam|israel|tel aviv|"
    r"uae|dubai|south africa)\b",
    re.I,
)
EARLY = re.compile(
    r"\b(?:graduates?|grad|interns?|internships?|placements?|apprentices?|apprenticeships?|"
    r"early[- ]careers?|entry[- ]level|junior|trainees?|new[- ]grad|undergraduates?|"
    r"year in industry|industrial placement|summer research|early talent)\b",
    re.I,
)
TECH = re.compile(
    r"\b(?:software|developer|devops|sre|site reliability|data|machine learning|ml|ai|nlp|natural language|"
    r"artificial intelligence|cyber|security|back-?end|front-?end|full[- ]?stack|cloud|"
    r"quantitative|quant|analytics|digital|it|computing|computer|programm\w*|swe|"
    r"platform engineer\w*|infrastructure engineer\w*|technology|technical|engineering "
    r"(?:graduate|intern)|python|java|research engineer|python)\b",
    re.I,
)
SENIOR = re.compile(r"\b(?:senior|lead|principal|staff|head of|director|manager|vp)\b", re.I)
POSTING = re.compile(
    r"(?:jobs(?:\.eu)?\.lever\.co/[^/]+/[0-9a-f-]{30,}|greenhouse\.io/[^/]+/jobs/\d+|"
    r"jobs\.ashbyhq\.com/[^/]+/[0-9a-f-]{30,}|/JobDetail/|/job/[^/]+|/jobs/[^/?#]*\d[^/?#]*|"
    r"/vacanc(?:y|ies)/[^/?#]+|/job-details?/|/position/|/opportunit(?:y|ies)/[^/?#]+|"
    r"icims\.com/jobs/\d+|apply\.workable\.com/[^/]+/j/\w+|successfactors\.eu/.*[?&]career_job_req_id=|/Job/\w|/job\?|[?&]jid=)",
    re.I,
)
INDEX_ONLY = re.compile(r"/(?:search-jobs|jobs|vacancies|job-search|opportunities)/?(?:[?#].*)?$", re.I)


def key_for(url):
    u = urlsplit(url)
    path = u.path.rstrip("/")
    for pat, fmt in [
        (r"jobs(?:\.eu)?\.lever\.co/([^/]+)/([0-9a-f-]{30,})", "lever:{0}:{1}"),
        (r"greenhouse\.io/([^/]+)/jobs/(\d+)", "gh:{0}:{1}"),
        (r"jobs\.ashbyhq\.com/([^/]+)/([0-9a-f-]{30,})", "ashby:{0}:{1}"),
    ]:
        m = re.search(pat, url)
        if m:
            return fmt.format(*[g.lower() for g in m.groups()])
    m = re.search(r"/JobDetail/[^/]+/(\d+)", path, re.I)
    if m:
        return f"{u.hostname}:jd:{m.group(1)}"
    m = re.search(r"jid[-=](\d+)", url, re.I)
    if m:
        return f"{u.hostname}:jid:{m.group(1)}"
    m = re.search(r"icims\.com/jobs/(\d+)", url)
    if m:
        return f"{u.hostname}:icims:{m.group(1)}"
    return f"{u.hostname}{path}".lower()


def is_posting_url(url):
    return bool(POSTING.search(url)) and not INDEX_ONLY.search(urlsplit(url).path + "/")


def slug_words(url):
    return " ".join(re.split(r"[-_/]+", urlsplit(url).path.lower()))


def judge(title, rest, url="", detail=False):
    """Return ('pos'|'amb'|'neg'). Early-career and technical wording must come from the
    posting's own title or URL slug, because row context overlaps neighbouring rows. On a
    posting page the first 400 characters of its own text may also evidence the technical family."""
    head = f"{title or ''} {slug_words(url)}"
    early = bool(EARLY.search(head))
    tech = bool(TECH.search(head)) or (detail and bool(TECH.search(rest[:400])))
    whole = (f"{title} {rest}" if detail else f"{title} {rest[:200]}") + f" {slug_words(url)}"
    uk = bool(UK.search(whole)) and not (
        NON_UK.search(whole) and not re.search(r"\b(?:uk|united kingdom)\b", whole, re.I)
    )
    senior = bool(SENIOR.search(title or "")) and not EARLY.search(title or "")
    if not (early and tech) or senior:
        return "neg", ""
    return ("pos" if uk else "amb"), f"uk={uk}"


def page_text(html):
    tree = HTMLParser(html)
    for sel in ("script", "style", "nav", "footer", "header", "noscript"):
        for node in tree.css(sel):
            node.decompose()
    h1 = tree.css_first("h1")
    body = " ".join((tree.body.text(separator=" ") if tree.body else "").split())
    return (h1.text(strip=True) if h1 else ""), body[:1500]


def jsonld_postings(html):
    out = []
    for m in re.finditer(r'<script[^>]*application/ld\+json[^>]*>(.*?)</script>', html, re.S | re.I):
        try:
            data = json.loads(m.group(1))
        except ValueError:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        out += [x for x in items if isinstance(x, dict) and x.get("@type") == "JobPosting"]
    return out


def annotate_page(folder, rec):
    """Return (targets, ambiguous) key lists for one captured record."""
    if rec["state"] == "failed" or "file" not in rec:
        return [], []
    html = (folder / rec["file"]).read_bytes().decode("utf8", "replace")
    url = canonical_url(rec["url"])
    final = rec["final"]
    targets, amb = [], []
    posts = jsonld_postings(html)
    if posts or is_posting_url(final):
        h1, body = page_text(html)
        title = h1 or rec.get("title", "")
        extra = ""
        for p in posts:
            title = title or str(p.get("title", ""))
            loc = json.dumps(p.get("jobLocation", ""))[:300]
            extra += f" {loc} {p.get('employmentType', '')}"
        verdict, _ = judge(title, f"{extra} {body}", final, detail=True)
        (targets if verdict == "pos" else amb if verdict == "amb" else []).append(key_for(final))
    elif rec["state"] in ("ok", "partial"):
        page = segment_html(html, url, final_url=final)
        for a in page.links:
            if not is_posting_url(a.url):
                continue
            verdict, _ = judge(a.text, a.context, a.url)
            if verdict == "pos":
                targets.append(key_for(a.url))
            elif verdict == "amb":
                amb.append(key_for(a.url))
    return sorted(set(targets)), sorted(set(amb))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--captures", type=Path, required=True, help="private dir containing captures/")
    p.add_argument("--overrides", type=Path)
    a = p.parse_args()
    over = json.loads(a.overrides.read_text()) if a.overrides and a.overrides.exists() else {}
    drop, add = set(over.get("drop", [])), over.get("add", {})
    sheet = []
    for site_file in sorted(a.captures.glob("captures/*/site.json")):
        site = json.loads(site_file.read_text())
        n_t = n_a = 0
        for rec in site["records"]:
            t, am = annotate_page(a.captures, rec)
            t = [k for k in t if k not in drop] + add.get(rec["url"], [])
            rec["targets"], rec["ambiguous"] = sorted(set(t)), am
            n_t += len(rec["targets"]); n_a += len(am)
            for k in rec["targets"]:
                sheet.append((site["group"], k, rec["final"], rec.get("title", "")[:90]))
        site_file.with_name("annotated.json").write_text(json.dumps(site, indent=1))
        keys = {k for r in site["records"] for k in r["targets"]}
        print(f"{site['group']:22} pages_with_targets={sum(bool(r['targets']) for r in site['records']):3} unique_keys={len(keys):3} ambiguous_refs={n_a}")
    (a.captures / "review_sheet.tsv").write_text("\n".join("\t".join(x) for x in sheet) + "\n")


if __name__ == "__main__":
    main()
