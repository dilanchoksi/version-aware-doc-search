import argparse
import csv
import math
import sys
import textwrap
from pathlib import Path

from vads.config import ROOT
from vads.search import MODES, load, search
from vads.versioning import is_compatible

EVAL = ROOT / "eval"
QUESTIONS = EVAL / "questions.csv"
JUDGMENTS = EVAL / "judgments.csv"
RESULTS = EVAL / "results.csv"
K = 5
FIELDS = ["qid", "version", "question", "passage_id", "title", "url",
          "relevance", "compatible", "text"]


def read_csv(path: Path) -> list:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def write_csv(path: Path, rows: list, fields: list) -> None:
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def run_all(questions, passages, bm25) -> dict:
    runs = {}
    for q in questions:
        for mode in MODES:
            res = search(q["question"], passages, bm25, K, q["version"], mode)
            runs[(mode, q["qid"])] = [r["id"] for r in res]
    return runs


def cmd_pool(args):
    questions = read_csv(QUESTIONS)
    passages, bm25 = load()
    by_id = {p["id"]: p for p in passages}
    existing = read_csv(args.judgments) if args.judgments.exists() else []
    have = {(r["qid"], r["passage_id"]) for r in existing}
    rows, added = list(existing), 0
    for (mode, qid), ids in run_all(questions, passages, bm25).items():
        q = next(q for q in questions if q["qid"] == qid)
        for pid in ids:
            if (qid, pid) in have:
                continue
            have.add((qid, pid))
            p = by_id[pid]
            rows.append({"qid": qid, "version": q["version"], "question": q["question"],
                         "passage_id": pid, "title": p["title"], "url": p["url"],
                         "relevance": "", "compatible": "", "text": p["text"][:1500]})
            added += 1
    rows.sort(key=lambda r: (r["qid"], r["passage_id"]))
    write_csv(args.judgments, rows, FIELDS)
    todo = sum(1 for r in rows if r["relevance"] == "" or r["compatible"] == "")
    print(f"added {added} passages; {len(rows)} in pool, {todo} still to judge "
          f"-> {args.judgments}")


def ask(prompt, valid):
    while True:
        ans = input(prompt).strip().lower()
        if ans in valid:
            return ans


def cmd_judge(args):
    rows = read_csv(args.judgments)
    todo = [r for r in rows if r["relevance"] == "" or r["compatible"] == ""]
    print(f"{len(todo)} passages to judge. Answer q at any prompt to save and stop.\n"
          "Which system returned a passage is hidden on purpose.")
    for n, r in enumerate(todo, 1):
        print("\n" + "=" * 78)
        print(f"[{n}/{len(todo)}]  {r['qid']}  Python {r['version']}:  {r['question']}")
        print("-" * 78)
        print(f"{r['title']}\n{r['url']}\n")
        print(textwrap.fill(r["text"][:1200], 78))
        rel = ask("\nrelevance 0/1/2 (q=quit): ", {"0", "1", "2", "q"})
        if rel == "q":
            break
        comp = ask(f"works in Python {r['version']}? y/n (q=quit): ", {"y", "n", "q"})
        if comp == "q":
            break
        r["relevance"], r["compatible"] = rel, comp
        write_csv(args.judgments, rows, FIELDS)
    left = sum(1 for r in rows if r["relevance"] == "" or r["compatible"] == "")
    print(f"\nsaved; {left} left to judge")


def dcg(gains):
    return sum(g / math.log2(i + 2) for i, g in enumerate(gains))


def ndcg(ranked_gains, all_gains, k=K):
    ideal = dcg(sorted(all_gains, reverse=True)[:k])
    return dcg(ranked_gains[:k]) / ideal if ideal > 0 else 0.0


