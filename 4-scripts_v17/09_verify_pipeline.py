#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 09_verify_pipeline.py
Description: Workflow Stage 1, check after every run. Counts the outputs of
             every step and compares them with the reference numbers of the
             last checked run (REFERENCE below): PASS when equal, DIFF when
             not. A DIFF is not always an error: it shows that a step gives
             another result than before, and the cause must be found and
             explained before the new number becomes the reference.
             v3.0 (graphemic workflow):
               - Step 1.1: Syllabary_CM.csv without the Uruk2 list;
               - Step 4b: sign_graphemes.csv (12) is checked;
               - Step 5.1: every token has a line_ref;
               - Step 5.2: grapheme.csv has one row per token; the numbers of
                 graphemes on the shallow and the deep level are checked;
                 the checks of the sign function (LOGO / SYLL) are removed.
             v3.3: Step 5.3, tablet_corpus.csv of 13 (one row per tablet of
             grapheme.csv, known corpora only, counts of SCHOOL and
             UNASSIGNED).
Author: Aima
Date: 2026-12-29
Version: 3.3 (Step 5.3 corpora; 3.2: PUA codes; 3.1: no row without a grapheme)
Usage: python3 09_verify_pipeline.py
"""

import csv
from collections import Counter
from pathlib import Path

# CONFIGURATION
# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
ROOT = Path(__file__).resolve().parents[1]
DP = ROOT / "2-dataset" / "DataProfile"
UA = DP / "step1"                       # inputs of Steps 1-4
STEP2_IN = DP / "step2"                 # inputs of Step 2 (Diri, OGSL)
PROF = UA / "2_professorsFiles"
OUT = Path(__file__).resolve().parent / "output"

# --- Reference numbers of the last checked run ---
# Change them ONLY after a run whose differences were checked and explained
# (see the workflow documentation). None = no reference yet: the value is
# only reported (status NEW) and can be copied here after it was checked.
# Run of 11.12.2026, graphemic workflow (scripts v17): without the Uruk2
# list, no merging of reading spans, graphemes from sign_graphemes.csv.
REFERENCE = {
    # Step 1 (without the Uruk2 list)
    "syllabary_rows": 19338,
    "matched_syllabary": 776,
    "left_for_osl": 458,
    "syllabary_osl_disagree": 18,
    "described_from_osl": 458,
    "osl_without_name": 20,
    "unicode_full": 1234,
    "unicode_with_reading": 1032,
    # Steps 3-4
    "catalogue_rows": 8515,
    "unicode_without_simple_row": 9,
    "rows_osl_v_added": 479,
    "compound_forms": 2413,
    "compound_attested": 1637,
    "osl_conflicts": 702,
    "same_name_form_rows": 16,
    # Step 4b
    "grapheme_table_names": 4518,
    "grapheme_table_not_parsed": 0,
    # Step 5.1
    "tablets_with_text": 15709,
    "token_rows": 2284702,
    "tokens_compound": 65076,
    "tokens_atomic": 2019938,
    "tokens_unresolved": 1142,
    "tokens_unreadable": 57637,
    # Step 5.2
    "grapheme_rows": 2085861,
    "graphemes_shallow": 2248568,
    "graphemes_deep": 2352192,
    "rows_without_code_point": 2,
    "rows_with_pua_code": 89,
    # Step 5.3 (13_assign_corpus.py; run of 29.12.2026, no decision of P17 yet)
    "corpus_school_tablets": 707,
    "corpus_unassigned_tablets": 450,
}

# the corpora of 13_assign_corpus.py
CORPORA = {"SCHOOL", "LEXICAL", "ADMIN", "LEGAL", "LETTER", "LIT", "SCHOLARLY",
           "ROYAL", "UNASSIGNED", "EXCLUDED"}

# readings that belong to the compounds |ZI&ZI.LAGAB| / |ZI&ZI.EŠ₂| and must
# never appear on a simple-sign row of the form |ZI&ZI| (regression of v13.1)
ZI_GUARD = {"numun₂", "gug₄", "šub₅"}

results = []


def check(step, what, expected, actual):
    """Store one check; equality decides PASS / DIFF (NEW: no reference yet)."""
    if expected is None:
        results.append((step, what, "-", actual, "NEW"))
        return
    results.append((step, what, expected, actual, "PASS" if expected == actual else "DIFF"))


def info(step, what, actual, status="INFO"):
    """Store a line that is reported but not compared."""
    results.append((step, what, "-", actual, status))


def iter_rows(path):
    """Yield the rows of a CSV one by one (no full load into memory)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        yield from csv.DictReader(f)


