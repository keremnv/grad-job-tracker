"""Optional scoring components. Only JevScorer with explicit configuration uses network."""

import asyncio
import math
import os
from pathlib import Path

GOAL = "Find UK graduate software engineering, data and AI job listings and early careers application portals."


class MiniLM:
    def __init__(self, path):
        import torch
        from transformers import AutoModel, AutoTokenizer

        self.torch = torch
        self.model = AutoModel.from_pretrained(path, local_files_only=True).eval()
        self.tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
        self.cache = {}
        self.goal = self.encode([GOAL])[0]

    def encode(self, texts):
        with self.torch.inference_mode():
            inputs = self.tok(
                texts,
                padding=True,
                truncation=True,
                max_length=256,
                return_tensors="pt",
            )
            states = self.model(**inputs).last_hidden_state
            mask = inputs.attention_mask.unsqueeze(-1)
            return self.torch.nn.functional.normalize((states * mask).sum(1), dim=1)

    def score(self, url, title, items, depth):
        texts = [x["anchor"] + " " + x["context"] for x in items]
        missing = list(dict.fromkeys(x for x in texts if x not in self.cache))
        for i in range(0, len(missing), 32):
            batch = missing[i : i + 32]
            self.cache.update(zip(batch, (self.encode(batch) @ self.goal).tolist()))
        return [self.cache[x] for x in texts]


class JevScorer:
    def __init__(self, cache_dir, usd, model, price, client=None):
        from jevcrawl.config import Config
        from jevcrawl.decide.cache import DecisionCache
        from jevcrawl.decide.client import DecisionClient
        from jevcrawl.decide.decider import Decider
        from jevcrawl.models import Stats

        if not all(math.isfinite(x) and x > 0 for x in (usd, price)):
            raise ValueError("Require positive estimate limit and token price")
        self.loop = asyncio.Runner()
        self.cfg = Config(
            api_key=os.environ["TYPESAFE_API_KEY"] if client is None else None,
            base_url=os.environ.get("JEVCRAWL_BASE_URL", "https://api.typesafe.ai").rstrip("/"),
            model=model,
            price_per_mtok=price,
        )
        self.client = client if client is not None else DecisionClient(self.cfg)
        self.cache = DecisionCache(Path(cache_dir) / "decisions.sqlite")
        self.stats = Stats()
        self.engine = Decider(
            self.cfg, self.client, self.cache, self.stats, max_decision_usd=usd
        )

    def score(self, url, title, items, depth):
        from jevcrawl.crawl.frontier import link_priority
        from jevcrawl.models import Link, Page

        links = [
            Link(str(i), x["url"], x["anchor"], x["context"], i)
            for i, x in enumerate(items)
        ]
        page = Page(url, url, 200, title, "en", "", "")
        out = self.loop.run(self.engine.page(GOAL, page, [], links, ask_blocks=False))
        if out.failed or self.engine.degraded or self.stats.model != self.cfg.model:
            raise RuntimeError("Unusable Jev decisions or model mismatch")
        # Link-only comparison. Constant parent relevance prevents passage-score leakage.
        return [
            link_priority(a, b, 0.5, depth, self.cfg.thresholds)
            for a, b in zip(out.targets, out.hubs, strict=True)
        ]

    def close(self):
        self.loop.run(self.client.aclose())
        self.cache.close()
        self.loop.close()
