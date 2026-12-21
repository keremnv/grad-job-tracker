"""Frozen-graph pilot. The policy sees only revealed links. No web fetches."""

import argparse
import hashlib
import json
import random
import re
from pathlib import Path
from statistics import mean

from controls import fixtures
from signals import JevScorer, MiniLM


def direct(page):
    if page.get("targets"):
        return 1
    return 0 if page["state"] == "ok" else None


def hub(url, seen, hops=2):
    page = seen.get(url)
    if page is None:
        return None
    answers = [None] if page["state"] != "ok" else []
    for x in page["links"]:
        u = x["url"]
        answers.append(direct(seen[u]) if u in seen else None)
        if hops > 1:
            answers.append(hub(u, seen, hops - 1))
    return 1 if 1 in answers else None if None in answers else 0


def features(link, depth, pos):
    # Explicit allow-list. Inputs must be stripped of employer names and identifiers.
    return f"{link['anchor']} {link['context']} depth{min(depth, 6)} position{pos // 5}"


def redact(text, site):
    """Replace employer identifiers (names, hosts, listing ids) in learner text."""
    terms = site.get("redact") or []
    if not terms:
        return text
    pattern = "|".join(re.escape(t) for t in sorted(terms, key=len, reverse=True))
    return re.sub(pattern, "EMPLOYER", text, flags=re.I)


def heuristic(text):
    return len(
        re.findall(
            r"\b(?:graduate|careers|students|vacancies|jobs|internship|early|engineer)\b",
            text.lower(),
        )
    )


def crawl(site, arm, seed, budget, cap, scorer=None, trained=None):
    rng = random.Random(f"{site['group']}/{seed}")
    mode = arm
    if arm == "J-run":
        mode = "R" if rng.random() < 0.2 else "J"
    eps = 1 if mode == "R" else 0.2 if mode.endswith("+R") else 0
    queue = {site["root"]: (0, None, 0)}
    seen, examples, trace = {}, [], []
    known = set(site.get("known", []))
    found = set()
    used = size = 0
    stop = "empty"
    while queue:
        if used >= budget or size >= cap:
            stop = "budget"
            break
        best = max(queue, key=lambda k: queue[k][0])
        url = rng.choice(list(queue)) if rng.random() < eps else best
        p = eps / len(queue) + (1 - eps if url == best else 0)
        event = dict(
            frontier=list(queue),
            selected=url,
            probability=p,
            remaining=[budget - used, cap - size],
        )
        _, feat, depth = queue.pop(url)
        page = site["pages"].get(url)
        if page is None:
            stop = "uncaptured"
            trace.append(dict(event, state=stop))
            break
        if page["requests"] < 1 or page["bytes"] < 0:
            raise ValueError("bad ledger")
        if used + page["requests"] > budget or size + page["bytes"] > cap:
            stop = "bundle_over_budget"
            trace.append(dict(event, state=stop))
            break
        used += page["requests"]
        size += page["bytes"]
        seen[url] = page
        new = set(page["targets"]) - known - found
        found.update(new)
        trace.append(
            dict(event, reward=len(new), state=page["state"], used=used, size=size)
        )
        if feat is not None:
            examples.append((feat, url))
        if used >= budget or size >= cap:
            stop = "budget"
            break
        fresh = {}
        for i, x in enumerate(page["links"]):
            u = x["url"]
            if u not in seen and u not in queue:
                fresh.setdefault(u, (i, x))
        if not fresh:
            continue
        texts = [redact(features(x, depth + 1, i), site) for i, x in fresh.values()]
        if trained is not None:
            scores = trained(texts)
        elif mode.startswith(("E", "J")):
            scores = scorer.score(
                url, page["title"], [x for i, x in fresh.values()], depth
            )
        else:
            scores = [heuristic(t) if mode == "H" else 0 for t in texts]
        for u, t, s in zip(fresh, texts, scores, strict=True):
            queue[u] = (float(s), t, depth + 1)
    rows = [(t, direct(seen[u]), hub(u, seen)) for t, u in examples]
    return dict(
        group=site["group"],
        arm=arm,
        mode=mode,
        seed=seed,
        budget=budget,
        requests=used,
        size=size,
        stop=stop,
        yield_count=len(found),
        trace=trace,
    ), rows


