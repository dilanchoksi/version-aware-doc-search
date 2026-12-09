import argparse
import json
import pickle
from pathlib import Path

import vads.bm25 as bm25_module
import vads.versioning as versioning_module
from vads.bm25 import BM25, tokenize
from vads.config import DATA, PASSAGES, vtuple
from vads.versioning import compatibility, doc_preference, merge_metadata

INDEX = DATA / "index" / "bm25.pkl"
MODES = ("baseline", "filter", "rerank")

RERANK_WEIGHTS = {"ok": 1.0, "deprecated": 0.8, "too_new": 0.3, "removed": 0.3}


def passage_tokens(p: dict) -> list:
    return tokenize(" ".join(filter(None, [p["title"], p["name"], p["section"], p["text"]])))


def load():
    inputs = [PASSAGES, Path(__file__), Path(bm25_module.__file__),
              Path(versioning_module.__file__)]
    if INDEX.exists() and INDEX.stat().st_mtime > max(p.stat().st_mtime for p in inputs):
        with INDEX.open("rb") as f:
            return pickle.load(f)
    passages = [json.loads(line) for line in PASSAGES.open(encoding="utf-8")]
    merge_metadata(passages)
    bm25 = BM25([passage_tokens(p) for p in passages])
    INDEX.parent.mkdir(parents=True, exist_ok=True)
    with INDEX.open("wb") as f:
        pickle.dump((passages, bm25), f, protocol=pickle.HIGHEST_PROTOCOL)
    return passages, bm25


def dedup_key(p: dict) -> tuple:
    page = p["page"].replace("builtins/", "library/")
    return (page, (p["name"] or p["title"]).lower(), (p["section"] or "").lower(),
            p["id"].rsplit(".", 1)[-1])


def _one_copy_each(scores: dict, passages, prefer) -> list:
    best = {}
    for i, s in scores.items():
        key = dedup_key(passages[i])
        if key not in best or prefer(i, s) < prefer(*best[key][::-1]):
            best[key] = (s, i)
    return list(best.values())


def search(query: str, passages, bm25, k: int = 5, version: str = None,
           mode: str = "rerank") -> list:
    if mode not in MODES:
        raise ValueError(f"mode must be one of {MODES}")
    if mode != "baseline" and version is None:
        raise ValueError("version-aware modes need a version")
    scores = bm25.scores(tokenize(query))

    if mode == "baseline":
        newest = lambda i, s: (-s, [-x for x in vtuple(passages[i]["doc_version"])])
        ranked = [(s, i) for s, i in _one_copy_each(scores, passages, newest)]
    else:
        closest = lambda i, s: (doc_preference(passages[i]["doc_version"], version), -s)
        ranked = []
        for s, i in _one_copy_each(scores, passages, closest):
            status = compatibility(passages[i], version)[0]
            if mode == "filter" and status in ("too_new", "removed"):
                continue
            if mode == "rerank":
                s *= RERANK_WEIGHTS[status]
            ranked.append((s, i))

    ranked.sort(key=lambda x: (-x[0], [-v for v in vtuple(passages[x[1]]["doc_version"])]))
    results = []
    for s, i in ranked[:k]:
        r = {**passages[i], "score": round(s, 3)}
        if version:
            r["status"], r["message"] = compatibility(passages[i], version)
        results.append(r)
    return results


ICONS = {"ok": "OK  ", "deprecated": "WARN", "too_new": "NO  ", "removed": "NO  "}


def show(results):
    for r, p in enumerate(results, 1):
        where = (f"What's New in {p['doc_version']}" if p["source"] == "whatsnew"
                 else f"{p['doc_version']} docs")
        print(f"{r}. [{where}] {p['title'][:70]}  (score {p['score']})")
        print(f"   {p['url']}")
        if "status" in p:
            print(f"   {ICONS[p['status']]} {p['message']}")
        print(f"   {p['text'][:150]}...")


def main():
    ap = argparse.ArgumentParser(description="Search the Python docs, optionally taking the user's Python version into account.")
    ap.add_argument("query")
    ap.add_argument("-k", type=int, default=5)
    ap.add_argument("--version", "-v", help="your Python version, e.g. 3.10")
    ap.add_argument("--mode", "-m", choices=MODES,
                    help="default: rerank if --version is given, else baseline")
    args = ap.parse_args()
    mode = args.mode or ("rerank" if args.version else "baseline")
    passages, bm25 = load()
    show(search(args.query, passages, bm25, args.k, args.version, mode))


if __name__ == "__main__":
    main()
