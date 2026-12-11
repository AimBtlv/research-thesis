#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: run_all.py
Description: Runs the whole gold-standard package (Stage 1, Steps 6-7) with one
             command, in the order of the guidelines:
               6.4-6.5  rebuild gold_signs.csv from the ATF of the 50 tablets
               6.6      split 90 / 10 and exports
               check    the rebuilt gold standard equals data/gold_signs.csv
               7.1      rule draft for the 5 validation tablets
               7.2b     train lexicon applied to the draft (no LLM)
               7.3      evaluation of both against the validation split
               6.7      comparison with the pipeline (grapheme.csv), if found:
                        on graphemes, shallow and deep level
                        (compare_gold_graphemes.py) for grapheme.csv of the
                        graphemic workflow (scripts v17); glyph by glyph
                        (compare_gold_pipeline.py) for an older grapheme.csv
             Optional, by flag:
               --llm       7.2 LLM correction of the validation draft
                           (needs `pip install anthropic` and ANTHROPIC_API_KEY)
               --llm-dry   7.2 without API calls: writes the prompts only
               --full      7.4-7.5 rule draft and quality report for the
                           whole corpus (about 1.5 min, about 600 MB)
             Inputs are found automatically when the package lies inside the
             repository (research-thesis/goldStandard_v2/); every path can
             also be given by an option. All results go to rebuild/ and runs/.
Author: Aima
Date: 2026-12-11
Version: 1.1
Usage: python3 run_all.py [--osl PATH] [--grapheme PATH] [--atf DIR]
                          [--llm | --llm-dry] [--full]