def train(rows, column=1):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import FeatureUnion, make_pipeline

    data = [(r[0], r[column]) for r in rows if r[column] is not None]
    if len({y for x, y in data}) < 2:
        return None
    model = make_pipeline(
        FeatureUnion(
            [
                ("words", TfidfVectorizer(ngram_range=(1, 2))),
                ("chars", TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5))),
            ]
        ),
        LogisticRegression(max_iter=500),
    )
    model.fit([x for x, y in data], [y for x, y in data])
    return lambda texts: model.predict_proba(texts)[:, 1]


def evaluate(sites, arm, scorer, seed, budget, cap):
    runs = [crawl(s, arm, seed, budget, cap, scorer) for s in sites]
    for group in sorted({s["group"] for s in sites}):
        rows = [row for log, items in runs if log["group"] != group for row in items]
        direct_model = train(rows)
        hub_model = train(rows, 2)

        def combined(texts):
            if direct_model is None:
                return [heuristic(t) for t in texts]
            if hub_model is None:
                return direct_model(texts)
            return list(map(max, direct_model(texts), hub_model(texts)))

        for site, (log, items) in zip(sites, runs):
            if site["group"] != group:
                continue
            for tag, model in [("direct", direct_model), ("combined", combined)]:
                result, _ = crawl(
                    site,
                    "H" if model is None else "learned",
                    seed,
                    budget,
                    cap,
                    trained=model,
                )
                log[tag] = result
            log.update(
                direct_fallback=direct_model is None,
                hub_missing=hub_model is None,
                observed=len(items),
                unknown_hub=sum(r[2] is None for r in items),
            )
            yield log


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--graph", type=Path)
    p.add_argument("--mini", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--cap", type=int, default=32000000)
    p.add_argument("--jev-usd", type=float)
    p.add_argument("--price", type=float)
    p.add_argument("--model")
    args = p.parse_args()
    sites = json.loads(args.graph.read_text()) if args.graph else fixtures()
    if len({s["group"] for s in sites}) < 2:
        raise ValueError("need distinct groups")
    args.out.mkdir(parents=True, exist_ok=False)
    arms = {"R": None, "H": None}
    if args.mini:
        arms["E"] = arms["E+R"] = MiniLM(args.mini)
    jev = None
    if args.jev_usd is not None:
        if not (args.graph and args.model and args.price and args.mini):
            p.error("J requires graph, model, price and MiniLM")
        jev = JevScorer(args.out, args.jev_usd, args.model, args.price)
        arms["J"] = arms["J+R"] = arms["J-run"] = jev
    summary = dict(
        kind="external" if args.graph else "synthetic",
        cap=args.cap,
        digest=hashlib.sha256(json.dumps(sites, sort_keys=True).encode()).hexdigest(),
        results=[],
    )
    try:
        with (args.out / "private.jsonl").open("w") as out:
            for arm, scorer in arms.items():
                for b in (5, 10, 20):
                    logs = []
                    for seed in (
                        [41, 42, 43] if arm in ("R", "E+R", "J+R", "J-run") else [41]
                    ):
                        for log in evaluate(sites, arm, scorer, seed, b, args.cap):
                            print(json.dumps(log), file=out)
                            logs.append(log)
                    row = dict(
                        arm=arm,
                        budget=b,
                        n=len(logs),
                        collected=mean(x["yield_count"] for x in logs),
                        successor=mean(x["direct"]["yield_count"] for x in logs),
                        combined=mean(x["combined"]["yield_count"] for x in logs),
                        fallbacks=sum(x["direct_fallback"] for x in logs),
                        unknown_hub=sum(x["unknown_hub"] for x in logs),
                        rows=sum(x["observed"] for x in logs),
                    )
                    summary["results"].append(row)
                    print(row, flush=True)
    finally:
        if jev:
            summary.update(
                jev_model=args.model, estimated_usd=jev.engine.cost.spent_usd
            )
            jev.close()
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
