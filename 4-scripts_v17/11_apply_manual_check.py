#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 11_apply_manual_check.py
Description: Workflow Stage 1, Step 6.0 (second half): applies the expert
             decisions of the manual check to the data. Runs after 06
             (catalogue) and before 12 (graphemes of the catalogue) and 07
             (parser), so that the parser and grapheme.csv use the
             corrected data.

             1. COLLECT  Reads the filled files of script 10 (column
                         `decision` and its value columns), checks every
                         answer against the allowed values of the file and
                         stores the valid answers in a permanent register:
                         2-dataset/DataProfile/step6/professor_decisions.csv.
                         The register is keyed by the case itself (sign name,
                         reading ...), not by check_id, so the decisions
                         survive a new run of script 10.
             2. APPLY    Applies the register:
                         - a syllabary name linked to an OSL sign (P09);
                         - a reading moved to the OSL sign (P10);
                         - a new reading of a sign (P12);
                         - the graphemes of a sign on the shallow and / or
                           the deep level (P16): written to
                           output/step6/professor_grapheme_rules.csv, which
                           12_build_sign_graphemes.py reads;
                         - the corpus of a group of tablets "first CDLI
                           genre + school flag" (P17): written to
                           output/step6/professor_corpus_rules.csv, which
                           13_assign_corpus.py reads.
                         Every changed catalogue row keeps the check_id of
                         its decision.
             3. REPORT   Writes what was applied, what was only recorded
                         (confirmations) and what needs a manual change.

             Decisions of the earlier files about readings of compounds and
             Unicode components (P01, P03-P08, P13, P14) stay in the
             register, but are not applied: the graphemic workflow does not
             use them (status "obsolete").
             Without P files and without a register the script only says so
             and ends without error (first run of the pipeline).
             The script can be run any number of times: the untouched output
             of 06 is kept as *_auto.csv and every run starts from it.
Author: Aima
Date: 2026-12-29
Version: 2.1 (P17: corpus of a group of tablets)
Usage: python3 11_apply_manual_check.py [folder_with_P_files]
       default folder: 2-dataset/manual_check_v2_package/manual_check_v2/,
       else output/manual_check_v2/
