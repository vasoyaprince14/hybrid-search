#!/usr/bin/env python3
"""Cross-checks every quantitative claim in BLOG.md against the raw artifacts.

This exists because an article full of measurements is only worth anything if
the measurements are the ones the code actually produced. It recomputes the
metrics from results/evaluation.json rather than trusting the summary tables,
and fails loudly on any mismatch.

    python3 tools/verify-claims.py
"""
import json
import os
import re
import sys
from decimal import Decimal, ROUND_HALF_UP


# A value displayed to 3 dp is correct iff it is within half a unit in the last
# place of the raw value. Comparing rounded-to-rounded instead would flag exact
# boundaries like 0.8125 depending on which rounding mode each side happened to
# use, which says nothing about whether the article is accurate.
DP3_TOL = 0.00051

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BLOG = os.path.join(ROOT, "BLOG.md")
EVAL = os.path.join(ROOT, "results", "evaluation.json")
SWEEP = os.path.join(ROOT, "results", "sweep.json")
SIG = os.path.join(ROOT, "results", "significance.json")

RELEVANCE_THRESHOLD = 2
ok, bad = [], []


def check(label, claimed, actual, tol=DP3_TOL):
    """Compare a claim to a recomputed value."""
    if isinstance(claimed, (int, float)) and isinstance(actual, (int, float)):
        good = abs(claimed - actual) <= tol
    else:
        good = claimed == actual
    (ok if good else bad).append((label, claimed, actual))
    return good


# ---------------------------------------------------------------- metrics --
def gain(g):
    return 2 ** g - 1


def ndcg_at_k(ranked, judgements, k=10):
    import math
    dcg = sum(gain(judgements.get(d, 0)) / math.log2(i + 2)
              for i, d in enumerate(ranked[:k]))
    ideal = sum(gain(g) / math.log2(i + 2)
                for i, g in enumerate(sorted(judgements.values(), reverse=True)[:k]))
    return 0.0 if ideal == 0 else dcg / ideal


def rr(ranked, judgements, k=10):
    for i, d in enumerate(ranked[:k]):
        if judgements.get(d, 0) >= RELEVANCE_THRESHOLD:
            return 1 / (i + 1)
    return 0.0