def evaluate(questions, runs, judgments) -> list:
    labels = {}
    for r in judgments:
        if r["relevance"] != "" and r["compatible"] != "":
            labels[(r["qid"], r["passage_id"])] = (int(r["relevance"]), r["compatible"] == "y")
    rows = []
    for q in questions:
        qid = q["qid"]
        judged = [v for (j, _), v in labels.items() if j == qid]
        gain = lambda rel: 2 ** rel - 1
        all_rel = [gain(rel) for rel, _ in judged]
        all_rel_compat = [gain(rel) if ok else 0 for rel, ok in judged]
        for mode in MODES:
            ids = runs[(mode, qid)]
            got = [labels.get((qid, pid)) for pid in ids]
            unjudged = sum(1 for g in got if g is None)
            got = [g or (0, True) for g in got]
            rows.append({
                "qid": qid, "version": q["version"], "mode": mode,
                "ndcg@5": ndcg([gain(rel) for rel, _ in got], all_rel),
                "ndcg@5_compat": ndcg([gain(rel) if ok else 0 for rel, ok in got],
                                      all_rel_compat),
                "incompat@5": (sum(1 for _, ok in got if not ok) / len(got)) if got else 0.0,
                "unjudged": unjudged,
            })
    return rows


def cmd_report(args):
    questions = read_csv(QUESTIONS)
    passages, bm25 = load()
    runs = run_all(questions, passages, bm25)
    judgments = read_csv(args.judgments)
    missing = sum(1 for r in judgments if r["relevance"] == "" or r["compatible"] == "")
    if missing:
        print(f"warning: {missing} pooled passages are not judged yet "
              "(counted as not relevant and compatible)\n", file=sys.stderr)
    rows = evaluate(questions, runs, judgments)
    metrics = ["ndcg@5", "ndcg@5_compat", "incompat@5"]
    results_path = args.judgments.with_name(RESULTS.name)
    write_csv(results_path, [{**r, **{m: f"{r[m]:.4f}" for m in metrics}} for r in rows],
              ["qid", "version", "mode", *metrics, "unjudged"])

    def table(subset, title):
        print(f"{title} ({len({r['qid'] for r in subset})} questions)")
        print(f"| system   | nDCG@5 | nDCG@5 (compatible only) | Incompatible@5 |")
        print(f"|----------|--------|--------------------------|----------------|")
        for mode in MODES:
            rs = [r for r in subset if r["mode"] == mode]
            avg = {m: sum(r[m] for r in rs) / len(rs) for m in metrics}
            print(f"| {mode:<8} | {avg['ndcg@5']:.3f}  | {avg['ndcg@5_compat']:.3f}"
                  f"                    | {avg['incompat@5']:.3f}          |")
        print()

    controls = {q["qid"] for q in questions if q["why_version_matters"].startswith("control")}
    table(rows, "All questions")
    table([r for r in rows if r["qid"] not in controls], "Version-sensitive questions")
    by_id = {p["id"]: p for p in passages}
    pairs = [(is_compatible(by_id[r["passage_id"]], r["version"]), r["compatible"] == "y")
             for r in judgments if r["compatible"] in ("y", "n") and r["passage_id"] in by_id]
    if pairs:
        agree = sum(a == h for a, h in pairs) / len(pairs)
        missed = sum(a and not h for a, h in pairs)
        false_alarm = sum(h and not a for a, h in pairs)
        print(f"Metadata agreement with human compatibility labels: {agree:.1%} of "
              f"{len(pairs)} passages ({missed} incompatible passages labelled OK, "
              f"{false_alarm} compatible passages flagged)\n")
    unj = sum(r["unjudged"] for r in rows)
    if unj:
        print(f"note: {unj} retrieved passages had no judgment; run `pool` then `judge`.")
    print(f"per-question results -> {results_path}")


def main():
    ap = argparse.ArgumentParser(description='Step 4: evaluation of baseline vs. version-aware search.')
    ap.add_argument("command", choices=["pool", "judge", "report"])
    ap.add_argument("--judgments", type=Path, default=JUDGMENTS,
                    help="judgments CSV (default eval/judgments.csv)")
    args = ap.parse_args()
    {"pool": cmd_pool, "judge": cmd_judge, "report": cmd_report}[args.command](args)


if __name__ == "__main__":
    main()
