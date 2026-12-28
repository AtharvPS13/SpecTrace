"""Deterministic lexical retrieval with an inverted BM25 index."""

import math
import re
from collections import Counter, defaultdict


def terms(s):
    return re.findall(r"[\w.-]+", s.casefold()) + re.findall(r"[a-z0-9]+", s.casefold())


class BM25:
    def __init__(self):
        self.post = defaultdict(dict)
        self.length = {}
        self.total = 0

    def add(self, key, s):
        tokens = terms(s)
        self.length[key] = len(tokens)
        self.total += len(tokens)
        for t, n in Counter(tokens).items():
            self.post[t][key] = n

    def rank(self, query):
        scores = defaultdict(float)
        count = len(self.length)
        mean = self.total / max(1, count)
        for t in sorted(set(terms(query))):
            hits = self.post.get(t, {})
            idf = math.log1p((count - len(hits) + 0.5) / (len(hits) + 0.5))
            for key, f in hits.items():
                scores[key] += (
                    idf
                    * f
                    * 2.2
                    / (f + 1.2 * (0.25 + 0.75 * self.length[key] / max(mean, 1)))
                )
        return sorted(scores, key=lambda k: (-scores[k], k))
