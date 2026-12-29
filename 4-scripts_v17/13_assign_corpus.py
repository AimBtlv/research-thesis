#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 13_assign_corpus.py
Description: Workflow Stage 1, Step 5.3. Assigns every tablet of
             grapheme.csv to one corpus of the thesis and writes the table
             tablet_corpus.csv (one row per tablet). grapheme.csv itself is
             not changed: the corpus is a separate layer that the analysis
             joins by artifact_id, so a change of the rules does not need a
             new run of 07 and 08.
             The rules are applied in this order; the first one that fits
             decides, and the column `rule` says which one it was:
               1. professor:tablet  a decision for this one tablet
                                    (2-dataset/DataProfile/corpus/
                                    professor_corpus_tablets.csv, optional);
               2. professor:group   a decision for a group "first CDLI genre +
                                    school flag" (file P17 of the manual
                                    check, applied by 11 and written to
                                    output/step6/professor_corpus_rules.csv);
               3. flag              CDLI is_school_text = 1 -> SCHOOL,
                                    whatever the genre;
               4. genre:<keyword>   the FIRST genre of the CDLI field
                                    `genres` contains a keyword of
                                    GENRE_RULES (the mapping of the gold
                                    standard, guidelines v3, section 6.3);
               5. none              nothing fits -> UNASSIGNED.
             The CDLI fields are only read, never changed.
             Outputs (output/step5/):
               tablet_corpus.csv          one row per tablet
               tablet_corpus_report.md    counts by corpus, rule and genre
