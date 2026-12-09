import math
import re
from collections import Counter, defaultdict

STOPWORDS = set("""
a an and are as at be by can do does for from how i if in into is it its me my
of on or so that the this to use using what when which with you your
""".split())


def stem(t: str) -> str:
    if len(t) <= 3 or not t.isalpha():
        return t
    for suf in ("ing", "ed", "es", "s"):
        if t.endswith(suf) and not t.endswith("ss") and len(t) - len(suf) >= 3:
            t = t[:-len(suf)]
            break
    if t.endswith("e") and len(t) > 3:
        t = t[:-1]
    return t


def tokenize(text: str) -> list:
    tokens = []
    for tok in re.findall(r"[a-z0-9_]+(?:\.[a-z0-9_]+)*", text.lower()):
        parts = tok.split(".")
        if len(parts) > 1:
            tokens.append(tok)
        tokens.extend(stem(p) for p in parts if p not in STOPWORDS)
    return [t for t in tokens if t.strip("_")]


class BM25:
    def __init__(self, docs: list, k1: float = 1.2, b: float = 0.75):
        self.k1, self.b = k1, b
        self.n = len(docs)
        self.doc_len = [len(d) for d in docs]
        self.avgdl = sum(self.doc_len) / max(self.n, 1)
        self.postings = defaultdict(list)
        for i, doc in enumerate(docs):
            for term, tf in Counter(doc).items():
                self.postings[term].append((i, tf))
        self.idf = {t: math.log(1 + (self.n - len(p) + 0.5) / (len(p) + 0.5))
                    for t, p in self.postings.items()}

    def scores(self, query_tokens: list) -> dict:
        out = defaultdict(float)
        k1, b, avgdl = self.k1, self.b, self.avgdl
        for term in set(query_tokens):
            idf = self.idf.get(term)
            if idf is None:
                continue
            for i, tf in self.postings[term]:
                norm = k1 * (1 - b + b * self.doc_len[i] / avgdl)
                out[i] += idf * tf * (k1 + 1) / (tf + norm)
        return out
