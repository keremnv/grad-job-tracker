"""Optional, snapshot-local candidate ranking. No model or identity decisions."""
from collections import defaultdict

from .matching import norm


def text(row):
    return " | ".join(norm(row[key] or "") for key in ("company", "title", "location"))


class WordIndex:
    def __init__(self, population):
        import numpy as np
        from sklearn.feature_extraction.text import TfidfVectorizer

        self.versions = [row["version"] for row in population]
        self.exact = defaultdict(list)
        for i, row in enumerate(population):
            for field in ("key", "cross_site_key", "url", "route", "fingerprint"):
                if row.get(field):
                    self.exact[field, row[field]].append(i)
        self.vectorizer = TfidfVectorizer(token_pattern=r"[^\s|]+", sublinear_tf=True,
                                          max_df=.25 if len(population) >= 4 else 1.0, dtype=np.float32)
        try:
            self.matrix = self.vectorizer.fit_transform(text(row) for row in population).T.tocsr()
        except ValueError as exc:
            if not str(exc).startswith(("empty vocabulary", "After pruning")):
                raise
            self.matrix = None

    def search(self, queries, *, depth=0):
        import numpy as np
        if self.matrix is None:
            yield from ({} for _ in queries)
            return
        for start in range(0, len(queries), 256):
            batch = self.vectorizer.transform(text(q) for q in queries[start:start + 256])
            scores = (batch @ self.matrix).tocsr()
            for a, b in zip(scores.indptr, scores.indptr[1:]):
                ids, values = scores.indices[a:b], scores.data[a:b]
                if depth and len(values) > depth:
                    keep = values >= np.partition(values, -depth)[-depth]
                    ids, values = ids[keep], values[keep]
                yield {self.versions[i]: float(v) for i, v in zip(ids, values)}

    def rank(self, query, k):
        scores = next(self.search([query], depth=k))
        reasons = defaultdict(list)
        for field, label in (("key", "scoped_key"), ("cross_site_key", "workday_cross_site_key"),
                             ("url", "exact_advert_url"), ("route", "specific_route"),
                             ("fingerprint", "description_fingerprint")):
            for i in self.exact.get((field, query.get(field)), ()):
                reasons[self.versions[i]].append(label)
        ordered = sorted(scores, key=lambda v: (-scores[v], v))
        if ordered:
            cutoff = scores[ordered[min(k, len(ordered)) - 1]]
            for v in ordered:
                if scores[v] < cutoff:
                    break
                reasons[v].append("record_words")
        ranked = sorted(reasons, key=lambda v: (-len(reasons[v]), -scores.get(v, 0), v))
        return [{"version": v, "reasons": sorted(reasons[v]), "scores": {"record_words": scores.get(v, 0)}}
                for v in ranked]