"""

import csv
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

# CONFIGURATION
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]
DP = ROOT / "2-dataset" / "DataProfile"
OUT = HERE / "output"
CAT = OUT / "step4" / "sign_catalogue_v13.csv"
CTAB = OUT / "step4" / "compound_form_reading_table_v13.csv"
CAT_AUTO = OUT / "step4" / "sign_catalogue_v13_auto.csv"
CTAB_AUTO = OUT / "step4" / "compound_form_reading_table_v13_auto.csv"
REGISTER = DP / "step6" / "professor_decisions.csv"
STEP6 = OUT / "step6"
GRAPHEME_RULES = STEP6 / "professor_grapheme_rules.csv"     # read by 12
CORPUS_RULES = STEP6 / "professor_corpus_rules.csv"         # read by 13
CORPUS_RULE_FIELDS = ["genre_first", "is_school_text", "corpus", "check_id"]
# the corpora of 13_assign_corpus.py
CORPORA = {"SCHOOL", "LEXICAL", "ADMIN", "LEGAL", "LETTER", "LIT", "SCHOLARLY",
           "ROYAL", "UNASSIGNED", "EXCLUDED"}
APPLIED = STEP6 / "manual_check_applied.csv"
REPORT = STEP6 / "manual_check_report.md"
P_FOLDERS = [ROOT / "2-dataset" / "manual_check_v2_package" / "manual_check_v2",
             OUT / "manual_check_v2"]

SOURCE = "PROFESSOR"
CODE_RE = re.compile(r"^U\+[0-9A-F]{4,6}$")
SUB = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₓ", "0123456789x")
REG_FIELDS = ["file", "key", "check_id", "decision", "value", "source", "comment",
              "first_seen", "last_updated"]

# ---------------------------------------------------------------- the files
# For every file: the columns that identify the case (key), the column with
# the expert's value, and the allowed decisions grouped by what happens:
#   apply   = changes the data (an action below)
#   record  = confirmation or statement: stored, nothing to change
#   manual  = needs a person to change the code or to decide again
SPEC = {
    "P02": {"file": "P02_name_compound_and_simple.csv", "key": ["osl_form", "parent_sign"],
            "value": None,
            "apply": set(), "record": {"CONFIRM"}, "manual": {"REJECT", "UNSURE"},
            "needs_value": set()},
    "P09": {"file": "P09_syllabary_name_without_unicode.csv", "key": ["sign_name"],
            "value": "osl_sign",
            "apply": {"LINK_TO_OSL"}, "record": {"KEEP_AS_NAME", "NOT_A_SIGN"},
            "manual": {"UNSURE"}, "needs_value": {"LINK_TO_OSL"}},
    "P10": {"file": "P10_osl_reading_conflicts.csv", "key": ["reading", "osl_sign", "catalogue_sign"],
            "value": None,
            "apply": {"USE_OSL"}, "record": {"KEEP_CATALOGUE", "NORMALISATION"},
            "manual": {"UNSURE"}, "needs_value": set()},
    "P11": {"file": "P11_syllabary_osl_disagreements.csv", "key": ["unicode_id"], "value": None,
            "apply": set(), "record": {"CONFIRM_OSL"},
            "manual": {"USE_SYLLABARY", "UNSURE"}, "needs_value": set()},
    "P12": {"file": "P12_unresolved_tokens.csv", "key": ["normalized_token"],
            "value": "sign_or_reading",
            "apply": {"NEW_READING"},
            "record": {"EDITORIAL_MARKUP", "BROKEN", "KEEP_UNRESOLVED"},
            "manual": {"PARSER_RULE", "UNSURE"}, "needs_value": {"NEW_READING"}},
    "P15": {"file": "P15_wrong_code_of_registered_name.csv", "key": ["sign_name"], "value": None,
            "apply": set(), "record": {"CONFIRM"}, "manual": {"UNSURE"}, "needs_value": set()},
    # P16: two value columns, stored as 'shallow || deep' (one may be empty)
    "P16": {"file": "P16_grapheme_decomposition.csv", "key": ["sign_name"],
            "value": ["correct_shallow", "correct_deep"],
            "apply": {"CORRECT"}, "record": {"OK"},
            "manual": {"UNSURE"}, "needs_value": {"CORRECT"}},
    # P17: the corpus of a group "first CDLI genre + school flag" (13)
    "P17": {"file": "P17_corpus_assignment.csv", "key": ["genre_first", "is_school_text"],
            "value": "corpus",
            "apply": {"CHANGE"}, "record": {"OK"},
            "manual": {"UNSURE"}, "needs_value": {"CHANGE"}},
}
# files of the reading workflow (scripts 10 v1.x): kept in the register,
# not applied any more
OBSOLETE = {"P01", "P03", "P04", "P05", "P06", "P07", "P08", "P13", "P14"}


def make_key(prefix: str, row: dict) -> str:
    """Stable identity of a case: the key columns joined by ' || '."""
    return " || ".join(row.get(c, "").strip() for c in SPEC[prefix]["key"])


# ---------------------------------------------------------------- helpers
def read_csv(path):
    with open(path, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        return list(reader), list(reader.fieldnames or [])


def write_csv(path, rows, fields):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def name_key(s: str) -> str:
    """Comparable key of a sign name: no pipes or spaces, ASCII indices,
    × written as x, lower case (AB₂ = ab2, |GA₂×AN| = ga2xan)."""
    s = s.strip().strip("|").translate(SUB).replace("×", "x").replace(" ", "")
    return s.lower()


def reading_key(s: str) -> str:
    return s.strip().translate(SUB).lower()


def add_reading(field: str, reading: str) -> str:
    vals = [v.strip() for v in field.split("|") if v.strip()]
    if reading_key(reading) not in {reading_key(v) for v in vals}:
        vals.append(reading)
    return "|".join(vals)


def remove_reading(field: str, reading: str) -> str:
    return "|".join(v.strip() for v in field.split("|")
                    if v.strip() and reading_key(v) != reading_key(reading))


# ---------------------------------------------------------------- 1 COLLECT
def read_value(spec, row) -> str:
    """The value of an answer: one column, or several joined by ' || '
    (P16: 'correct_shallow || correct_deep'); '' if all are empty."""
    cols = spec["value"]
    if not cols:
        return ""
    if isinstance(cols, str):
        return row.get(cols, "").strip()
    parts = [row.get(c, "").strip() for c in cols]
    return " || ".join(parts) if any(parts) else ""


def value_label(spec) -> str:
    cols = spec["value"]
    return cols if isinstance(cols, str) else " / ".join(cols or [])

def find_p_folder(arg):
    """Folder with the filled P files, or None (first run: no answers yet)."""
    if arg:
        return Path(arg)
    for p in P_FOLDERS:
        if p.exists() and any(p.glob("P[0-9][0-9]_*.csv")):
            return p
    return None


def collect(folder):
    """Valid answers of the P files and the list of invalid ones."""
    answers, invalid = [], []
    if folder is None:
        return answers, invalid
    for prefix, spec in SPEC.items():
        path = folder / spec["file"]
        if not path.exists():
            continue
        rows, _ = read_csv(path)
        allowed = spec["apply"] | spec["record"] | spec["manual"]
        for r in rows:
            dec = r.get("decision", "").strip()
            # P11 of script 10 v1.2 and older: the column `decision` was
            # pre-filled with the action of Step 1.2; that is not an answer
            if prefix == "P11" and dec == r.get("step1_decision", "").strip():
                dec = ""
            if not dec:
                continue
            dec_u = dec.upper().replace(" ", "_")
            value = read_value(spec, r)
            ans = {"file": prefix, "key": make_key(prefix, r), "check_id": r.get("check_id", ""),
                   "decision": dec_u, "value": value,
                   "source": r.get(spec.get("source", ""), "").strip() if spec.get("source") else "",
                   "comment": r.get("comment", "").strip()}
            if dec_u not in allowed:
                invalid.append({**ans, "problem": f"unknown decision (allowed: {', '.join(sorted(allowed))})"})
            elif dec_u in spec["needs_value"] and not value:
                invalid.append({**ans, "problem": f"`{value_label(spec)}` is empty"})
            else:
                answers.append(ans)
    return answers, invalid


def update_register(answers):
    """Merge the new answers into the permanent register (newest wins)."""
    reg = {}
    if REGISTER.exists():
        for r in read_csv(REGISTER)[0]:
            reg[(r["file"], r["key"])] = r
    today = date.today().isoformat()
    n_new = n_changed = 0
    for a in answers:
        k = (a["file"], a["key"])
        old = reg.get(k)
        if old is None:
            reg[k] = {**a, "first_seen": today, "last_updated": today}
            n_new += 1
        elif any(old.get(f, "") != a[f] for f in ("decision", "value", "source", "comment")):
            reg[k] = {**old, **a, "last_updated": today}
            n_changed += 1
    write_csv(REGISTER, sorted(reg.values(), key=lambda r: (r["file"], r["key"])), REG_FIELDS)
    return list(reg.values()), n_new, n_changed


# ---------------------------------------------------------------- 2 APPLY
class Catalogue:
    """The two tables of Step 3-4, loaded once and changed in memory."""

    def __init__(self):
        self.rows, self.fields = read_csv(CAT)
        self.ctab, self.ctab_fields = read_csv(CTAB)
        for f in ("professor_check_id", "professor_decision"):
            if f not in self.fields:
                self.fields.append(f)
        self.ctab_by_form = {r["compound_form"]: r for r in self.ctab}
        self._index_signs()

    def _index_signs(self):
        """name key -> (canonical name, code, glyph) for signs with a real code:
        the sign's own row first, then @form rows."""
        self.sign_index = {}
        for prio in (0, 1):
            for r in self.rows:
                if r["component_position"] or not CODE_RE.match(r["unicode_id"].strip()):
                    continue
                name = r["sign_name"] if prio == 0 else r.get("osl_form", "")
                if not name or (prio == 0 and r.get("osl_form")):
                    continue
                self.sign_index.setdefault(name_key(name), (name, r["unicode_id"], r["sign_grapheme"]))

    def mark(self, row, ans):
        ids = [x for x in row.get("professor_check_id", "").split(";") if x]
        if ans["check_id"] not in ids:
            ids.append(ans["check_id"])
        row["professor_check_id"] = ";".join(ids)
        row["professor_decision"] = ans["decision"]

    def own_rows(self, sign_name):
        """Simple rows of a sign under its own name (no @form)."""
        return [r for r in self.rows if r["sign_name"] == sign_name and not r.get("osl_form")
                and not r["component_position"]]

    # --- reading of a simple sign (P10, P12) ---
    def add_simple_reading(self, sign, reading, ans):
        rows = [r for r in self.own_rows(sign) if r["typePhonetic_Version"] == "Single Sign Reading"]
        if not rows:
            hit = self.sign_index.get(name_key(sign))
            rows = [r for r in self.own_rows(hit[0])] if hit else []
        if not rows:
            return f"no simple row of {sign} in the catalogue"
        for r in rows:
            r["phonetic_version"] = add_reading(r.get("phonetic_version", ""), reading)
            self.mark(r, ans)
        return ""

    def move_reading(self, reading, from_sign, to_sign, ans):
        moved = False
        for r in self.rows:
            name = r.get("osl_form") or r["sign_name"]
            if name == from_sign and r["typePhonetic_Version"] == "Single Sign Reading":
                before = r["phonetic_version"]
                r["phonetic_version"] = remove_reading(before, reading)
                if r["phonetic_version"] != before:
                    moved = True
                    self.mark(r, ans)
        msg = self.add_simple_reading(to_sign, reading, ans)
        if msg:
            return msg
        return "" if moved else f"note: {reading} was not a reading of {from_sign}; only added to {to_sign}"

    # --- syllabary name -> OSL sign (P09) ---
    def link_name(self, name, osl_sign, ans):
        rows = [r for r in self.rows if r["sign_name"] == name and not r["component_position"]]
        if not rows:
            return f"{name} not in the catalogue"
        is_compound = any(r["compound_form"] == osl_sign and r["component_position"] for r in self.rows)
        hit = self.sign_index.get(name_key(osl_sign))
        if not is_compound and not hit:
            return f"{osl_sign} is neither a compound nor a sign with a code in the catalogue"
        for r in rows:
            r["structural_hint"] = "professor_link"
            if is_compound:
                r["compound_form"] = osl_sign
                r["typePhonetic_Version"] = "Syllabary Name Of OSL Compound"
            else:
                r["unicode_id"], r["sign_grapheme"] = hit[1], hit[2]
            self.mark(r, ans)
        return ""

    def save(self):
        write_csv(CAT, self.rows, self.fields)
        write_csv(CTAB, self.ctab, self.ctab_fields)


