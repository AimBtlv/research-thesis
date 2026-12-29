#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 00_run_pipeline.py
Description: Workflow Stage 1 (graphemic workflow). Runs the whole pipeline
             with one command, without VS Code:
                 python3 00_run_pipeline.py
             The scripts are run one after another, in the order of the
             workflow (not in the order of their numbers):
               01-04  Step 1    Unicode signs and their readings
               05     Step 2    Diri list
               06     Step 3-4  sign catalogue
               11     Step 6.0  decisions of the professor applied to the
                                catalogue (nothing to do on the first run)
               12     Step 4b   graphemes of every sign of the catalogue
                                (shallow / deep): the grapheme is decided here
               07     Step 5.1  ATF -> atf_tokens.csv (reading -> sign)
               08     Step 5.2  atf_tokens.csv -> grapheme.csv (one row = one
                                token, with its graphemes on both levels)
               13     Step 5.3  corpus of every tablet -> tablet_corpus.csv
                                (CDLI school flag, CDLI genre, decisions of P17)
               09     check     PASS / DIFF for every step
               10     Step 6.0  files of the manual check for the professor
             The run stops at the first script that fails and prints its name.
             Options:
                 --from 12   start at script 12 and run the rest of the list
                             (e.g. after a change of the grapheme rules)
                 --from 13   only the corpora, the check and the P files
                             (after a decision of P17 only: first run
                             python3 11_apply_manual_check.py, then
                             --from 13, so that 07 and 08 are not repeated)
                 --list      only print the scripts and their steps
Author: Aima
Date: 2026-12-29
Version: 2.1 (13_assign_corpus.py, Step 5.3)
Usage: python3 00_run_pipeline.py [--from NN] [--list]
"""

import subprocess
import sys
import time
from pathlib import Path

# --- The scripts, in run order: (file, step of the workflow, what it does) ---
SCRIPTS = [
    ("01_build_syllabary_CM.py",        "1.1",   "syllabary Syllabary_CM.csv (without Uruk2)"),
    ("02_join_unicode_syllabary_CM.py", "1.2",   "Unicode signs x syllabary, OSL decides the sign"),
    ("03_build_rest_unicode_signs.py",  "1.3",   "the other Unicode signs from OSL"),
    ("04_join_matched_rest_signs.py",   "1.4",   "full list of 1,234 Unicode signs"),
    ("05_build_diri_lexical_list.py",   "2",     "Diri list (skipped without the Oracc JSON)"),
    ("06_build_sign_catalogue_v13.py",  "3-4",   "compound readings + sign catalogue"),
    ("11_apply_manual_check.py",        "6.0b",  "decisions of the professor -> catalogue"),
    ("12_build_sign_graphemes.py",      "4b",    "graphemes of every sign (shallow / deep)"),
    ("07_parse_atf_to_tokens_v15.py",   "5.1",   "ATF -> atf_tokens.csv (whole OB corpus)"),
    ("08_tokens_to_grapheme_v15.py",    "5.2",   "atf_tokens.csv -> grapheme.csv"),
    ("13_assign_corpus.py",             "5.3",   "corpus of every tablet -> tablet_corpus.csv"),
    ("09_verify_pipeline.py",           "check", "PASS / DIFF for every step"),
    ("10_build_manual_check.py",        "6.0a",  "files P02-P17 for the manual check"),
]

HERE = Path(__file__).resolve().parent      # the scripts always run from their own folder


def parse_args(argv):
    """Very small argument parser: --from NN and --list."""
    start, only_list = None, False
    if "--list" in argv:
        only_list = True
    if "--from" in argv:
        i = argv.index("--from")
        if i + 1 >= len(argv):
            sys.exit("[ERROR] --from needs a number, e.g. --from 07")
        start = argv[i + 1].zfill(2)
    return start, only_list


def main():
    if sys.version_info < (3, 9):
        sys.exit(f"[ERROR] Python 3.9 or newer is needed (this is {sys.version.split()[0]})")

    start, only_list = parse_args(sys.argv[1:])
    todo = SCRIPTS
    if start:
        # start at the POSITION of that script in the run order
        pos = next((k for k, s in enumerate(SCRIPTS) if s[0][:2] == start), None)
        if pos is None:
            sys.exit(f"[ERROR] no script with the number {start}")
        todo = SCRIPTS[pos:]

    missing = [name for name, _, _ in todo if not (HERE / name).exists()]
    if any(n.startswith("08_") for n, _, _ in todo) and not (HERE / SCRIPTS[7][0]).exists():
        missing.append(SCRIPTS[7][0])          # 08 uses the functions of 12
    if missing:
        sys.exit("[ERROR] missing in " + str(HERE) + ":\n  " + "\n  ".join(missing))

    print(f"Python {sys.version.split()[0]} | folder {HERE}")
    for name, step, what in todo:
        print(f"  {name:34} step {step:5} {what}")
    if only_list:
        return

    total_start = time.time()
    for k, (name, step, what) in enumerate(todo, 1):
        print(f"\n=== [{k}/{len(todo)}] {name} (step {step}) ===", flush=True)
        t0 = time.time()
        result = subprocess.run([sys.executable, name], cwd=HERE)
        took = time.time() - t0
        if result.returncode != 0:
            print(f"\n[STOP] {name} failed (exit code {result.returncode}) after {took:.0f} s.")
            print("       Fix the error shown above, then continue with:")
            print(f"       python3 {Path(__file__).name} --from {name[:2]}")
            sys.exit(result.returncode)
        print(f"--- {name}: done in {took:.0f} s")

    print(f"\nThe whole pipeline finished in {(time.time() - total_start) / 60:.1f} min.")
    print("See the PASS / DIFF table of 09_verify_pipeline.py above.")


if __name__ == "__main__":
    main()