def count_rows(path):
    return sum(1 for _ in iter_rows(path))


def first_existing(*paths):
    for p in paths:
        if p.exists():
            return p
    return None


def check_step1():
    s1 = OUT / "step1"
    n_syll = n_uruk = 0
    for r in iter_rows(s1 / "Syllabary_CM.csv"):
        n_syll += 1
        n_uruk += r["source"] == "URUK2"
    check("1.1", "rows of Syllabary_CM.csv", REFERENCE["syllabary_rows"], n_syll)
    check("1.1", "rows of the Uruk2 list in Syllabary_CM.csv (must be 0)", 0, n_uruk)
    check("1.2", "signs matched to the syllabary",
          REFERENCE["matched_syllabary"], count_rows(s1 / "3_matched_signs_full.csv"))
    check("1.2", "signs left for OSL (Step 1.3)",
          REFERENCE["left_for_osl"], count_rows(s1 / "4_unmatched_for_review.csv"))
    check("1.2", "signs where syllabary and OSL disagree (review file)",
          REFERENCE["syllabary_osl_disagree"],
          count_rows(s1 / "step1_syllabary_osl_disagreements.csv"))
    n_rest = n_rest_noname = 0
    for r in iter_rows(s1 / "restUnicodeSigns.csv"):
        n_rest += 1
        n_rest_noname += not r["syllabarySign"]
    check("1.3", "signs described from OSL", REFERENCE["described_from_osl"], n_rest)
    check("1.3", "of them without a sign name in OSL", REFERENCE["osl_without_name"], n_rest_noname)
    n_full = n_read = 0
    for r in iter_rows(s1 / "7_unicodePhoneticVersion_full.csv"):
        n_full += 1
        n_read += bool(r["PhoneticsVersion"])
    check("1.4", "Unicode signs in the full list", REFERENCE["unicode_full"], n_full)
    check("1.4", "signs with at least one reading", REFERENCE["unicode_with_reading"], n_read)


def check_step2():
    new_path = OUT / "step2" / "diri_lexical_list.csv"
    partial = OUT / "step2" / "diri_lexical_list_PARTIAL.csv"
    ref_path = first_existing(STEP2_IN / "diri_lexical_list.csv", UA / "diri_lexical_list.csv")

    if partial.exists() and not new_path.exists():
        # Step 05 found fewer lines than the reference and refused to overwrite it
        results.append(("2", "Diri re-run INCOMPLETE (Oracc download partial): "
                             "see output/step2/diri_lexical_list_PARTIAL.csv",
                        count_rows(ref_path) if ref_path else "-",
                        count_rows(partial), "DIFF"))
        return
    if not new_path.exists():
        info("2", "Diri not re-run (Oracc JSON absent): existing file used", "-", "SKIP")
        return
    if ref_path is None:
        info("2", "Diri reference file not found in DataProfile/step2 or step1", "-", "SKIP")
        return

    new_diri = list(iter_rows(new_path))      # small file (about 4,000 rows)
    old_diri = list(iter_rows(ref_path))
    where = ref_path.parent.name
    check("2", f"Diri lines (same as {where}/diri_lexical_list.csv)", len(old_diri), len(new_diri))
    check("2", f"Diri texts (same as {where}/diri_lexical_list.csv)",
          len({r["p_number"] for r in old_diri}), len({r["p_number"] for r in new_diri}))
    # rows that differ in place: usually later corrections in the Oracc editions
    # (e.g. {d}KU3.GI -> {d}KU3-GI), not an error of the script
    n_changed = sum(a != b for a, b in zip(old_diri, new_diri))
    info("2", "Diri rows changed by a newer Oracc download (info)", n_changed,
         "INFO" if n_changed else "PASS")