def apply(register):
    # start from the untouched output of 06 (every run gives the same result)
    _, fields = read_csv(CAT)
    if "professor_check_id" in fields and CAT_AUTO.exists():
        shutil.copy(CAT_AUTO, CAT)
        shutil.copy(CTAB_AUTO, CTAB)
    else:
        shutil.copy(CAT, CAT_AUTO)
        shutil.copy(CTAB, CTAB_AUTO)
    cat = Catalogue()
    grapheme_rules, corpus_rules, log = [], [], []

    for a in sorted(register, key=lambda r: (r["file"], r["check_id"])):
        msg, status = "", "applied"
        if a["file"] in OBSOLETE or a["file"] not in SPEC:
            log.append({**a, "status": "obsolete",
                        "action": "decision of the reading workflow: not used", "message": ""})
            continue
        spec = SPEC[a["file"]]
        dec, key_parts = a["decision"], a["key"].split(" || ")
        if dec in spec["record"]:
            status, action = "recorded", "nothing to change"
        elif dec in spec["manual"]:
            status, action = "manual", "needs a decision or a change of the code by hand"
        elif a["file"] == "P09":
            action = f"{key_parts[0]} -> {a['value']}"
            msg = cat.link_name(key_parts[0], a["value"], a)
        elif a["file"] == "P10":
            reading, osl_sign, cat_sign = key_parts
            action = f"reading {reading}: {cat_sign} -> {osl_sign}"
            msg = cat.move_reading(reading, cat_sign, osl_sign, a)
        elif a["file"] == "P12":
            # value 'SIGN' or 'reading = SIGN'
            reading, sep, sign = a["value"].rpartition("=")
            reading = reading.strip() if sep else key_parts[0]
            sign = sign.strip()
            action = f"reading {reading} of {sign}"
            msg = cat.add_simple_reading(sign, reading, a)
        elif a["file"] == "P16":
            shallow, _, deep = a["value"].partition(" || ")
            action = (f"graphemes of {key_parts[0]}: shallow [{shallow or 'automatic'}], "
                      f"deep [{deep or 'automatic'}]")
            grapheme_rules.append({"sign_name": key_parts[0], "shallow": shallow.strip(),
                                   "deep": deep.strip(), "check_id": a["check_id"]})
        elif a["file"] == "P17":
            corpus = a["value"].strip().upper()
            action = f"tablets of {key_parts[0]} (school flag {key_parts[1]}) -> {corpus}"
            if corpus not in CORPORA:
                msg = f"unknown corpus {corpus} (allowed: {', '.join(sorted(CORPORA))})"
            else:
                corpus_rules.append({"genre_first": key_parts[0], "is_school_text": key_parts[1],
                                     "corpus": corpus, "check_id": a["check_id"]})
        else:
            status, action = "manual", "no automatic action for this decision"
        if msg and not msg.startswith("note:"):
            status = "not applied"
        log.append({**a, "status": status, "action": action, "message": msg})

    cat.save()
    write_csv(GRAPHEME_RULES, grapheme_rules, ["sign_name", "shallow", "deep", "check_id"])
    write_csv(CORPUS_RULES, corpus_rules, CORPUS_RULE_FIELDS)
    return log


