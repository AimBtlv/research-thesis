#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 10_build_manual_check.py
Description: Workflow Stage 1, Step 6.0 (first half). Builds the files of the
             manual check: the cases the expert must decide, each with its
             counts in the Old Babylonian corpus (school / practical, sites,
             an example). The expert writes the answer in the column
             `decision` (and its value column); 11_apply_manual_check.py
             applies the answers before the next run of the parser.
             v2.0 (graphemic workflow): only the files about the IDENTITY of
             a sign and its graphemes are built:
               P02  name of a compound that is also a simple sign (log)
               P09  syllabary name without Unicode used in the corpus
               P10  one reading, two signs (OSL / catalogue): decides which
                    grapheme is counted
               P11  syllabary and OSL disagree about a Unicode sign
               P12  unresolved tokens
               P15  registered name with the code of another sign (log)
               P16  graphemes of every compound sign of the corpus on the
                    shallow and the deep level (new)
               P17  corpus of every group of tablets "first CDLI genre +
                    school flag" (from tablet_corpus.csv of 13; v2.1)
             The files about readings of compounds and their Unicode
             components (P01, P03-P08, P13, P14) are no longer built: in
             the graphemic workflow readings are only a lookup key and the
             graphemes come from the sign name (Step 4b), not from the
             Unicode components.