def check_steps3_4():
    s4 = OUT / "step4"
    cat_path = s4 / "sign_catalogue_v13.csv"
    if not cat_path.exists():
        check("4", "sign_catalogue_v13.csv exists", True, False)
        return

    n_cat = n_added = n_same_name = 0
    atom = set()
    zi_leak = 0
    for r in iter_rows(cat_path):
        n_cat += 1
        n_added += bool(r.get("osl_v_added"))
        n_same_name += r.get("structural_hint") == "uid_via_same_name_sign"
        if r["typePhonetic_Version"] == "Single Sign Reading":
            atom.add(r["unicode_id"])
            if r.get("osl_form") == "|ZI&ZI|":
                values = {v.strip() for v in r["phonetic_version"].split("|")}
                zi_leak += bool(values & ZI_GUARD)
    uni = [r["unicode_id"] for r in iter_rows(UA / "1_unicodeSigns.csv")]

    check("4", "catalogue rows", REFERENCE["catalogue_rows"], n_cat)
    check("4", "Unicode signs without a simple-reading row",
          REFERENCE["unicode_without_simple_row"], sum(1 for u in uni if u not in atom))
    check("4", "rows with OSL @v values added", REFERENCE["rows_osl_v_added"], n_added)
    check("4", "forms with the code of a same-name @sign (P02)",
          REFERENCE["same_name_form_rows"], n_same_name)
    check("4", "|ZI&ZI| rows with readings of the parent compound (must be 0)", 0, zi_leak)

    n_comp = n_att = 0
    for r in iter_rows(s4 / "compound_form_reading_table_v13.csv"):
        n_comp += 1
        n_att += r["reading_status"] == "ATTESTED_DIRECT"
    check("3", "compound forms in table", REFERENCE["compound_forms"], n_comp)
    check("3", "compound forms with attested reading", REFERENCE["compound_attested"], n_att)
    check("4", "OSL / catalogue conflicts recorded", REFERENCE["osl_conflicts"],
          count_rows(s4 / "osl_reading_conflicts_v13.csv"))


def check_step4b():
    path = OUT / "step4" / "sign_graphemes.csv"
    if not path.exists():
        check("4b", "sign_graphemes.csv exists", True, False)
        return
    names = set()
    for r in iter_rows(OUT / "step4" / "sign_catalogue_v13.csv"):
        for col in ("sign_name", "osl_form", "compound_form"):
            if r.get(col, "").strip():
                names.add(r[col].strip())
    n = n_err = n_prof = 0
    table = set()
    for r in iter_rows(path):
        n += 1
        table.add(r["sign_name"])
        n_err += "parse_error" in r["log"]
        n_prof += r["decomposition_source"] == "PROFESSOR"
    check("4b", "sign names in sign_graphemes.csv", REFERENCE["grapheme_table_names"], n)
    check("4b", "names of the catalogue missing in the table (must be 0)", 0, len(names - table))
    check("4b", "names not parsed (proto-cuneiform names of OSL)",
          REFERENCE["grapheme_table_not_parsed"], n_err)
    info("4b", "names decided by the professor (P16)", n_prof)