# ---------------------------------------------------------------- 3 REPORT
def report(folder, invalid, log, n_new, n_changed):
    fields = ["file", "check_id", "key", "decision", "value", "source", "comment",
              "status", "action", "message"]
    write_csv(APPLIED, log, fields)
    st = Counter(r["status"] for r in log)
    lines = [
        "# **Manual Check: Applied Decisions (Step 6.0)**", "",
        f"*Run of {date.today().isoformat()}. P files read from `{folder}`.*", "",
        f"- decisions in the register: **{len(log)}** (new: {n_new}, changed: {n_changed})",
        f"- applied to the data: **{st['applied']}**",
        f"- recorded (nothing to change): **{st['recorded']}**",
        f"- need a manual change: **{st['manual']}**",
        f"- could not be applied: **{st['not applied']}**",
        f"- obsolete (reading workflow, not applied): **{st['obsolete']}**",
        f"- invalid answers in the P files (not stored): **{len(invalid)}**", "",
        "## **By File**", "",
        "| File | Applied | Recorded | Manual | Not applied |", "|---|---|---|---|---|"]
    by_file = defaultdict(Counter)
    for r in log:
        by_file[r["file"]][r["status"]] += 1
    for f in sorted(by_file):
        c = by_file[f]
        lines.append(f"| {f} | {c['applied']} | {c['recorded']} | {c['manual']} | {c['not applied']} |")
    for title, rows, cols in (
            ("Invalid Answers (Please Correct In The P File)", invalid,
             ["check_id", "decision", "value", "problem"]),
            ("Could Not Be Applied", [r for r in log if r["status"] == "not applied"],
             ["check_id", "decision", "value", "message"]),
            ("Need A Manual Change", [r for r in log if r["status"] == "manual"],
             ["check_id", "key", "decision", "comment"])):
        lines += ["", f"## **{title}**", ""]
        if not rows:
            lines.append("None.")
            continue
        lines += ["| " + " | ".join(cols) + " |", "|" + "---|" * len(cols)]
        for r in rows:
            lines.append("| " + " | ".join(str(r.get(c, "")).replace("|", "\\|") for c in cols) + " |")
    lines += ["", "*Files:* `professor_decisions.csv` (register, in 2-dataset/DataProfile/step6/), "
              "`manual_check_applied.csv` (one row per decision), `professor_grapheme_rules.csv` "
              "(read by 12), `professor_corpus_rules.csv` (read by 13). Run 12, 07, 08 and 13 "
              "again after this script."]
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main():
    folder = find_p_folder(sys.argv[1] if len(sys.argv) > 1 else None)
    if not CAT.exists() or not CTAB.exists():
        sys.exit("Run 06_build_sign_catalogue_v13.py first (output/step4/ is missing).")
    if folder is None and not REGISTER.exists():
        # first run of the pipeline: nothing decided yet
        write_csv(GRAPHEME_RULES, [], ["sign_name", "shallow", "deep", "check_id"])
        write_csv(CORPUS_RULES, [], CORPUS_RULE_FIELDS)
        print("[INFO] no P files and no register yet: nothing to apply "
              "(run 10, fill the P files, then run the pipeline again)")
        return
    print(f"[1] P files: {folder or '(none, only the register)'}")
    answers, invalid = collect(folder)
    register, n_new, n_changed = update_register(answers)
    print(f"    answers: {len(answers)}, invalid: {len(invalid)}; register: {len(register)} "
          f"(new {n_new}, changed {n_changed}) -> {REGISTER}")
    print("[2] apply to output/step4/ and output/step6/")
    log = apply(register)
    report(folder, invalid, log, n_new, n_changed)
    st = Counter(r["status"] for r in log)
    print(f"    applied {st['applied']}, recorded {st['recorded']}, manual {st['manual']}, "
          f"not applied {st['not applied']}, obsolete {st['obsolete']}")
    print(f"[3] report: {REPORT}")


if __name__ == "__main__":
    main()