Author: Aima
Date: 2026-12-29
Version: 2.1 (P17: corpus assignment)
Usage: python3 10_build_manual_check.py
"""

import csv
import importlib.util
import json
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
DP = ROOT / "2-dataset" / "DataProfile"
OUT = HERE / "output"
CAT = OUT / "step4" / "sign_catalogue_v13.csv"
CTAB = OUT / "step4" / "compound_form_reading_table_v13.csv"
CONFL = OUT / "step4" / "osl_reading_conflicts_v13.csv"
DISAG = OUT / "step1" / "step1_syllabary_osl_disagreements.csv"
SYLL = OUT / "step1" / "Syllabary_CM.csv"
TOKENS = OUT / "step5" / "atf_tokens.csv"
GRAPH = OUT / "step5" / "grapheme.csv"
GRAPHEMES = OUT / "step4" / "sign_graphemes.csv"           # Step 4b (12)
TABLET_CORPUS = OUT / "step5" / "tablet_corpus.csv"         # Step 5.3 (13)
WARN = OUT / "step5" / "warnings.csv"
OSL = DP / "step1" / "6_osl.asl"
UNICODE = DP / "step1" / "1_unicodeSigns.csv"
DEST = OUT / "manual_check_v2"

MAIN_SITES = ("Nippur", "Ur", "Shaduppum", "Sippar-Yahrurum", "Mari", "Larsa")
CODE_RE = re.compile(r"^U\+[0-9A-F]{4,6}( \[unverified\])?$")
SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")


# ---------------------------------------------------------------- helpers
def load_module(name, file_name):
    """Load a pipeline script whose name starts with a digit."""
    spec = importlib.util.spec_from_file_location(name, HERE / file_name)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(name, rows, fields, prefix):
    DEST.mkdir(parents=True, exist_ok=True)
    for k, r in enumerate(rows, 1):
        r["check_id"] = f"{prefix}-{k:04d}"
    with open(DEST / name, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["check_id"] + fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    print(f"  {name}: {len(rows)} rows")
    return len(rows)


def is_code(v):
    return bool(CODE_RE.match(v.strip()))


def clean_lists(s):
    return "; ".join(re.sub(r"\s*\[.*?\]", "", x).strip() for x in s.split(";") if x.strip())


# ------------------------------------------------------------ corpus data
def tablet_meta():
    """artifact_id -> (is_school_text, provenance) from grapheme.csv."""
    meta = {}
    with open(GRAPH, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r["artifact_id"] not in meta:
                meta[r["artifact_id"]] = (r["is_school_text"], r["provenance"] or "(empty)")
    return meta


class Stats:
    """Corpus counts of one key: total, school, practical, sites, example."""
    __slots__ = ("n", "school", "pract", "sites", "example")

    def __init__(self):
        self.n = self.school = self.pract = 0
        self.sites = Counter()
        self.example = ""

    def add(self, p, line, meta):
        self.n += 1
        school, site = meta.get(p, ("", "(empty)"))
        if school == "1":
            self.school += 1
        else:
            self.pract += 1
        self.sites[site] += 1
        if not self.example:
            self.example = f"{p} {line}".strip()

    def cols(self):
        top = ", ".join(f"{s} {c}" for s, c in self.sites.most_common(4))
        return {"tokens_in_OB_corpus": self.n, "tokens_school": self.school,
                "tokens_practical": self.pract, "top_sites": top,
                "corpus_example": self.example}


EMPTY = Stats()


def token_stats(meta):
    """One pass over atf_tokens.csv."""
    by_name = defaultdict(Stats)          # resolved_name -> stats
    spans = defaultdict(Stats)            # (raw, compound) for multi-reading spans
    inferred = defaultdict(Stats)         # (raw, compound) for inferred matches
    unresolved = defaultdict(Stats)       # normalised raw token
    reading = defaultdict(Stats)          # normalised raw reading (atomic) -> stats
    reading_sign = defaultdict(Counter)   # normalised reading -> resolved names
    with open(TOKENS, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            p, line, kind = r["p_number"], r["line_num"], r["token_kind"]
            raw, res = r["raw_atf_token"], r["resolved_name"]
            if kind in ("atomic", "compound"):
                by_name[res].add(p, line, meta)
                key = raw.translate(SUB).lower()
                reading[key].add(p, line, meta)
                reading_sign[key][res] += 1
            if kind == "compound" and re.search(r"[-.]", raw):
                spans[(raw, res)].add(p, line, meta)
            if r["confidence"] == "inferred":
                inferred[(raw, res)].add(p, line, meta)
            if kind == "unresolved":
                unresolved[raw.translate(SUB).lower()].add(p, line, meta)
    return by_name, spans, inferred, unresolved, reading, reading_sign


# ------------------------------------------------------------------ main
def main():
    for p in (CAT, CTAB, TOKENS, GRAPH, OSL, UNICODE, SYLL, GRAPHEMES):
        if not p.exists():
            sys.exit(f"[ERROR] missing input: {p}\n        run 00_run_pipeline.py first")

    m06 = load_module("p06", "06_build_sign_catalogue_v13.py")

    print("[1] osl.asl, catalogue, compound table")
    unicode_ref = m06.load_unicode_reference(UNICODE)
    _, entity_v = m06.parse_osl(OSL, unicode_ref)        # fills FORM_INDEX, ALL_V_VALUES
    cat = read_csv(CAT)
    ctab = read_csv(CTAB)
    uid_name = {}
    for r in cat:
        if r["typePhonetic_Version"] == "Single Sign Reading" and r["unicode_id"]:
            uid_name.setdefault(r["unicode_id"].replace(" [unverified]", ""),
                                r.get("osl_form") or r["sign_name"])

    # compound entities of the catalogue: (sign_name, osl_form, compound_form) -> rows
    entities = defaultdict(list)
    for r in cat:
        if r["sign_structure"] == "compound" and r["compound_form"]:
            entities[(r["sign_name"], r["osl_form"], r["compound_form"])].append(r)
    first = {}
    for key in entities:
        first.setdefault(key[2], key)

    def comp_cols(rows):
        rows = sorted(rows, key=lambda r: int(r["component_position"] or 0))
        uids = [r["unicode_id"] for r in rows]
        return {"components_names": " + ".join(uid_name.get(u.replace(" [unverified]", ""), "?")
                                               for u in uids),
                "components_unicode": "; ".join(uids),
                "glyph": rows[0]["compound_grapheme"] if rows else "",
                "sign_lists": clean_lists(rows[0]["signList_analogue"]) if rows else ""}

    def method(cf):
        return "@useq" if entity_v.get(cf, {}).get("useq") else "name split (× / &)"

    def parent(key):
        return key[0] if key[1] else ""

    print("[2] corpus counts (atf_tokens.csv, grapheme.csv)")
    meta = tablet_meta()
    by_name, spans, inferred, unresolved, reading, reading_sign = token_stats(meta)
    summary = {}

    # P02 name = compound and simple sign (auto-fixed in 06 v13.1) -------
    rows = []
    for r in cat:
        if r["structural_hint"] == "uid_via_same_name_sign":
            # the old split of the name at its operators (what 06 v13 stored)
            old = " + ".join(p for p in re.split(r"[×&%.]", r["osl_form"].strip("|")) if p)
            rows.append({"osl_form": r["osl_form"], "parent_sign": r["sign_name"],
                         "status": "auto-fixed (06 v13.2)", "old_components": old,
                         "new_unicode_id": r["unicode_id"],
                         "new_glyph": r["sign_grapheme"],
                         **by_name.get(r["osl_form"], EMPTY).cols()})
    if not rows:   # catalogue built by 06 v13: list the cases the fix will change
        registered = {r["sign_name"]: r["unicode_id"] for r in cat
                      if r["sign_source"] == "OSL" and not r["osl_form"] and r["unicode_id"]
                      and r["sign_structure"] in ("atomic", "atomic_with_decompositions")}
        for key, crow in entities.items():
            cf = key[2]
            if key[1] == cf and key[0] != cf and cf in registered:
                rows.append({"osl_form": cf, "parent_sign": key[0],
                             "status": "to be fixed by 06 v13.1",
                             "old_components": comp_cols(crow)["components_names"],
                             "new_unicode_id": registered[cf],
                             **by_name.get(cf, EMPTY).cols()})
    summary["P02"] = write_csv("P02_name_compound_and_simple.csv", rows,
        ["osl_form", "parent_sign", "status", "old_components", "new_unicode_id", "new_glyph",
         "tokens_in_OB_corpus", "tokens_school", "tokens_practical", "top_sites",
         "corpus_example", "decision", "comment"], "P02")
    p02_forms = {r["osl_form"] for r in rows}

    # P09 syllabary-only names without Unicode used in the corpus --------
    # value -> OSL entries, read line by line from osl.asl, so that a @v that
    # stands after a @form line is also found (sipa of |PA.LU|)
    value_owner = defaultdict(set)
    current = None
    with open(OSL, encoding="utf-8") as fh:
        for line in fh:
            mm = re.match(r"^@(sign|form)([+-]?)[ \t]+(\S+)", line)
            if mm:
                current = None if mm.group(2) == "-" else mm.group(3)
                continue
            if line.startswith("@end sign"):
                current = None
                continue
            mm = re.match(r"^@v[ \t]+(\S+)\s*$", line)
            if mm and current and not mm.group(1).startswith("%"):
                value_owner[mm.group(1).rstrip("?").translate(SUB).lower()].add(current)
    norm_osl = {m06.normalize_name(n).upper(): n for n in entity_v}
    no_code = {}
    for r in cat:
        if r["typePhonetic_Version"] == "Single Sign Reading" and not r["unicode_id"]:
            no_code.setdefault(r["sign_name"], r)
    rows = []
    for name, r in no_code.items():
        st = by_name.get(name)
        if not st or not st.n:
            continue
        sugg = []
        if name.translate(SUB).upper() in norm_osl:
            sugg.append(f"same name in OSL: {norm_osl[name.translate(SUB).upper()]}")
        readings_used = Counter()
        for key, c in reading_sign.items():
            if name in c:
                readings_used[key] += c[name]
        # OSL entries that have the NAME or one of the READINGS as a value
        own = set(value_owner.get(name.translate(SUB).lower(), set()))
        for key in readings_used:
            own |= value_owner.get(key, set())
        if own:
            sugg.append("OSL value of: " + "; ".join(sorted(own)[:4]))
        rows.append({"sign_name": name, "sign_source": r["sign_source"],
                     "readings_in_corpus": ", ".join(f"{k} {v}" for k, v in readings_used.most_common(4)),
                     "osl_suggestion": " / ".join(sugg), **st.cols()})
    rows.sort(key=lambda r: -r["tokens_in_OB_corpus"])
    summary["P09"] = write_csv("P09_syllabary_name_without_unicode.csv", rows,
        ["sign_name", "sign_source", "readings_in_corpus", "osl_suggestion",
         "tokens_in_OB_corpus", "tokens_school", "tokens_practical", "top_sites",
         "corpus_example", "decision", "osl_sign", "comment"], "P09")

    # P10 OSL / catalogue reading conflicts ------------------------------
    # relation of the two signs in osl.asl: is the OSL sign only a @form
    # (variant) of the catalogue sign, or are they really different signs?
    form_parent = defaultdict(set)
    current = None
    with open(OSL, encoding="utf-8") as fh:
        for line in fh:
            mm = re.match(r"^@(sign|form)([+-]?)[ \t]+(\S+)", line)
            if not mm:
                continue
            if mm.group(1) == "sign":
                current = None if mm.group(2) == "-" else mm.group(3)
            elif current and mm.group(2) != "-":
                form_parent[mm.group(3)].add(current)

    def relation(osl_sign, cat_sign):
        if cat_sign in form_parent.get(osl_sign, set()):
            return "OSL sign is a @form of the catalogue sign"
        if osl_sign in form_parent.get(cat_sign, set()):
            return "catalogue sign is a @form of the OSL sign"
        if form_parent.get(osl_sign, set()) & form_parent.get(cat_sign, set()):
            return "both are @forms of one sign"
        return "different signs"

    rows = []
    if CONFL.exists():
        for r in read_csv(CONFL):
            key = r["reading"].translate(SUB).lower()
            st = reading.get(key, EMPTY)
            used = reading_sign.get(key, Counter())
            rows.append({**r, "relation": relation(r["osl_sign"], r["catalogue_sign"]),
                         "osl_sign_is_form_of": "; ".join(sorted(form_parent.get(r["osl_sign"], set()))),
                         "parser_resolves_to": ", ".join(f"{n} {c}" for n, c in used.most_common(3)),
                         **st.cols()})
    # real conflicts (different signs) first, then by frequency
    rows.sort(key=lambda r: (r["relation"] != "different signs", -r["tokens_in_OB_corpus"], r["reading"]))
    summary["P10"] = write_csv("P10_osl_reading_conflicts.csv", rows,
        ["reading", "osl_sign", "catalogue_sign", "relation", "osl_sign_is_form_of",
         "parser_resolves_to", "tokens_in_OB_corpus",
         "tokens_school", "tokens_practical", "top_sites", "corpus_example",
         "decision", "comment"], "P10")

    # P11 syllabary / OSL disagreements of Step 1.2 ----------------------
    rows = []
    if DISAG.exists():
        for r in read_csv(DISAG):
            st = Stats()
            for nm in r["osl_sign"].split(" / "):
                s2 = by_name.get(nm.strip())
                if s2:
                    st.n += s2.n; st.school += s2.school; st.pract += s2.pract
                    st.sites.update(s2.sites); st.example = st.example or s2.example
            rows.append({**r, "step1_decision": r.pop("decision"), **st.cols()})
    summary["P11"] = write_csv("P11_syllabary_osl_disagreements.csv", rows,
        ["unicode_id", "sign_grapheme", "unicodeTrLit", "syllabary_sign", "osl_sign",
         "step1_decision", "tokens_in_OB_corpus", "tokens_school", "tokens_practical",
         "top_sites", "corpus_example", "decision", "comment"], "P11")

    # P12 unresolved tokens ----------------------------------------------
    def kind_guess(t):
        """Rough first sorting for the expert (not a decision)."""
        if re.fullmatch(r"[^()]+\((?:[^()]+)\)", t):
            return "QUALIFIER reading(SIGN)"
        if re.search(r"[{}()<>\[\]…%]", t) or t in ("|", "x|", "|x"):
            return "MARKUP or broken bracket"
        if re.match(r"^(rec|lak|zatu|bau|elles|abzl|mzl|kwu)\d", t):
            return "SIGN-LIST NUMBER"
        if re.search(r"[a-zšŋ]x(\(|$)", t) or "|" in t:
            return "x-INDEX or SIGN NAME"
        return "READING"

    rows = [{"normalized_token": k, "kind_guess": kind_guess(k), **st.cols()}
            for k, st in unresolved.items()]
    rows.sort(key=lambda r: -r["tokens_in_OB_corpus"])
    summary["P12"] = write_csv("P12_unresolved_tokens.csv", rows,
        ["normalized_token", "kind_guess", "tokens_in_OB_corpus", "tokens_school", "tokens_practical",
         "top_sites", "corpus_example", "decision", "sign_or_reading", "comment"], "P12")

    # P15 registered name took the code of a @form row of another sign ---
    registered = {r["sign_name"] for r in cat if not r.get("osl_form")}
    old_first, own = {}, {}
    for r in cat:
        if r["typePhonetic_Version"] != "Single Sign Reading":
            continue
        f = r.get("osl_form", "")
        name = f if f and f in registered else r["sign_name"]
        old_first.setdefault(name, r)
        if not f:
            own.setdefault(r["sign_name"], r)
    rows = []
    for name, r_old in old_first.items():
        r_own = own.get(name)
        if not r_own or not r_own["unicode_id"] or r_old["unicode_id"] == r_own["unicode_id"]:
            continue
        rows.append({"sign_name": name, "old_unicode_id": r_old["unicode_id"],
                     "old_glyph": r_old["sign_grapheme"],
                     "old_taken_from": f"{r_old['sign_name']} / @form {r_old['osl_form']}",
                     "new_unicode_id": r_own["unicode_id"], "new_glyph": r_own["sign_grapheme"],
                     "status": "auto-fixed (08 v14.5)", **by_name.get(name, EMPTY).cols()})
    rows.sort(key=lambda r: -r["tokens_in_OB_corpus"])
    summary["P15"] = write_csv("P15_wrong_code_of_registered_name.csv", rows,
        ["sign_name", "old_unicode_id", "old_glyph", "old_taken_from", "new_unicode_id",
         "new_glyph", "status", "tokens_in_OB_corpus", "tokens_school", "tokens_practical",
         "top_sites", "corpus_example", "decision", "comment"], "P15")

    # P16 graphemes of the compound signs of the corpus (Step 4b) --------
    # every sign name used in the corpus whose graphemes the expert should
    # see: a compound (more than one grapheme on one of the levels) or a
    # name changed by the rules (modifier removed, number sign, placeholder,
    # modifier on a bracketed group, '+' inside '×', name not parsed)
    rows = []
    for g in read_csv(GRAPHEMES):
        st = by_name.get(g["sign_name"])
        if not st or not st.n:
            continue
        if g["n_shallow"] == "1" and g["n_deep"] == "1" and not g["log"]:
            continue
        rows.append({"sign_name": g["sign_name"], "grapheme_name": g["grapheme_name"],
                     "shallow": g["shallow"], "deep": g["deep"],
                     "levels_differ": g["levels_differ"], "log": g["log"],
                     "decomposition_source": g["decomposition_source"], **st.cols()})
    rows.sort(key=lambda r: (-r["tokens_in_OB_corpus"], r["sign_name"]))
    summary["P16"] = write_csv("P16_grapheme_decomposition.csv", rows,
        ["sign_name", "grapheme_name", "shallow", "deep", "levels_differ", "log",
         "decomposition_source", "tokens_in_OB_corpus", "tokens_school", "tokens_practical",
         "top_sites", "corpus_example", "decision", "correct_shallow", "correct_deep",
         "comment"], "P16")

    # P17 corpus of the groups of tablets (Step 5.3) ---------------------
    summary["P17"] = build_p17()

    with open(DEST / "summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1)
    print(f"[3] done -> {DEST}")


# questions of the rule of 13 that only the expert can answer
P17_QUESTIONS = [
    (lambda g, f, c: c == "UNASSIGNED" and g.lower().startswith(
        ("official", "royal", "votive", "seals")),
     "royal or votive text: no corpus of the thesis. ROYAL, EXCLUDED or another corpus?"),
    (lambda g, f, c: c == "UNASSIGNED" and g == "(empty)",
     "no genre and no school flag: UNASSIGNED / EXCLUDED, or single tablets in "
     "professor_corpus_tablets.csv?"),
    (lambda g, f, c: c == "UNASSIGNED",
     "no rule fits: which corpus?"),
    (lambda g, f, c: c == "LETTER" and "literary" in g.lower(),
     "'letter' is checked before 'literary': LETTER or LIT?"),
    (lambda g, f, c: c == "LEXICAL" and f == "0",
     "lexical list without the CDLI school flag: LEXICAL or SCHOOL?"),
]


def build_p17():
    """One row per group 'first CDLI genre + school flag' of tablet_corpus.csv.
    The expert confirms the corpus (OK) or gives another one (CHANGE + corpus);
    11 writes the decisions to professor_corpus_rules.csv, 13 applies them."""
    if not TABLET_CORPUS.exists():
        print("  P17: tablet_corpus.csv missing (run 13_assign_corpus.py): not built")
        return 0
    groups = defaultdict(lambda: {"tablets": 0, "tokens": 0, "corpus": Counter(),
                                  "rule": Counter(), "sites": Counter(), "examples": []})
    for r in read_csv(TABLET_CORPUS):
        g = groups[(r["genre_first"], r["is_school_text"] or "0")]
        g["tablets"] += 1
        g["tokens"] += int(r["n_tokens"] or 0)
        g["corpus"][r["corpus"]] += 1
        g["rule"][r["rule"]] += 1
        g["sites"][r["provenance"] or "(empty)"] += 1
        if len(g["examples"]) < 3:
            g["examples"].append(r["artifact_id"])
    rows = []
    for (genre, flag), g in groups.items():
        corpus = g["corpus"].most_common(1)[0][0]
        question = next((q for test, q in P17_QUESTIONS if test(genre, flag, corpus)), "")
        rows.append({"genre_first": genre, "is_school_text": flag,
                     "tablets": g["tablets"], "tokens": g["tokens"],
                     "current_corpus": ", ".join(f"{k} {v}" for k, v in g["corpus"].most_common()),
                     "rule": ", ".join(f"{k} {v}" for k, v in g["rule"].most_common()),
                     "top_sites": ", ".join(f"{s} {c}" for s, c in g["sites"].most_common(4)),
                     "example_tablets": " ".join(g["examples"]), "question": question})
    rows.sort(key=lambda r: (r["question"] == "", -r["tablets"], r["genre_first"]))
    return write_csv("P17_corpus_assignment.csv", rows,
        ["genre_first", "is_school_text", "tablets", "tokens", "current_corpus", "rule",
         "top_sites", "example_tablets", "question", "decision", "corpus", "comment"], "P17")


def operator(cf):
    inner = cf.strip("|")
    ops = {o for o in ".×&+" if o in inner}
    if not ops:
        return "other"
    if len(ops) > 1:
        return "mixed"
    return ops.pop()


if __name__ == "__main__":
    main()