def check_step5():
    s5 = OUT / "step5"
    tok_path, gr_path = s5 / "atf_tokens.csv", s5 / "grapheme.csv"
    if not (tok_path.exists() and gr_path.exists()):
        check("5", "atf_tokens.csv and grapheme.csv exist", True, False)
        return

    # Step 5.1: one pass over atf_tokens.csv
    n_tok, n_noref, n_only_x, kinds, tablets = 0, 0, 0, Counter(), set()
    for r in iter_rows(tok_path):
        n_tok += 1
        # a sequence of unreadable signs only (|X+X|) is not a row of grapheme.csv
        n_only_x += r["token_kind"] == "sequence" and \
            all(m.strip() == "X" for m in r["resolved_name"].split(" + "))
        kinds[r["token_kind"]] += 1
        tablets.add(r["p_number"])
        n_noref += not r.get("line_ref", "")
    check("5.1", "tablets with text (16,906 minus header-only)",
          REFERENCE["tablets_with_text"], len(tablets))
    check("5.1", "token rows", REFERENCE["token_rows"], n_tok)
    check("5.1", "compound tokens (one reading of a compound sign)",
          REFERENCE["tokens_compound"], kinds["compound"])
    check("5.1", "atomic tokens", REFERENCE["tokens_atomic"], kinds["atomic"])
    check("5.1", "unresolved tokens", REFERENCE["tokens_unresolved"], kinds["unresolved"])
    check("5.1", "unreadable x", REFERENCE["tokens_unreadable"], kinds["unreadable"])
    check("5.1", "tokens without line_ref (must be 0)", 0, n_noref)

    # Step 5.2: one pass over grapheme.csv (one row = one token)
    n_gr = n_sh = n_dp = n_nocode = n_notab = n_pua = 0
    expected_rows = kinds["atomic"] + kinds["compound"] + kinds["sequence"]
    n_empty = 0
    tokens_by_tablet = Counter()
    for r in iter_rows(gr_path):
        n_gr += 1
        tokens_by_tablet[r["artifact_id"]] += 1
        n_sh += int(r["n_shallow"])
        n_dp += int(r["n_deep"])
        n_nocode += not r["unicode_id"]
        n_notab += "NOT_IN_TABLE" in r["decomposition_source"]
        n_empty += r["n_shallow"] == "0"
        n_pua += "PUA" in r.get("code_type", "")
    check("5.2", "grapheme rows (tokens)", REFERENCE["grapheme_rows"], n_gr)
    check("5.2", "rows = atomic + compound + sequence tokens of 5.1 (without |X+X|)",
          expected_rows - n_only_x, n_gr)
    check("5.2", "rows without any grapheme (must be 0)", 0, n_empty)
    check("5.2", "graphemes, shallow level", REFERENCE["graphemes_shallow"], n_sh)
    check("5.2", "graphemes, deep level", REFERENCE["graphemes_deep"], n_dp)
    check("5.2", "rows whose sign is not in sign_graphemes.csv (must be 0)", 0, n_notab)
    check("5.2", "rows without a code point to display", REFERENCE["rows_without_code_point"],
          n_nocode)
    check("5.2", "rows displayed with a PUA code of the supervisor (pua_signs.csv)",
          REFERENCE["rows_with_pua_code"], n_pua)
    check_step5_3(tokens_by_tablet)


def check_step5_3(tokens_by_tablet):
    """tablet_corpus.csv of 13: one row per tablet of grapheme.csv."""
    path = OUT / "step5" / "tablet_corpus.csv"
    if not path.exists():
        check("5.3", "tablet_corpus.csv exists", True, False)
        return
    rows = list(iter_rows(path))
    ids = {r["artifact_id"] for r in rows}
    corpora = Counter(r["corpus"] for r in rows)
    wrong_tokens = sum(1 for r in rows
                       if int(r["n_tokens"] or 0) != tokens_by_tablet.get(r["artifact_id"], 0))
    check("5.3", "rows of tablet_corpus.csv = tablets of grapheme.csv",
          len(tokens_by_tablet), len(rows))
    check("5.3", "tablets of grapheme.csv without a corpus row (must be 0)",
          0, len(set(tokens_by_tablet) - ids))
    check("5.3", "rows with an unknown corpus (must be 0)",
          0, sum(v for k, v in corpora.items() if k not in CORPORA))
    check("5.3", "rows whose n_tokens differs from grapheme.csv (must be 0)", 0, wrong_tokens)
    check("5.3", "tablets of the corpus SCHOOL", REFERENCE["corpus_school_tablets"],
          corpora["SCHOOL"])
    check("5.3", "tablets without a corpus (UNASSIGNED)", REFERENCE["corpus_unassigned_tablets"],
          corpora["UNASSIGNED"])


def report():
    width = max(len(r[1]) for r in results)
    print(f"\n{'step':5} {'check':{width}}  {'expected':>9}  {'actual':>9}  result")
    print("-" * (width + 40))
    for step, what, exp, act, res in results:
        print(f"{step:5} {what:{width}}  {str(exp):>9}  {str(act):>9}  {res}")
    n_diff = sum(r[4] == "DIFF" for r in results)
    n_new = sum(r[4] == "NEW" for r in results)
    print("-" * (width + 40))
    print("ALL CHECKS PASSED" if not n_diff else f"{n_diff} check(s) differ: see DIFF rows above")
    if n_new:
        print(f"{n_new} value(s) without a reference (NEW): check them, then copy them "
              f"into REFERENCE")


def main():
    check_step1()
    check_step2()
    check_steps3_4()
    check_step4b()
    check_step5()
    report()


if __name__ == "__main__":
    main()
