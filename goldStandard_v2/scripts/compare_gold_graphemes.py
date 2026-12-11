#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: compare_gold_graphemes.py
Description: Workflow Stage 1, Step 6.7. Compares the gold standard with the
             pipeline on GRAPHEMES (not on Unicode code points, not on
             readings), on the shallow and the deep level.
             Gold: the sign name of every reading unit (sign_name) gets its
             graphemes from sign_graphemes.csv of Step 4b; a name that is not
             in the table is decomposed with the same functions
             (12_build_sign_graphemes.py), so both sides follow one rule.
             Pipeline: grapheme.csv of Step 5.2 already holds the columns
             shallow and deep (one row per token).
             Line by line (line_ref), the two grapheme sequences are aligned
             (difflib) and counted:
                 precision = matched graphemes / pipeline graphemes
                 recall    = matched graphemes / gold graphemes
                 F1        = harmonic mean of the two
             Gold units that are not rows of grapheme.csv are left out:
             numbers (NUM), unreadable signs (UNCLEAR), determinatives in
             braces and phonetic complements {+...}. Two kinds of DET of the
             gold are written without braces and stay in: the classifier at
             the head of a lexical entry and the plural marker meš.
             Outputs (out_dir):
                 grapheme_agreement_by_stratum.csv  P / R / F1 per level and
                                                    stratum (all, school /
                                                    practical, corpus, site,
                                                    split)
                 grapheme_differences.csv           every line segment where
                                                    gold and pipeline differ
                 grapheme_difference_types.csv      the differences grouped,
                                                    with counts
Author: Aima
Date: 2026-12-11
Version: 2.0
Usage: python3 scripts/compare_gold_graphemes.py gold_signs.csv grapheme.csv out_dir
       [--scripts FOLDER_OF_12_build_sign_graphemes.py]
