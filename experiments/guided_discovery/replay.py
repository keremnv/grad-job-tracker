"""Frozen-graph pilot. The policy sees only revealed links. No web fetches."""

import argparse
import hashlib
import json
import random
import re
import shutil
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


def balance(rows):
    """Training-row class balance: positive, negative and unknown counts for both labels."""
    out = {}
    for name, col in (("direct", 1), ("hub", 2)):
        ys = [r[col] for r in rows]
        out.update({f"{name}_pos": ys.count(1), f"{name}_neg": ys.count(0), f"{name}_unknown": ys.count(None)})
    return out


def crawl(site, arm, seed, budget, cap, scorer=None, trained=None, missing="stop"):
    """missing="stop" ends the run at an uncaptured page (pilot A protocol). missing="skip"
    charges one request, reveals nothing, labels the row unknown and continues (sensitivity)."""
    if missing not in ("stop", "skip"):
        raise ValueError(missing)
    rng = random.Random(f"{site['group']}/{seed}")
    mode = arm
    if arm == "J-run":
        mode = "R" if rng.random() < 0.2 else "J"
    eps = 1 if mode == "R" else 0.2 if mode.endswith("+R") else 0
    queue = {site["root"]: (0, None, 0)}
    seen, examples, trace = {}, [], []
    known = set(site.get("known", []))
    found, misses = set(), []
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
            misses.append(url)
            if missing == "stop":
                stop = "uncaptured"
                trace.append(dict(event, state=stop))
                break
            used += 1
            trace.append(dict(event, reward=0, state="uncaptured", used=used, size=size))
            if feat is not None:
                examples.append((feat, url))
            if used >= budget or size >= cap:
                stop = "budget"
                break
            continue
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
    rows = [(t, direct(seen[u]) if u in seen else None, hub(u, seen)) for t, u in examples]
    return dict(
        group=site["group"],
        arm=arm,
        mode=mode,
        seed=seed,
        budget=budget,
        requests=used,
        size=size,
        stop=stop,
        missing=missing,
        misses=len(misses),
        yield_count=len(found),
        trace=trace,
    ), rows


_RANK = {}


def ranking_set(site):
    """Policy-independent link set of one employer for the successor ranking check.

    Breadth-first from the root over the captured graph. Each link target appears once, with the
    learner features of its first occurrence. direct: the captured target lists a verified
    opportunity (1), is an ok page without one (0), else unknown. useful: direct, or a target
    page within two further hops of the captured graph (1); 0 when direct is 0 and no such page
    is captured. Uncaptured links stay unknown, so this measures ranking over what the graph labels.
    """
    key = id(site)
    if key not in _RANK:
        pages = site["pages"]
        depth, order, texts, targets = {site["root"]: 0}, [site["root"]], [], []
        for u in order:
            for pos, x in enumerate(pages.get(u, {}).get("links", [])):
                v = x["url"]
                if v not in depth:
                    depth[v] = depth[u] + 1
                    order.append(v)
                    texts.append(redact(features(x, depth[v], pos), site))
                    targets.append(v)
        d = [direct(pages[v]) if v in pages else None for v in targets]
        useful = [1 if y == 1 or hub(v, pages) == 1 else (0 if y == 0 else None) for v, y in zip(targets, d)]
        _RANK[key] = (texts, d, useful)
    return _RANK[key]


def ranking_ap(scorer, site, column):
    from sklearn.metrics import average_precision_score

    texts, *labels = ranking_set(site)
    ys = labels[column - 1]
    keep = [i for i, y in enumerate(ys) if y is not None]
    if not any(ys[i] == 1 for i in keep) or all(ys[i] == 1 for i in keep):
        return None
    scores = list(scorer([texts[i] for i in keep]))
    return float(average_precision_score([ys[i] for i in keep], scores))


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


def evaluate(sites, arm, scorer, seed, budget, cap, missing="stop"):
    runs = [crawl(s, arm, seed, budget, cap, scorer, missing=missing) for s in sites]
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
                    missing=missing,
                )
                log[tag] = result
            fallback = lambda texts: [heuristic(t) for t in texts]  # noqa: E731
            log.update(
                rank_ap_direct=ranking_ap(direct_model or fallback, site, 1),
                rank_ap_useful=ranking_ap(combined, site, 2),
                direct_fallback=direct_model is None,
                hub_missing=hub_model is None,
                observed=len(items),
                unknown_hub=sum(r[2] is None for r in items),
                **balance(items),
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
    p.add_argument("--arms", help="comma list (default: every configured arm); E needs --mini, J needs --jev-usd")
    p.add_argument("--budgets", default="5,10,20")
    p.add_argument("--seeds", default="41,42,43", help="stochastic arms use all; deterministic arms the first")
    p.add_argument("--missing", choices=("stop", "skip"), default="stop")
    p.add_argument("--jev-cache", type=Path, help="existing decisions.sqlite to copy in (the source is not modified)")
    args = p.parse_args()
    budgets = [int(x) for x in args.budgets.split(",")]
    seeds = [int(x) for x in args.seeds.split(",")]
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
        if args.jev_cache:
            shutil.copyfile(args.jev_cache, args.out / "decisions.sqlite")
        jev = JevScorer(args.out, args.jev_usd, args.model, args.price, calls_log=args.out / "jev_calls.jsonl")
        arms["J"] = arms["J+R"] = arms["J-run"] = jev
    if args.arms:
        wanted = args.arms.split(",")
        if set(wanted) - set(arms):
            p.error(f"arm not configured: {sorted(set(wanted) - set(arms))}")
        arms = {a: arms[a] for a in wanted}
    summary = dict(
        kind="external" if args.graph else "synthetic",
        cap=args.cap,
        missing=args.missing,
        budgets=budgets,
        seeds=seeds,
        digest=hashlib.sha256(json.dumps(sites, sort_keys=True).encode()).hexdigest(),
        results=[],
    )
    try:
        with (args.out / "private.jsonl").open("w") as out:
            for arm, scorer in arms.items():
                for b in budgets:
                    logs = []
                    for seed in seeds if arm in ("R", "E+R", "J+R", "J-run") else seeds[:1]:
                        for log in evaluate(sites, arm, scorer, seed, b, args.cap, args.missing):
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
                        misses=sum(x["misses"] for x in logs),
                        uncaptured_stops=sum(x["stop"] == "uncaptured" for x in logs),
                        **{k: sum(x[k] for x in logs) for k in balance([])},
                    )
                    summary["results"].append(row)
                    print(row, flush=True)
    finally:
        if jev:
            summary.update(
                jev_model=args.model,
                estimated_usd=jev.engine.cost.spent_usd,
                jev_calls=jev.engine.cost.calls,
                jev_input_tokens=jev.engine.cost.input_tokens,
                jev_cache_hits=jev.engine.cost.cache_hits,
                jev_models_answered=dict(jev.models),
                jev_reported_cost_usd=jev.reported_cost,
            )
            jev.close()
    (args.out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")


if __name__ == "__main__":
    main()