Author: Aima
Date: 2026-12-29
Version: 1.0
Usage: python3 13_assign_corpus.py
"""

import csv
import sys
from collections import Counter, defaultdict
from pathlib import Path

# CONFIGURATION

# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
OUT = HERE / "output"
GRAPHEME = OUT / "step5" / "grapheme.csv"
GROUP_RULES = OUT / "step6" / "professor_corpus_rules.csv"            # written by 11 (P17)
TABLET_RULES = ROOT / "2-dataset" / "DataProfile" / "corpus" / "professor_corpus_tablets.csv"
OUTPUT_TABLE = OUT / "step5" / "tablet_corpus.csv"
OUTPUT_REPORT = OUT / "step5" / "tablet_corpus_report.md"

# --- The corpora of the thesis (project description) and two technical values ---
CORPORA = ["SCHOOL", "LEXICAL", "ADMIN", "LEGAL", "LETTER", "LIT", "SCHOLARLY",
           "ROYAL", "UNASSIGNED", "EXCLUDED"]

# --- Genre keyword -> corpus, checked in this order against the FIRST genre ---
# (mapping of the gold standard; 'letter' is checked before 'literary', so
#  "Literary letter and letter-prayer" is LETTER: open question, file P17)
GENRE_RULES = [
    ("lexical", "LEXICAL"), ("thematic word list", "LEXICAL"),
    ("administrative", "ADMIN"), ("account", "ADMIN"), ("receipt", "ADMIN"),
    ("legal", "LEGAL"), ("contracts", "LEGAL"), ("inheritance", "LEGAL"),
    ("judicial", "LEGAL"), ("marriage", "LEGAL"), ("dowries", "LEGAL"),
    ("adoption", "LEGAL"),
    ("letter", "LETTER"),
    ("literary", "LIT"), ("wisdom", "LIT"), ("prayer", "LIT"),
    ("incantation", "LIT"), ("ritual", "LIT"),
    ("mathematical", "SCHOLARLY"), ("scholarly", "SCHOLARLY"),
    ("divination", "SCHOLARLY"), ("medical", "SCHOLARLY"),
]

TABLE_FIELDS = ["artifact_id", "is_school_text", "genre_name", "genre_first",
                "provenance", "n_tokens", "corpus", "rule", "professor_corpus"]


# ---------------------------------------------------------------- helpers
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def first_genre(genres: str) -> str:
    """First genre of the CDLI field ('Lexical; Literary' -> 'Lexical');
    '(empty)' when the field is empty."""
    return genres.split(";")[0].strip() or "(empty)"


def group_key(genre_first: str, flag: str) -> tuple:
    return genre_first.strip(), (flag.strip() or "0")


# ---------------------------------------------------------------- inputs
def read_tablets(path) -> dict:
    """artifact_id -> metadata of the tablet and its number of tokens.
    grapheme.csv is read row by row (about 400 MB)."""
    tablets = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            a = r["artifact_id"]
            t = tablets.get(a)
            if t is None:
                t = tablets[a] = {"artifact_id": a,
                                  "is_school_text": r.get("is_school_text", "").strip(),
                                  "genre_name": r.get("genre_name", "").strip(),
                                  "provenance": r.get("provenance", "").strip(),
                                  "n_tokens": 0}
            t["n_tokens"] += 1
    return tablets


def read_group_rules(path) -> tuple:
    """(genre_first, flag) -> corpus from P17 (via 11); and the invalid rows."""
    rules, invalid = {}, []
    if not path.exists():
        return rules, invalid
    for r in read_csv(path):
        corpus = r.get("corpus", "").strip().upper()
        if corpus not in CORPORA:
            invalid.append({**r, "problem": f"unknown corpus '{corpus}'"})
            continue
        rules[group_key(r["genre_first"], r["is_school_text"])] = corpus
    return rules, invalid


def read_tablet_rules(path) -> tuple:
    """artifact_id -> corpus for single tablets; and the invalid rows."""
    rules, invalid = {}, []
    if not path.exists():
        return rules, invalid
    for r in read_csv(path):
        corpus = r.get("corpus", "").strip().upper()
        if corpus not in CORPORA:
            invalid.append({**r, "problem": f"unknown corpus '{corpus}'"})
            continue
        rules[r["artifact_id"].strip()] = corpus
    return rules, invalid


# ---------------------------------------------------------------- rules
def assign(t: dict, group_rules: dict, tablet_rules: dict) -> tuple:
    """(corpus, rule, professor_corpus) of one tablet."""
    gfirst = first_genre(t["genre_name"])
    if t["artifact_id"] in tablet_rules:
        c = tablet_rules[t["artifact_id"]]
        return c, "professor:tablet", c
    key = group_key(gfirst, t["is_school_text"])
    if key in group_rules:
        c = group_rules[key]
        return c, "professor:group", c
    if t["is_school_text"] == "1":
        return "SCHOOL", "flag", ""
    low = gfirst.lower()
    if gfirst != "(empty)":
        for kw, corpus in GENRE_RULES:
            if kw in low:
                return corpus, f"genre:{kw}", ""
    return "UNASSIGNED", "none", ""


# ---------------------------------------------------------------- report
def write_report(rows, invalid):
    by_corpus, tok = Counter(), Counter()
    by_rule = Counter()
    by_group = defaultdict(Counter)
    for r in rows:
        by_corpus[r["corpus"]] += 1
        tok[r["corpus"]] += r["n_tokens"]
        by_rule[r["rule"].split(":")[0]] += 1
        by_group[(r["genre_first"], r["is_school_text"] or "0")][r["corpus"]] += 1
    lines = ["# **Corpus Of Every Tablet (Step 5.3)**", "",
             f"- tablets: **{len(rows):,}**, tokens: **{sum(tok.values()):,}**",
             f"- invalid decisions of the professor (not used): **{len(invalid)}**", "",
             "## **By Corpus**", "", "| corpus | tablets | tokens |", "|---|---|---|"]
    for c in CORPORA:
        if by_corpus[c]:
            lines.append(f"| {c} | {by_corpus[c]:,} | {tok[c]:,} |")
    lines += ["", "## **By Rule**", "", "| rule | tablets |", "|---|---|"]
    for k, v in by_rule.most_common():
        lines.append(f"| {k} | {v:,} |")
    lines += ["", "## **By First CDLI Genre And School Flag**", "",
              "| genre_first | is_school_text | tablets | corpus |", "|---|---|---|---|"]
    for (g, f), c in sorted(by_group.items(), key=lambda x: -sum(x[1].values())):
        lines.append(f"| {g} | {f} | {sum(c.values()):,} | "
                     + ", ".join(f"{k} {v}" for k, v in c.most_common()) + " |")
    if invalid:
        lines += ["", "## **Invalid Decisions**", ""]
        for r in invalid:
            lines.append(f"- {r}")
    OUTPUT_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    if not GRAPHEME.exists():
        sys.exit("Run 08_tokens_to_grapheme_v15.py first (output/step5/grapheme.csv is missing).")
    print(f"[1] tablets of {GRAPHEME.name}")
    tablets = read_tablets(GRAPHEME)
    group_rules, inv_g = read_group_rules(GROUP_RULES)
    tablet_rules, inv_t = read_tablet_rules(TABLET_RULES)
    print(f"    tablets: {len(tablets):,}; decisions of the professor: "
          f"{len(group_rules)} groups, {len(tablet_rules)} tablets")
    rows = []
    for a in sorted(tablets):
        t = tablets[a]
        corpus, rule, prof = assign(t, group_rules, tablet_rules)
        rows.append({**t, "genre_first": first_genre(t["genre_name"]),
                     "corpus": corpus, "rule": rule, "professor_corpus": prof})
    write_csv(OUTPUT_TABLE, rows, TABLE_FIELDS)
    write_report(rows, inv_g + inv_t)
    c = Counter(r["corpus"] for r in rows)
    print("[2] " + ", ".join(f"{k} {c[k]:,}" for k in CORPORA if c[k]))
    print(f"[3] {OUTPUT_TABLE}\n    {OUTPUT_REPORT}")
    if inv_g or inv_t:
        print(f"[WARN] {len(inv_g) + len(inv_t)} decisions with an unknown corpus were not used")


if __name__ == "__main__":
    main()