"""

import argparse
import csv
import difflib
import importlib.util
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]                       # research-thesis/
LEVELS = ("shallow", "deep")
# gold units that are not rows of grapheme.csv
LEFT_OUT_FUNCTIONS = {"NUM", "UNCLEAR"}
LEFT_OUT_RULES = {"phonetic_complement_{+}"}
DET_KEPT_RULES = {"lex:classifier_word_entry_head", "akk:plural_marker_meš"}


def find_scripts_folder() -> Path:
    """The newest research-thesis/4-scripts_v* folder that has script 12."""
    found = sorted(REPO.glob("4-scripts_v*/12_build_sign_graphemes.py"),
                   key=lambda p: p.parent.name)
    if not found:
        raise SystemExit("12_build_sign_graphemes.py not found: give --scripts FOLDER")
    return found[-1].parent


def load_module(folder: Path):
    path = folder / "12_build_sign_graphemes.py"
    spec = importlib.util.spec_from_file_location("sign_graphemes", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def gold_lines(path):
    """(tablet, line_ref) -> list of gold units (one per reading unit)."""
    seen, by_line = set(), defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            uid = r["reading_unit_id"]
            if uid in seen:
                continue                      # component rows of the same unit
            seen.add(uid)
            if r["sign_function"] in LEFT_OUT_FUNCTIONS or r["function_rule"] in LEFT_OUT_RULES:
                continue
            if r["sign_function"] == "DET" and r["function_rule"] not in DET_KEPT_RULES:
                continue                      # determinative in braces
            by_line[(r["artifact_id"], r["line_ref"])].append({
                "name": r["sign_name"], "reading": r["reading"],
                "school": r["is_school_text"], "corpus": r["corpus_group"],
                "site": r["provenience"].split(" (")[0], "split": r["split"]})
    return by_line


def pipe_lines(path, tablets):
    """(tablet, line_ref) -> list of pipeline tokens of grapheme.csv."""
    by_line = defaultdict(list)
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["artifact_id"] in tablets:
                by_line[(r["artifact_id"], r["line_ref"])].append(
                    {"name": r["sign_name"], "reading": r["reading"],
                     "shallow": r["shallow"].split(), "deep": r["deep"].split()})
    return by_line


def strata(u):
    yield "all"
    yield "school" if u["school"] == "1" else "practical"
    yield "corpus:" + u["corpus"]
    yield "site:" + (u["site"] or "(empty)")
    yield "split:" + u["split"]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("gold")
    ap.add_argument("grapheme")
    ap.add_argument("out_dir")
    ap.add_argument("--scripts", default=None,
                    help="folder of 12_build_sign_graphemes.py (default: newest 4-scripts_v*)")
    args = ap.parse_args()
    folder = Path(args.scripts) if args.scripts else find_scripts_folder()
    mod = load_module(folder)
    table_path = folder / "output" / "step4" / "sign_graphemes.csv"
    table = mod.load_table(table_path) if table_path.exists() else {}
    print(f"rules: {folder / '12_build_sign_graphemes.py'}; "
          f"table: {len(table):,} names" + ("" if table else " (not found, rules only)"))
    cache = {}

    def gold_graphemes(name, level):
        if name not in cache:
            row = table.get(name)
            if row is not None:
                cache[name] = {"shallow": row["shallow"].split(), "deep": row["deep"].split()}
            else:
                cache[name] = mod.decompose(name)
        return cache[name][level]

    gold = gold_lines(args.gold)
    pipe = pipe_lines(args.grapheme, {t for t, _ in gold})
    out = Path(args.out_dir)
    out.mkdir(parents=True, exist_ok=True)

    score = defaultdict(lambda: defaultdict(lambda: [0, 0, 0]))   # stratum -> level -> [m, g, p]
    diffs, types = [], Counter()
    for key, gl in gold.items():
        if not gl:
            continue
        pl = pipe.get(key, [])
        info = gl[0]
        for level in LEVELS:
            g_seq = [g for u in gl for g in gold_graphemes(u["name"], level)]
            p_seq = [g for p in pl for g in p[level]]
            sm = difflib.SequenceMatcher(a=g_seq, b=p_seq, autojunk=False)
            matched = sum(b.size for b in sm.get_matching_blocks())
            for s in strata(info):
                c = score[s][level]
                c[0] += matched
                c[1] += len(g_seq)
                c[2] += len(p_seq)
            for op, a1, a2, b1, b2 in sm.get_opcodes():
                if op == "equal":
                    continue
                g_part, p_part = " ".join(g_seq[a1:a2]), " ".join(p_seq[b1:b2])
                types[(level, op, g_part, p_part)] += 1
                diffs.append({"level": level, "tablet": key[0], "line_ref": key[1],
                              "school": info["school"], "corpus": info["corpus"],
                              "site": info["site"], "op": op, "gold_graphemes": g_part,
                              "pipeline_graphemes": p_part,
                              "gold_readings": " ".join(u["reading"] for u in gl),
                              "pipeline_readings": " ".join(p["reading"] for p in pl),
                              "gold_names": " ".join(u["name"] for u in gl),
                              "pipeline_names": " ".join(p["name"] for p in pl)})

    with open(out / "grapheme_agreement_by_stratum.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["stratum", "level", "gold_graphemes", "pipeline_graphemes", "matched",
                    "precision_pct", "recall_pct", "f1_pct"])
        for s in sorted(score, key=lambda k: (k != "all", k)):
            for level in LEVELS:
                m, g, p = score[s][level]
                pr, rc = (100 * m / p if p else 0), (100 * m / g if g else 0)
                f1 = 2 * pr * rc / (pr + rc) if pr + rc else 0
                w.writerow([s, level, g, p, m, f"{pr:.1f}", f"{rc:.1f}", f"{f1:.1f}"])
    fields = ["level", "tablet", "line_ref", "school", "corpus", "site", "op",
              "gold_graphemes", "pipeline_graphemes", "gold_readings", "pipeline_readings",
              "gold_names", "pipeline_names"]
    with open(out / "grapheme_differences.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(diffs)
    with open(out / "grapheme_difference_types.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["level", "op", "gold_graphemes", "pipeline_graphemes", "count"])
        for (level, op, g, p), n in types.most_common():
            w.writerow([level, op, g, p, n])

    for s in ("all", "school", "practical"):
        for level in LEVELS:
            m, g, p = score[s][level]
            if g and p:
                pr, rc = 100 * m / p, 100 * m / g
                print(f"{s:10} {level:8} gold {g:5}  pipeline {p:5}  matched {m:5}  "
                      f"P {pr:5.1f}  R {rc:5.1f}  F1 {2 * pr * rc / (pr + rc):5.1f}")
    print(f"written to {out}")


if __name__ == "__main__":
    main()