def main():
    blog = open(BLOG).read()
    ev = json.load(open(EVAL))
    sweep = json.load(open(SWEEP))
    queries = {q["id"]: q for q in json.load(
        open(os.path.join(ROOT, "datasets", "queries.json")))["queries"]} \
        if False else None  # judgements already live inside evaluation.json

    print("=" * 78)
    print("1. RECOMPUTING METRICS FROM RAW PER-QUERY RANKINGS")
    print("=" * 78)

    # The evaluation stores each system's full ranking per query. Recompute the
    # aggregate from those rankings and compare to the stored summary.
    judge = {}
    qs = json.load(open(os.path.join(ROOT, "datasets", "queries.json")))["queries"]
    for q in qs:
        judge[q["id"]] = q["relevance"]

    systems = [r["system"] for r in ev["overall"]]
    for sysname in systems:
        ndcgs, rrs = [], []
        for row in ev["perQuery"]:
            ranked = row["rankings"].get(sysname)
            if ranked is None:
                continue
            ndcgs.append(ndcg_at_k(ranked, judge[row["id"]], 10))
            rrs.append(rr(ranked, judge[row["id"]], 10))
        recomputed_ndcg = sum(ndcgs) / len(ndcgs)
        recomputed_mrr = sum(rrs) / len(rrs)
        stored = next(r for r in ev["overall"] if r["system"] == sysname)
        check(f"{sysname} NDCG@10 (stored vs recomputed)",
              stored["ndcg@10"], round(recomputed_ndcg, 4))
        check(f"{sysname} MRR (stored vs recomputed)",
              stored["mrr"], round(recomputed_mrr, 4))

    print("=" * 78)
    print("2. BLOG TABLE VALUES vs results/evaluation.json")
    print("=" * 78)

    blog_names = {
        "BM25 only": "bm25",
        "Vector only": "vector",
        "Hybrid — RRF, equal weights": "hybrid-rrf",
        "Hybrid — RRF, routed weights": "hybrid-routed",
        "Hybrid — weighted, routed": "hybrid-linear",
        "Hybrid + cross-encoder rerank": "hybrid-routed-reranked",
        "Native ES `rrf` retriever": "native-rrf",
    }
    for label, key in blog_names.items():
        row = next((r for r in ev["overall"] if r["system"] == key), None)
        if not row:
            bad.append((f"system {key} missing from results", "present", "absent"))
            continue
        # find the blog's row for this system and parse its numbers
        pat = re.escape(f"| {label}") .replace(r"\|\ ", r"\|\s*")
        m = re.search(r"^\|\s*\**" + re.escape(label) + r"\**\s*\|(.+)$", blog, re.M)
        if not m:
            bad.append((f"blog row for '{label}'", "found", "NOT FOUND"))
            continue
        cells = [c.strip().strip("*").strip() for c in m.group(1).split("|")]
        nums = [c for c in cells if re.fullmatch(r"-?\d+(\.\d+)?", c)]
        if len(nums) >= 5:
            for i, metric in enumerate(["p@5", "p@10", "r@10", "mrr", "ndcg@10"]):
                check(f"BLOG {label} {metric}", float(nums[i]), row[metric])

    print("=" * 78)
    print("3. BY-QUERY-TYPE TABLE")
    print("=" * 78)
    for t in ev["byType"]:
        m = re.search(r"^\|\s*" + re.escape(t["type"]) + r"\s*\|\s*(\d+)\s*\|(.+)$",
                      blog, re.M)
        if not m:
            continue
        check(f"BLOG by-type n for {t['type']}", int(m.group(1)), t["queries"])
        cells = [c.strip().strip("*").strip() for c in m.group(2).split("|")]
        nums = [c for c in cells if re.fullmatch(r"\d\.\d+", c)]
        order = ["bm25", "vector", "hybrid-rrf", "hybrid-routed",
                 "hybrid-linear", "hybrid-routed-reranked"]
        for i, key in enumerate(order):
            if i < len(nums) and key in t["systems"]:
                check(f"BLOG by-type {t['type']}/{key}",
                      float(nums[i]), t["systems"][key]["ndcg@10"], tol=DP3_TOL)

    print("=" * 78)
    print("4. SWEEP TABLES")
    print("=" * 78)
    alpha_row = {r["alpha"]: r for r in sweep["alphaRows"]}
    m = re.search(r"\|\s*\*\*NDCG@10 overall\*\*\s*\|(.+)\|", blog)
    if m:
        vals = [c.strip().strip("*") for c in m.group(1).split("|") if c.strip()]
        for a, v in zip([0.0, 0.2, 0.4, 0.5, 0.6, 0.8, 0.9, 1.0], vals):
            check(f"sweep alpha={a} overall", float(v), alpha_row[a]["ndcg"], tol=DP3_TOL)
    k_row = {r["rankConstant"]: r["ndcg"] for r in sweep["kRows"]}
    m = re.search(r"\|\s*NDCG@10\s*\|(.+)\|", blog)
    if m:
        vals = [c.strip().strip("*") for c in m.group(1).split("|") if c.strip()]
        for k, v in zip([1, 5, 10, 20, 60, 120, 300], vals):
            check(f"sweep k={k}", float(v), k_row[k], tol=DP3_TOL)

    print("=" * 78)
    print("4b. SIGNIFICANCE TABLE (seeded bootstrap)")
    print("=" * 78)
    sig = json.load(open(SIG))
    sig_rows = {(r["a"], r["b"]): r for r in sig["rows"]}
    blog_sig = {
        "Vector vs BM25": ("vector", "bm25"),
        "Weighted hybrid vs BM25": ("hybrid-linear", "bm25"),
        "Weighted hybrid vs equal-weight RRF": ("hybrid-linear", "hybrid-rrf"),
        "Weighted hybrid vs Vector": ("hybrid-linear", "vector"),
        "Rerank vs no rerank": ("hybrid-routed-reranked", "hybrid-routed"),
    }
    for label, key in blog_sig.items():
        row = sig_rows.get(key)
        m = re.search(r"^\|\s*" + re.escape(label) + r"\s*\|\s*([+−-]?[\d.]+)\s*\|\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*\|\s*([<\d.]+)\s*\|\s*\*\*(.+?)\*\*",
                      blog, re.M)
        if not row or not m:
            bad.append((f"significance row '{label}'", "found", "NOT FOUND"))
            continue
        check(f"SIG {label} delta",
              float(m.group(1).replace("−", "-")), row["meanDelta"], tol=0.00006)
        check(f"SIG {label} win/loss/tie",
              (int(m.group(2)), int(m.group(3)), int(m.group(4))),
              (row["wins"], row["losses"], row["ties"]))
        claimed_p = m.group(5)
        if claimed_p.startswith("<"):
            check(f"SIG {label} p {claimed_p}", True, row["p"] < float(claimed_p[1:]))
        else:
            check(f"SIG {label} p", float(claimed_p), row["p"], tol=0.00006)
        check(f"SIG {label} verdict",
              m.group(6).lower().replace("*", ""), row["verdict"].lower())

    print("=" * 78)
    print("5. CORPUS AND ENVIRONMENT CLAIMS")
    print("=" * 78)
    docs = json.load(open(os.path.join(ROOT, "datasets", "documents.json")))
    check("corpus size = 72", 72, len(docs))
    check("query count = 45", 45, len(qs))
    check("ES version 9.1.0", "9.1.0", ev["environment"]["elasticsearch"])
    check("embedding model", "Xenova/all-MiniLM-L6-v2", ev["environment"]["embeddingModel"])
    check("rank constant 60", 60, ev["environment"]["rankConstant"])
    check("relevance threshold 2", 2, ev["environment"]["relevanceThreshold"])
    check("native rrf available (trial)", True, ev["environment"]["nativeRrfAvailable"])
    check("app RRF vs native top-10 agreement = 100%", 1.0, ev["rrfAgreementTop10"])
    check("categories = 10", 10, len({d["category"] for d in docs}))

    qtype_counts = {}
    for q in qs:
        qtype_counts[q["type"]] = qtype_counts.get(q["type"], 0) + 1
    for t, n in [("exact-identifier", 8), ("semantic", 16), ("typo", 6),
                 ("jargon-spec", 6), ("ambiguous", 5), ("filtered", 1), ("mixed", 3)]:
        check(f"query type count {t}", n, qtype_counts.get(t, 0))

    # prose claims about term document frequency, parsed straight from the blog
    def doc_freq(term):
        pat = re.compile(r"\b" + re.escape(term) + r"s?\b", re.I)
        return sum(1 for d in docs
                   if pat.search(d["title"] + " " + d["description"] + " "
                                 + " ".join(d["tags"])))

    m = re.search(r'"laptop" appears in (\d+) of the (\d+) documents; "(\w+)" appears in exactly one',
                  blog)
    if m:
        check("IDF claim: laptop df", int(m.group(1)), doc_freq("laptop"))
        check("IDF claim: corpus size", int(m.group(2)), len(docs))
        check(f"IDF claim: {m.group(3)} df == 1", 1, doc_freq(m.group(3)))
    else:
        bad.append(("IDF sentence not found in expected form", "present", "absent"))

    m = re.search(r"72 product documents across (\w+) categories", blog)
    if m:
        words = {"nine": 9, "ten": 10, "eleven": 11}
        check("blog stated category count", words.get(m.group(1), m.group(1)),
              len({d["category"] for d in docs}))

    check("BM25 mean candidates 16.8", 16.8,
          round(sweep["candidateStats"]["lexicalMean"], 1), tol=0.05)
    check("vector mean candidates 50.0", 50.0,
          round(sweep["candidateStats"]["vectorMean"], 1), tol=0.05)
    for t, v in [("exact-identifier", 7.9), ("typo", 8.7), ("ambiguous", 8.0),
                 ("jargon-spec", 10.5), ("semantic", 27.8), ("mixed", 26.7)]:
        check(f"BM25 candidates / {t}", v,
              sweep["candidateStats"]["lexicalByType"][t], tol=0.05)

    print("=" * 78)
    print("6. REPORTING")
    print("=" * 78)
    for label, claimed, actual in ok:
        print(f"  PASS  {label}")
    for label, claimed, actual in bad:
        print(f"  FAIL  {label}:  blog/stored={claimed}  actual={actual}")

    print()
    print(f"{len(ok)} passed, {len(bad)} failed")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