"""

import argparse
import csv
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

# CONFIGURATION
PKG = Path(__file__).resolve().parent              # goldStandard_v2/
DATA = PKG / "data"
SCRIPTS = PKG / "scripts"
REBUILD = PKG / "rebuild"                           # Step 6 rebuilt from scratch
RUNS = PKG / "runs"                                 # Step 7 and 6.7 results

# relative places of the inputs inside the repository (searched upwards)
OSL_CANDIDATES = ["osl.asl", "2-dataset/DataProfile/step1/6_osl.asl",
                  "2-dataset/DataProfile/6_osl.asl"]
GRAPHEME_CANDIDATES = ["4-scripts_v17/output/step5/grapheme.csv",
                       "4-scripts_v16/output/step5/grapheme.csv",
                       "pipeline_v16/output/step5/grapheme.csv"]
ATF_CANDIDATES = ["2-dataset/InputData/1.downloadCorpusATF"]

results = []                                        # (step, what, status, seconds)


def find_upwards(candidates, levels=4):
    """First existing path among the candidates, looked for in the package
    folder and in up to `levels` parent folders."""
    base = PKG
    for _ in range(levels + 1):
        for c in candidates:
            p = base / c
            if p.exists():
                return p
        base = base.parent
    return None


def run(step, what, args, env_extra=None):
    """Run one script of the package; stop the whole run if it fails."""
    env = dict(os.environ, PYTHONIOENCODING="utf-8", **(env_extra or {}))
    print(f"\n=== [{step}] {what} ===")
    t0 = time.time()
    proc = subprocess.run([sys.executable] + [str(a) for a in args], cwd=PKG, env=env)
    sec = time.time() - t0
    ok = proc.returncode == 0
    results.append((step, what, "OK" if ok else f"ERROR ({proc.returncode})", sec))
    if not ok:
        report()
        sys.exit(f"Step {step} failed: see the messages above.")


def skip(step, what, reason):
    print(f"\n=== [{step}] {what} === SKIP: {reason}")
    results.append((step, what, "SKIP: " + reason, 0.0))


def compare_gold_files(a: Path, b: Path):
    """Row-by-row check that the rebuilt gold standard equals the packaged one."""
    with open(a, encoding="utf-8-sig") as f1, open(b, encoding="utf-8-sig") as f2:
        r1, r2 = list(csv.reader(f1)), list(csv.reader(f2))
    diff = sum(x != y for x, y in zip(r1, r2)) + abs(len(r1) - len(r2))
    return len(r1) - 1, diff


def report():
    print("\n" + "=" * 78)
    print(f"{'step':6} {'what':44} {'result':18} {'time':>6}")
    print("-" * 78)
    for step, what, status, sec in results:
        print(f"{step:6} {what[:44]:44} {status[:18]:18} {sec:5.0f}s")
    print("=" * 78)
    print(f"Results: {REBUILD.relative_to(PKG)}/ and {RUNS.relative_to(PKG)}/")


def main():
    ap = argparse.ArgumentParser(description="Run the gold-standard package (Steps 6-7).")
    ap.add_argument("--osl", help="path to osl.asl (default: found in the repository)")
    ap.add_argument("--grapheme", help="path to grapheme.csv of the pipeline (Step 6.7)")
    ap.add_argument("--atf", help="ATF folder of the whole corpus (needed for --full)")
    ap.add_argument("--llm", action="store_true", help="run Step 7.2 with the API")
    ap.add_argument("--llm-dry", action="store_true", help="Step 7.2: prompts only")
    ap.add_argument("--model", default="claude-sonnet-5-5", help="model for Step 7.2")
    ap.add_argument("--full", action="store_true", help="run Steps 7.4-7.5 on the whole corpus")
    a = ap.parse_args()

    # --- inputs ---
    osl = Path(a.osl) if a.osl else find_upwards(OSL_CANDIDATES)
    if not osl or not osl.exists():
        sys.exit("osl.asl not found. Put it into the package folder or give --osl PATH.")
    grapheme = Path(a.grapheme) if a.grapheme else find_upwards(GRAPHEME_CANDIDATES)
    print(f"osl.asl     : {osl}")
    print(f"grapheme.csv: {grapheme or '(not found: Step 6.7 will be skipped)'}")
    REBUILD.mkdir(exist_ok=True)
    RUNS.mkdir(exist_ok=True)

    # --- Step 6.4-6.5: rebuild the gold standard from the ATF of the sample ---
    shutil.copy(DATA / "gold_sample_tablets.csv", REBUILD / "gold_sample_tablets.csv")
    shutil.copytree(PKG / "corpus" / "gold_corpus_atf", REBUILD / "gold_corpus_atf",
                    dirs_exist_ok=True)
    corrections = next((p for p in (PKG / "corrections.csv", DATA / "corrections.csv")
                        if p.exists()), None)          # Step 6.8 decisions, if any
    args = [SCRIPTS / "build_gold.py", osl, REBUILD] + ([corrections] if corrections else [])
    run("6.4", "rebuild gold_signs.csv" + (" + corrections" if corrections else ""), args)

    # --- Step 6.6: split and exports ---
    run("6.6", "split 90 / 10 and exports", [SCRIPTS / "finalize_gold.py", REBUILD])

    # --- check: reproducible? ---
    n, diff = compare_gold_files(REBUILD / "gold_signs.csv", DATA / "gold_signs.csv")
    status = "identical" if diff == 0 else f"{diff} rows differ"
    if corrections and diff:
        status += " (corrections applied)"
    print(f"\n=== [check] rebuilt gold_signs.csv vs data/: {n} rows, {status} ===")
    results.append(("check", "rebuild equals data/gold_signs.csv", status, 0.0))

    # --- Step 7.1: rule draft for the validation tablets ---
    run("7.1", "rule draft (validation tablets)",
        [SCRIPTS / "annotate_corpus.py", osl, DATA / "gold_sample_tablets.csv",
         PKG / "corpus" / "gold_corpus_atf", RUNS / "val_rules.csv"], {"ONLY_SPLIT": "val"})

    # --- Step 7.2b: lexicon of the train split ---
    run("7.2b", "train lexicon on the draft",
        [SCRIPTS / "apply_lexicon.py", DATA / "gold_train.csv", RUNS / "val_rules.csv",
         RUNS / "val_lex.csv"])

    # --- Step 7.2: LLM (optional) ---
    if a.llm or a.llm_dry:
        args = [PKG / "ai" / "run_llm_annotation.py", RUNS / "val_rules.csv",
                DATA / "gold_train.csv", RUNS / "val_llm.csv", "--model", a.model]
        run("7.2", "LLM correction" + (" (dry run)" if a.llm_dry else ""),
            args + (["--dry-run"] if a.llm_dry else []))
    else:
        skip("7.2", "LLM correction", "use --llm or --llm-dry")

    # --- Step 7.3: evaluation on the 10 % ---
    run("7.3", "evaluate rules", [SCRIPTS / "evaluate.py", DATA / "gold_val.csv",
                                   RUNS / "val_rules.csv", RUNS / "eval_rules.md"])
    run("7.3", "evaluate rules + lexicon", [SCRIPTS / "evaluate.py", DATA / "gold_val.csv",
                                             RUNS / "val_lex.csv", RUNS / "eval_lex.md"])
    if a.llm and (RUNS / "val_llm.csv").exists():
        run("7.3", "evaluate LLM", [SCRIPTS / "evaluate.py", DATA / "gold_val.csv",
                                     RUNS / "val_llm.csv", RUNS / "eval_llm.md"])

    # --- Step 6.7: comparison with the pipeline ---
    if grapheme and grapheme.exists():
        with open(grapheme, encoding="utf-8-sig") as f:
            header = f.readline()
        if "shallow" in header.split(","):        # graphemic workflow (v17)
            run("6.7", "gold vs pipeline (graphemes, shallow and deep)",
                [SCRIPTS / "compare_gold_graphemes.py", DATA / "gold_signs.csv", grapheme,
                 RUNS / "compare_graphemes", "--scripts", grapheme.parents[2]])
        else:
            run("6.7", "gold vs pipeline (glyph by glyph)",
                [SCRIPTS / "compare_gold_pipeline.py", DATA / "gold_signs.csv", grapheme,
                 RUNS / "compare_pipeline"])
    else:
        skip("6.7", "gold vs pipeline", "grapheme.csv not found (use --grapheme)")

    # --- Step 7.4-7.5: whole corpus (optional) ---
    if a.full:
        atf = Path(a.atf) if a.atf else find_upwards(ATF_CANDIDATES)
        if not atf or not atf.exists():
            skip("7.4", "rule draft, whole corpus", "ATF folder not found (use --atf)")
        else:
            run("7.4", "rule draft, whole corpus",
                [SCRIPTS / "annotate_corpus.py", osl, DATA / "corpus_tablet_stats.csv", atf,
                 RUNS / "full_rules.csv"])
            run("7.5", "quality report per corpus",
                [SCRIPTS / "corpus_quality.py", RUNS / "full_rules.csv", RUNS / "quality.md"])
    else:
        skip("7.4", "whole corpus", "use --full")

    report()


if __name__ == "__main__":
    main()
