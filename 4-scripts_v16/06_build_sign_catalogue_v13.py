#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 06_build_sign_catalogue_v13.py (formerly 2_build_allograph_pipeline_v13.py)
Description: Workflow Stage 1, Step 4. Builds the full sign catalogue
             (sign_catalogue_v13.csv, formerly allograph_all_v11/v12.csv:
             the old name had nothing to do with allographs; since
             2026-11-12 also the columns allograph_form -> osl_form and
             graphic_variant_id -> osl_form_id) and compound_form_reading_table
             from osl.asl, the Unicode list, the phonetic reference, Diri,
             OGSL and Syllabary_CM.
             v12 FIX: a @sign that has @form variants now gets a row of its
             own (its own Unicode code point and readings) BEFORE the rows of
             its variants. In v11 only the variants were written, so 217
             Unicode signs (KA, SUM, TE, GAN, GUL, IL2, U ...) had no
             "Single Sign Reading" row and their readings (ka, du11, inim,
             šum2 ...) could not be resolved by the parser of Step 5.
             v13 (on top of v12):
             1. OSL @v values fill GAPS in the readings of simple signs: a
                value of a sign (or form) in osl.asl is added to that row
                only if no simple-sign row of the catalogue has this reading
                yet (e.g. ṣi, ṣa, ṭu₃ were missing). Existing readings are
                never moved. Added values are listed in the new column
                'osl_v_added'. Cases where OSL gives a reading to another
                sign than the catalogue are written to
                osl_reading_conflicts_v13.csv instead of being changed.
             2. Names that come only from the historical syllabaries (Uruk2,
                Syllabary_CM, additional sources) get the Unicode code point
                of an OSL sign when the link is unambiguous: the name is an
                OSL sign name (structural_hint unicode_via_osl_name) or an
                OSL value of exactly one simple sign (unicode_via_osl_value).
                A name that is the OSL value of exactly one COMPOUND sign
                (PA3 = pa₃ of |IGI.RU|) becomes a reference to that compound
                ('Syllabary Name Of OSL Compound'), so that it no longer hides
                the compound reading from the parser.
             Everything else is unchanged.
             v13.3 (normalization of sign names, block NORMALIZATION OF SIGN NAMES):
             a name from the syllabaries (Syllabary_CM, Uruk2, additional
             signs) that is still without a code point after the v13 link is
             linked to OSL a second time, by the comparable KEY of the name
             (rules N1-N8: AŠ2 = AŠ₂, UD×U+U+U = |UD×(U.U.U)|, ANx3 = 3×AN,
             DIC = DIŠ, @aka / @pname of osl.asl), in this order:
               a. the key is an OSL sign or form: its code point is used, or,
                  for a compound without own code (|KA.AN.RA|), the row
                  becomes 'Syllabary Name Of OSL Compound';
               b. the readings of the row are OSL values of exactly ONE sign
                  (udru, imgaga -> |ZIZ₂.A.AN|): the same;
               c. N9: the name is a sequence whose components all have a
                  code point (GU2.UN, LU.SU): the row is replaced by the
                  component rows of a compound, and its readings are added
                  to compound_form_reading_table (source SYLLABARY_CM).
             Every new link is listed in syllabary_osl_links_v13_3.csv, for
             review (the identity follows OSL: AŠ₂ -> ZIZ₂, LU -> LU₂ ...).
             compound_form_reading_table is now written after this link.
Author: Aima, fixes prepared with Claude
Date: 2026-12-07
Version: 13.3 (v13.2: automatic fixes of the manual check, see
         manual_check_v2/00_WORKFLOW.md: P01 component looked up with its
         modifier among the @form entries; P02 a @form named like a @sign with
         its own code point takes that code point, and keeps its own @v
         readings instead of the parent's Diri/OGSL readings; P03b @v of all
         entries of the same name; P04 'nested in longer form' matched on
         whole components. v13.3: normalization of syllabary names, see above)
"""

import csv
import json
import re
import sys
from collections import defaultdict, Counter
from pathlib import Path


# =============================================================================
# v13.3 / v14.6: NORMALIZATION OF SIGN NAMES (same block in 06 and 07)
# Rules N1-N10, N13 (see the workflow documentation, "normalization"):
#   N1 indices: AŠ₂ = AŠ2, upper case      N2 pipes |...| dropped
#   N3 ASCII x between signs = ×           N4 brackets dropped, + = . (UD×U+U+U)
#   N5 + between whole signs = .           N6 ANx3 = 3×AN
#   N7 c = š (DIC = DIŠ), sz = š, h, = h   N8 @aka / @pname of osl.asl
#   N9 a sequence not found as a whole is split into its components
#   N10 a component in capitals that is not a sign name is a reading (MUN)
#   N13 a reading in no dictionary: @v of osl.asl, only if ONE sign has it
# Ambiguous cases are never decided here: they stay visible in the warnings.
# =============================================================================

_snn_SUB_TO_DIGIT = str.maketrans("₀₁₂₃₄₅₆₇₈₉ₓ", "0123456789X")
# names of additional_signs.txt such as C703 are list numbers, not ASCII ATF
_snn_LIST_NUMBER_RE = re.compile(r"^(C|LAK|REC|ZATU|KWU|BAU|ELLES|ABZL|MZL|RSP)\d")


def _snn_key(name: str) -> str:
    """Comparable _snn_key of a sign name (rules N1-N7). Two names with the same
    _snn_key are the same sign written in two notations."""
    s = (name or "").strip().strip("|").translate(_snn_SUB_TO_DIGIT).upper()
    if not s:
        return ""
    if not _snn_LIST_NUMBER_RE.match(s):
        s = s.replace("SZ", "Š").replace("H,", "H")              # N7
        s = re.sub(r"(?<![A-ZŠ])DIC(?![A-ZŠ])", "DIŠ", s)        # N7 (DIC = DIŠ)
    # N3: ASCII x between two signs is the operator ×
    s = re.sub(r"(?<=[A-ZŠŊṢṬ0-9)@])X(?=[A-ZŠŊṢṬ(0-9|])", "×", s)
    # N6: repetition written after the sign (ANx3, ZA×4) -> before it (3×AN)
    s = re.sub(r"(?<![A-ZŠ0-9@])([A-ZŠŊṢṬ]+[0-9]*)×([0-9])(?![0-9])", r"\2×\1", s)
    # N4 / N5: no brackets, + = .
    s = s.replace("(", "").replace(")", "").replace("+", ".")
    return re.sub(r"\s+", "", s)


def _snn_split_top(name: str) -> list:
    """Components of a sign name at its top level (N9): '.' and '+' outside
    brackets. |GIŠ+TUG2| -> [GIŠ, TUG2]; |UD×(U.U.U)| -> [UD×(U.U.U)]."""
    s = (name or "").strip().strip("|")
    parts, buf, depth = [], "", 0
    for ch in s:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
        # '+' after a '×' in the same segment belongs to the × argument
        # (KA×ME+ME = |KA×(ME.ME)|, not KA×ME + ME)
        if ch in ".+" and depth == 0 and not (ch == "+" and "×" in _snn_key(buf)):
            if buf:
                parts.append(buf)
            buf = ""
            continue
        buf += ch
    if buf:
        parts.append(buf)
    return parts


def _snn_load_osl_aliases(path) -> dict:
    """N8: alias name (@aka, @pname) -> name of the @sign / @form it belongs to."""
    aliases, current = {}, None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^@(sign|form)([+-]?)\s+(\S+)", line)
            if m:
                current = None if m.group(2) == "-" else m.group(3)
                continue
            if line.startswith("@end sign"):
                current = None
                continue
            m = re.match(r"^@(aka|pname)\s+(\S+)", line)
            if m and current:
                aliases.setdefault(m.group(2), current)
    return aliases


def _snn_load_osl_values(path) -> dict:
    """N10 / N13: reading _snn_key (lower case, plain digits) -> list of OSL
    sign / form names that have it as a @v value (deprecated @v- skipped)."""
    values, current = defaultdict(list), None
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            m = re.match(r"^@(sign|form)([+-]?)\s+(\S+)", line)
            if m:
                current = None if m.group(2) == "-" else m.group(3)
                continue
            if line.startswith("@end sign"):
                current = None
                continue
            m = re.match(r"^@v\s+(\S+)\s*$", line)
            if m and current and not m.group(1).startswith("%"):
                k = _snn_reading_key(m.group(1).rstrip("?"))
                if current not in values[k]:
                    values[k].append(current)
    return values


def _snn_reading_key(reading: str) -> str:
    """Key of a reading: lower case, plain digits, ASCII ATF letters."""
    s = (reading or "").strip().translate(_snn_SUB_TO_DIGIT).lower()
    s = s.replace("sz", "š").replace("h,", "h").replace("ḫ", "h")
    s = s.replace("s,", "ṣ").replace("t,", "ṭ").replace("ĝ", "ŋ").replace("j", "ŋ")
    return s


class _snn_NameResolver:
    """Look-ups on the _snn_key. 'names' is any iterable of canonical sign names
    (catalogue names first, then OSL names): the first name of a _snn_key wins."""

    def __init__(self, names, aliases: dict, osl_values: dict):
        self.by_key = {}
        self.alias_of = {}                                  # N8, kept apart
        for n in names:
            k = _snn_key(n)
            if k:
                self.by_key.setdefault(k, n)
        for alias, canon in aliases.items():                 # N8
            k = _snn_key(alias)
            if k:
                self.by_key.setdefault(k, self.by_key.get(_snn_key(canon), canon))
                self.alias_of.setdefault(k, canon)
        self.values = osl_values

    def alias(self, name: str):
        """N8: the @sign / @form that has this name as @aka / @pname."""
        return self.alias_of.get(_snn_key(name))

    def name(self, name: str):
        """Whole sign name -> canonical name (N1-N8), else None."""
        return self.by_key.get(_snn_key(name))

    def value(self, reading: str):
        """Reading -> the only OSL sign with this value (N10 / N13), else None."""
        cands = self.values.get(_snn_reading_key(reading), [])
        if len(cands) == 1:
            return self.by_key.get(_snn_key(cands[0]), cands[0])
        return None

    def component(self, part: str):
        """One component: as a sign name, else as a reading in capitals (N10)."""
        return self.name(part) or self.value(part)

    def components(self, name: str):
        """N9: list of canonical component names, or None if one of them
        cannot be found. A name without '.' / '+' at top level gives None."""
        parts = _snn_split_top(name)
        if len(parts) < 2:
            return None
        out = []
        for p in parts:
            hit = self.component(p)
            if not hit:
                return None
            out.append(hit)
        return out


# the block is used through one name, as if it were a module
from types import SimpleNamespace as _NS
snn = _NS(key=_snn_key, split_top=_snn_split_top, reading_key=_snn_reading_key,
          load_osl_aliases=_snn_load_osl_aliases, load_osl_values=_snn_load_osl_values,
          NameResolver=_snn_NameResolver)
# ============================ end of the block ===============================

# CONFIGURATION
# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
from pathlib import Path as _P
ROOT = _P(__file__).resolve().parents[1]                 # research-thesis/
DP = ROOT / "2-dataset" / "DataProfile"
UA = DP / "step1"                           # input folder of Steps 1-4
PROF = UA / "2_professorsFiles"
INPUTDATA = ROOT / "2-dataset" / "InputData"
OUT = _P(__file__).resolve().parent / "output"
OUTPUT_DIR = OUT / "step4"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

INPUT_ASL = UA / "6_osl.asl"
INPUT_UNICODE = UA / "1_unicodeSigns.csv"
# Step 1.4 output of this pipeline (fixed 2026-11-14: before, the repository
# copy was always read, so changes of Step 1 never reached the catalogue)
INPUT_PHONETIC = (OUT / "step1" / "7_unicodePhoneticVersion_full.csv"
                  if (OUT / "step1" / "7_unicodePhoneticVersion_full.csv").exists()
                  else UA / "7_unicodePhoneticVersion_full.csv")
INPUT_SYLLABARY = OUT / "step1" / "Syllabary_CM.csv"      # from Step 1.1
STEP2_IN = DP / "step2"                                    # input folder of Step 2


def first_existing(*paths):
    """The first path that exists (else the first one, for the error message)."""
    return next((p for p in paths if p.exists()), paths[0])


# Diri: Step 2 re-run of this pipeline, else DataProfile/step2, else step1
INPUT_DIRI = first_existing(OUT / "step2" / "diri_lexical_list.csv",
                            STEP2_IN / "diri_lexical_list.csv",
                            UA / "diri_lexical_list.csv")
INPUT_OGSL = first_existing(STEP2_IN / "ogsl_sign_readings.json",
                            UA / "ogsl_sign_readings.json")



def check_inputs():
    """Stop with a clear message if an input file is missing, and show
    where a file with the same name exists elsewhere in 2-dataset/."""
    missing = [p for p in (INPUT_ASL, INPUT_UNICODE, INPUT_PHONETIC, INPUT_SYLLABARY,
                           INPUT_DIRI, INPUT_OGSL) if not p.exists()]
    if not missing:
        return
    import sys
    print("\n[ERROR] missing input file(s):")
    for p in missing:
        print(f"  - {p}")
        found = sorted(ROOT.joinpath("2-dataset").rglob(p.name))
        for f in found[:5]:
            print(f"      found elsewhere: {f}")
        if not found:
            print("      not found anywhere in 2-dataset/: restore it from git "
                  f"(git checkout -- \"{p.relative_to(ROOT)}\")")
    print("Move or copy the file to the expected place and run this step again.")
    sys.exit(1)


OUTPUT_COMPOUND_TABLE = OUTPUT_DIR / "compound_form_reading_table_v13.csv"
OUTPUT_CONFLICTS = OUTPUT_DIR / "osl_reading_conflicts_v13.csv"
# v13.3: every syllabary name linked to OSL by the normalized key (review file)
OUTPUT_LINKS = OUTPUT_DIR / "syllabary_osl_links_v13_3.csv"
OUTPUT_V8 = OUTPUT_DIR / "sign_catalogue_v13.csv"

SUBSCRIPT_TO_ASCII = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")
V_PAT = re.compile(r'^@v\s+(.*)')

SIGN_LIST_META = {
    "LAK":   ("Uruk IV–III (~3400–3000 BCE)",    "Archaic / Uruk"),
    "REC":   ("Uruk IV–III (~3400–3000 BCE)",    "Archaic / Uruk"),
    "ZATU":  ("Uruk IV–III (~3400–3000 BCE)",    "Archaic / Uruk"),
    "BAU":   ("Early Dynastic (~2900–2340 BCE)", "Lagash"),
    "ELLES": ("Early Dynastic (~2900–2340 BCE)", "Ebla"),
    "RSP":   ("Early Dynastic (~2900–2340 BCE)", "Presargonic Lagash"),
    "GCSL":  ("Gudea period (~2100 BCE)",         "Lagash / Girsu"),
    "KWU":   ("Ur III (~2112–2004 BCE)",          "Administrative"),
    "ABZL":  ("Old Babylonian (~2000–1600 BCE)", "School texts"),
    "MZL":   ("Standard Babylonian (any period)","Akkado-Babylonian"),
    "ABZ":   ("Standard Babylonian (any period)","Akkado-Babylonian"),
    "SLLHA": ("Standard Babylonian (any period)","Akkado-Babylonian"),
    "ASY":   ("Standard Babylonian (any period)","Akkadian syllabary"),
    "SYA":   ("Standard Babylonian (any period)","Akkadian syllabary"),
    "HZL":   ("Hittite period (~1650–1180 BCE)", "Hittite"),
    "PTACE": ("Early Dynastic (~2900–2340 BCE)", "Ebla"),
}

SOURCE_LABELS = {"URUK2": "Uruk2", "CM": "Syllabary_CM", "ADDITIONAL": "Additional Sources"}
TYPE_PHONETIC_LABELS = {
    "ATTESTED_DIRECT": "Attested Compound Reading",
    "NESTED_IN_LONGER_FORM": "Compound Nested in Longer Form",
    "NO_ATTESTED_READING": "No Attested Compound Reading",
}

V8_FIELDNAMES = [
    "unicode_id", "sign_grapheme", "sign_source", "sign_structure", "structural_hint",
    "component_position", "sign_name", "osl_form", "osl_form_id",
    "sign_type", "compound_form", "compound_grapheme", "compound_unicode",
    "unicodeTrLit", "syllabary_sign", "typePhonetic_Version", "phonetic_version",
    "signList_analogue", "osl_v_added",
]

# SHARED HELPERS

def normalize_name(name: str) -> str:
    return name.strip('|').translate(SUBSCRIPT_TO_ASCII)


def make_variant_prefix(sign: str) -> str:
    s = sign
    for src, tgt in [('Š','S'),('š','s'),('Ž','Z'),('ž','z'),('Ĝ','G'),('ĝ','g'),
                      ('Ŋ','NG'),('ŋ','ng'),('Ḫ','H'),('ḫ','h')]:
        s = s.replace(src, tgt)
    clean = re.sub(r'[^A-Za-z0-9]', '', s)
    return clean[:8].upper() if clean else 'X'


def get_field(lines, tag):
    pat = re.compile(rf'^@{re.escape(tag)}\s+(.*)', re.IGNORECASE)
    for line in lines:
        m = pat.match(line.strip())
        if m:
            return m.group(1).strip()
    return ""


def get_v_values(lines):
    out = []
    for line in lines:
        m = V_PAT.match(line.strip())
        if m and m.group(1).strip():
            out.append(m.group(1).strip())
    return out


def xhex_to_uplus(token):
    token = token.strip()
    return "U+" + token[1:].upper() if re.match(r'^x[0-9A-Fa-f]+$', token) else token


def useq_to_uplus_list(useq_val):
    return [xhex_to_uplus(p.strip()) for p in useq_val.split(".") if p.strip()]


def collect_analogue_lists(lines):
    return [m.group(1).strip() for line in lines
            if (m := re.match(r'^@list\s+(\S+)', line.strip())) and not m.group(1).startswith("U+")]


def annotate_list_ref(ref):
    m = re.match(r'^([A-Za-z]+)', ref)
    if m and m.group(1).upper() in SIGN_LIST_META:
        period, region = SIGN_LIST_META[m.group(1).upper()]
        return f"{ref} [{period} | {region}]"
    return ref


def build_signlist_analogue(own_lists, parent_lists):
    seen, result = set(), []
    for ref in own_lists + parent_lists:
        if ref not in seen:
            seen.add(ref); result.append(annotate_list_ref(ref))
    return "; ".join(result)


def split_entity_lines(block_lines):
    name = block_lines[0].strip()
    header_lines = []
    for line in block_lines[1:]:
        if re.match(r'^@form[ \t]', line):
            break
        header_lines.append(line)
    return name, header_lines


def parse_entity_header(lines):
    own_uid = ""
    for line in lines:
        m = re.match(r'^@list\s+(U\+\S+)', line.strip())
        if m:
            own_uid = m.group(1).strip(); break
    is_fake = any(re.match(r'^@fake\s+1', line.strip()) for line in lines)
    return {"own_uid": own_uid, "useq": get_field(lines, "useq"),
            "ucun": get_field(lines, "ucun"), "catalog_refs": collect_analogue_lists(lines),
            "v_values": get_v_values(lines), "is_fake": is_fake}


def split_form_blocks(block):
    """Splits a @sign block's raw text into (form_text, is_deprecated) pairs
    for both '@form' (valid) and '@form-' (marked spurious/deprecated/
    superseded by osl.asl's own editors must be excluded, not silently
    merged into whichever form precedes it). form_text keeps the same shape
    the rest of the code expects: first line is the form's own name."""
    parts = re.split(r'(^@form-?[ \t])', block, flags=re.MULTILINE)
    # parts alternates: [pre-text, marker1, form1_text, marker2, form2_text, ...]
    result = []
    for i in range(1, len(parts), 2):
        marker = parts[i]
        text = parts[i+1] if i+1 < len(parts) else ""
        result.append((text, marker.startswith('@form-')))
    return result


def classify_no_unicode_reason(name):
    inner = name.strip('|')
    if '×' in inner: return 'COMPOUND_TIMES'
    if '&' in inner: return 'COMPOUND_LIGATURE'
    if '+' in inner: return 'COMPOUND_PLUS'
    if re.search(r'@[a-zA-Z0-9]+$', inner) or re.search(r'~[a-zA-Z0-9]+$', inner): return 'MODIFIER_VARIANT'
    if re.match(r"^[A-Z]+\d+[a-zA-Z\^']*$", inner): return 'CATALOG_ONLY'
    return 'PLAIN_OR_OTHER'


def lookup_component_uid(candidate, sign_index):
    cand = candidate.strip()
    if cand in sign_index and sign_index[cand]["own_uid"]:
        return sign_index[cand]["own_uid"]
    wrapped = f"|{cand}|"
    if wrapped in sign_index and sign_index[wrapped]["own_uid"]:
        return sign_index[wrapped]["own_uid"]
    return ""


# v13.1 (fix P01): index of @form entries with their own code point, used as a
# second place to look for a component WITH its modifier (AMAR@t) before the
# modifier is dropped. Filled by parse_osl().
FORM_INDEX = {}


def try_decompose_juxtaposition(name, operator, sign_index):
    inner = name.strip('|')
    if '(' in inner or ')' in inner:
        return []
    parts = inner.split(operator)
    if len(parts) < 2:
        return []
    comps = []
    for part in parts:
        base = re.sub(r'@[a-zA-Z0-9]+$', '', part).strip()
        # v13.1 (fix P01): the piece with its modifier is looked up among the
        # @sign entries AND the @form entries before the modifier is dropped
        uid = (lookup_component_uid(part, sign_index)
               or lookup_component_uid(part, FORM_INDEX)
               or lookup_component_uid(base, sign_index))
        if not uid:
            return []
        comps.append(uid)
    return comps


def classify_entity(name, header, sign_index, unicode_ref):
    """v13.1 (fix P02): a @form that would be stored as a COMPOUND (by @useq
    or by a split of its name) but whose name is also a registered @sign WITH
    its own code point (|HI×BAD| = KAM, U+12130) is that sign: it gets the
    code point of the sign instead of the components."""
    cls = _classify_entity_base(name, header, sign_index, unicode_ref)
    if cls["sign_structure"] != "compound":
        return cls
    same = sign_index.get(name) or sign_index.get(f"|{name.strip('|')}|")
    if same is not None and same is not header and same.get("own_uid"):
        uid = same["own_uid"]
        return {"sign_type": "Type_1", "sign_structure": "atomic",
                "structural_hint": "uid_via_same_name_sign",
                "own_uid": uid if uid in unicode_ref else uid + " [unverified]",
                "component_uids": []}
    return cls


def _classify_entity_base(name, header, sign_index, unicode_ref):
    own_uid_raw, useq_val = header["own_uid"], header["useq"]
    own_uid = ""
    if own_uid_raw:
        own_uid = own_uid_raw if own_uid_raw in unicode_ref else own_uid_raw + " [unverified]"

    if own_uid:
        if useq_val:
            return {"sign_type": "Type_1", "sign_structure": "atomic_with_decompositions",
                    "structural_hint": "", "own_uid": own_uid, "component_uids": useq_to_uplus_list(useq_val)}
        return {"sign_type": "Type_1", "sign_structure": "atomic",
                "structural_hint": "", "own_uid": own_uid, "component_uids": []}

    if useq_val:
        return {"sign_type": "Type_2", "sign_structure": "compound",
                "structural_hint": "", "own_uid": "", "component_uids": useq_to_uplus_list(useq_val)}

    reason = classify_no_unicode_reason(name)
    if reason in ('COMPOUND_TIMES', 'COMPOUND_LIGATURE'):
        operator = '×' if reason == 'COMPOUND_TIMES' else '&'
        comps = try_decompose_juxtaposition(name, operator, sign_index)
        if comps:
            return {"sign_type": "Type_2", "sign_structure": "compound",
                    "structural_hint": "", "own_uid": "", "component_uids": comps}
        return {"sign_type": "Type_3", "sign_structure": "not_identified",
                "structural_hint": "compound_unresolved", "own_uid": "", "component_uids": []}

    return {"sign_type": "Type_3", "sign_structure": "not_identified",
            "structural_hint": "", "own_uid": "", "component_uids": []}


def load_unicode_reference(path):
    ref = {}
    with open(path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            uid = row.get("unicode_id", "").strip()
            if uid:
                ref[uid] = row.get("sign_grapheme", "").strip()
    print(f"[INFO] Loaded {len(ref)} entries from unicode reference")
    return ref


def load_phonetic_reference(path):
    ref = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            uid = row.get("unicode_id", "").strip()
            if uid:
                ref[uid] = {"unicodeTrLit": row.get("unicodeTrLit", "").strip(),
                            "syllabarySign": row.get("syllabarySign", "").strip(),
                            "PhoneticsVersion": row.get("PhoneticsVersion", "").strip()}
    print(f"[INFO] Loaded {len(ref)} entries from phonetic reference")
    return ref



# STAGE 1 PARSE osl.asl ONCE: classify every sign, decompose compounds, and collect @v readings, all from a single pass over the file


# v13.1 (fix P03b): @v values of ALL entries with the same name. Before, a
# later entry of the same name replaced the earlier one, so its @v was lost
# (|HI×MAŠ|, |LAGAB×AŠ@c|). Used only for the compound reading table.
ALL_V_VALUES = defaultdict(list)


def _collect_v(name, header):
    for v in header.get("v_values", []):
        if v not in ALL_V_VALUES[name]:
            ALL_V_VALUES[name].append(v)


def component_tokens(name):
    """v13.1 (fix P04): sign name -> list of its component names, cut at the
    operators . × & + and brackets (subscripts as digits, x as ×), so that a
    'nested in longer form' match is made on whole components: A.BU is no
    longer found inside A.BUR2."""
    s = normalize_name(name).replace("x", "×").replace("(", "").replace(")", "")
    # the operators are kept as tokens: GU&GU is not GU.GU
    return [p for p in re.split(r"([.×&+%])", s) if p]


def is_nested_in(short, long_name):
    a, b = component_tokens(short), component_tokens(long_name)
    if not a or len(b) <= len(a):
        return False
    return any(b[i:i + len(a)] == a for i in range(0, len(b) - len(a) + 1, 2))


def parse_osl(path, unicode_ref):
    with open(path, "r", encoding="utf-8") as f:
        content = f.read()

    sign_index = {}
    entity_v_index = {}
    FORM_INDEX.clear()
    ALL_V_VALUES.clear()
    sign_blocks_raw = re.split(r'^@sign-?[ \t]', content, flags=re.MULTILINE)
   
    deprecated_starts = set(m.start() for m in re.finditer(r'^@sign-[ \t]', content, flags=re.MULTILINE))
    all_starts = [m.start() for m in re.finditer(r'^@sign-?[ \t]', content, flags=re.MULTILINE)]

    sign_blocks = []
    for idx, block in enumerate(sign_blocks_raw[1:]):
        is_deprecated = all_starts[idx] in deprecated_starts
        sign_blocks.append((block, is_deprecated))

    for block, is_deprecated in sign_blocks:
        if not block.strip() or block.strip().startswith('@'):
            continue
        if is_deprecated:
            continue 
        lines = block.strip().split('\n')
        name, header_lines = split_entity_lines(lines)
        header = parse_entity_header(header_lines)
        sign_index[name] = header
        entity_v_index[name] = header
        _collect_v(name, header)
        form_parts = split_form_blocks(block)
        for form_section, form_is_dep in form_parts:
            if form_is_dep:
                continue  
            form_lines = form_section.strip().split('\n')
            form_header = parse_entity_header(form_lines[1:])
            entity_v_index[form_lines[0].strip()] = form_header
            _collect_v(form_lines[0].strip(), form_header)
            # only code points of the ratified list (1_unicodeSigns.csv): a
            # proposed code (U+12550 …) is not used to build a compound
            if form_header["own_uid"] in unicode_ref:
                FORM_INDEX.setdefault(form_lines[0].strip(), form_header)   # v13.1 (fix P01)
    entity_index = sign_index  

    sign_rows = []
    for block, is_deprecated in sign_blocks:
        if not block.strip() or block.strip().startswith('@'):
            continue
        if is_deprecated:
            continue  
        block_lines = block.strip().split('\n')
        sign_name, sign_header_lines = split_entity_lines(block_lines)
        sign_header = parse_entity_header(sign_header_lines)
        sign_parent_lists = sign_header["catalog_refs"]

        form_parts_raw = split_form_blocks(block)
        form_sections = [seg for seg, is_dep in form_parts_raw if not is_dep]

        if not form_sections:
            if sign_header["is_fake"]:
                continue  
            cls = classify_entity(sign_name, sign_header, entity_index, unicode_ref)
            sign_rows.extend(build_rows_for_entity(
                sign_name, "", cls, sign_header["ucun"], unicode_ref,
                build_signlist_analogue([], sign_parent_lists)))
        else:
            # v12 FIX: write the sign itself first (its own code point and
            # readings), then its variants. v11 skipped the sign here.
            if not sign_header["is_fake"]:
                cls_parent = classify_entity(sign_name, sign_header, entity_index, unicode_ref)
                sign_rows.extend(build_rows_for_entity(
                    sign_name, "", cls_parent, sign_header["ucun"], unicode_ref,
                    build_signlist_analogue([], sign_parent_lists)))
            for form_section in form_sections:
                form_lines = form_section.strip().split('\n')
                form_name = form_lines[0].strip()
                form_header = parse_entity_header(form_lines[1:])
                if form_header["is_fake"]:
                    continue 
                cls = classify_entity(form_name, form_header, entity_index, unicode_ref)

                if (cls["sign_type"] == "Type_3" and not cls["component_uids"]
                        and not cls["own_uid"] and cls["structural_hint"] != "compound_unresolved"):
                    parent_uid = sign_header["own_uid"]
                    if parent_uid:
                        inherited = parent_uid if parent_uid in unicode_ref else parent_uid + " [unverified]"
                        cls = dict(cls)
                        cls["own_uid"] = inherited
                        cls["sign_structure"] = "atomic"
                        cls["structural_hint"] = "inherited_from_parent"

                sign_list_str = build_signlist_analogue(form_header["catalog_refs"], sign_parent_lists)
                own_ucun = form_header["ucun"] or sign_header["ucun"]
                sign_rows.extend(build_rows_for_entity(
                    sign_name, form_name, cls, own_ucun, unicode_ref, sign_list_str))

    return sign_rows, entity_v_index


def build_rows_for_entity(sign_name, osl_form, cls, own_ucun, unicode_ref, sign_list_str):
    rows = []
    entity_label = osl_form if osl_form else sign_name

    if cls["sign_structure"] in ("atomic", "not_identified"):
        rows.append({"unicode_id": cls["own_uid"],
                     "sign_grapheme": own_ucun or unicode_ref.get(cls["own_uid"], ""),
                     "sign_structure": cls["sign_structure"], "structural_hint": cls["structural_hint"],
                     "component_position": "", "sign_name": sign_name, "osl_form": osl_form,
                     "osl_form_id": "", "sign_type": cls["sign_type"],
                     "compound_form": "", "compound_grapheme": "", "compound_unicode": "",
                     "signList_analogue": sign_list_str})

    elif cls["sign_structure"] == "atomic_with_decompositions":
        comp_glyphs = [unicode_ref.get(u.replace(" [unverified]", ""), "") for u in cls["component_uids"]]
        rows.append({"unicode_id": cls["own_uid"],
                     "sign_grapheme": own_ucun or unicode_ref.get(cls["own_uid"].replace(" [unverified]", ""), ""),
                     "sign_structure": cls["sign_structure"], "structural_hint": "",
                     "component_position": "", "sign_name": sign_name, "osl_form": osl_form,
                     "osl_form_id": "", "sign_type": cls["sign_type"],
                     "compound_form": entity_label, "compound_grapheme": "".join(comp_glyphs) or own_ucun,
                     "compound_unicode": "; ".join(cls["component_uids"]), "signList_analogue": sign_list_str})

    elif cls["sign_structure"] == "compound":
        comp_uids = cls["component_uids"]
        comp_glyphs = [unicode_ref.get(u.replace(" [unverified]", ""), "") for u in comp_uids]
        full_cun = own_ucun or "".join(comp_glyphs)
        uid_seq = "; ".join(comp_uids)
        for pos, uid in enumerate(comp_uids, start=1):
            rows.append({"unicode_id": uid, "sign_grapheme": unicode_ref.get(uid.replace(" [unverified]", ""), ""),
                         "sign_structure": "compound", "structural_hint": "", "component_position": str(pos),
                         "sign_name": sign_name, "osl_form": osl_form, "osl_form_id": "",
                         "sign_type": cls["sign_type"], "compound_form": entity_label,
                         "compound_grapheme": full_cun, "compound_unicode": uid_seq,
                         "signList_analogue": sign_list_str})
    return rows


def assign_variant_ids(rows):
    form_order = defaultdict(dict)
    for row in rows:
        sign, form = row["sign_name"], row["osl_form"]
        if form not in form_order[sign]:
            form_order[sign][form] = len(form_order[sign]) + 1
    for row in rows:
        sign, form = row["sign_name"], row["osl_form"]
        row["osl_form_id"] = f"{make_variant_prefix(sign)}_v{form_order[sign][form]}"
    return rows


def join_phonetics(rows, phon_ref):
    for row in rows:
        uid = row["unicode_id"].replace(" [unverified]", "")
        p = phon_ref.get(uid)
        row["unicodeTrLit"] = p["unicodeTrLit"] if p else ""
        row["syllabary_sign"] = p["syllabarySign"] if p else ""
        row["phonetic_version"] = p["PhoneticsVersion"] if p else ""
    return rows



# STAGE 2 compound_form_reading_table: for every compound sign identified in Stage 1, resolve its whole-word reading from @v tags, or the merged historical syllabary as fallback


def load_syllabary(path):
    name_to_readings = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name, reading = row["sign_name"].strip(), row["phonetic_reading"].strip()
            if name and reading:
                name_to_readings[name].append(reading)
    return name_to_readings


def load_diri_lexical(path):
    """Returns {normalized_sign_sequence: [reading, reading, ...]}, aggregating
    every attested reading across all surviving Diri tablet lines that share
    that exact sign sequence """
    seq_to_readings = defaultdict(list)
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            seq = row["sign_sequence"].strip()
            reading = row["sumerian_reading"].strip()
            if not seq or not reading:
                continue  # line too broken to use — need both fields together
            norm = normalize_name(seq)
            if reading not in seq_to_readings[norm]:
                seq_to_readings[norm].append(reading)
    return seq_to_readings


def load_ogsl(path):
    """Returns {normalized_sign_name: [reading, ...]}, from the OGSL
    (Oracc Global Sign List) portal export a cross-project consolidation
    of sign values drawn from ABZL, BAU, HZL, KWU, LAK, MZL, RSP, SLLHA,
    and other historical sign lists, one 'Values:' entry per sign."""
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    return {normalize_name(name): readings for name, readings in raw.items()}


def build_compound_table(sign_rows, entity_index, name_to_readings, diri_readings, ogsl_readings):
    compound_forms = set()
    compound_components = defaultdict(list)
    for row in sign_rows:
        if row["sign_structure"] == "compound":
            cf = row["compound_form"]
            compound_forms.add(cf)
            pos = int(row["component_position"]) if row["component_position"] else 0
            phon = row["phonetic_version"].strip()
            compound_components[cf].append((pos, phon.split("|")[0].strip() if phon else None))

    syll_names = list(name_to_readings.keys())
    table_rows, status_by_form, reading_by_form = [], {}, {}

    for cf in sorted(compound_forms):
        norm = normalize_name(cf)
        v_reading = entity_index.get(cf, {}).get("v_values", []) or ALL_V_VALUES.get(cf, [])   # v13.1
        diri_reading = diri_readings.get(norm)
        ogsl_reading = ogsl_readings.get(norm)
        syll_reading = name_to_readings.get(norm)

        nested_in = []
        if not v_reading and not diri_reading and not ogsl_reading and not syll_reading:
            # v13.1 (fix P04): match on whole components, and a syllabary name
            # that is the compound itself (|AMAR&AMAR|) is not a longer form
            nested_in = [n for n in syll_names if is_nested_in(cf, n)][:5]

        comps = sorted(compound_components.get(cf, []))
        inferred = "-".join(c[1].lower() for c in comps) if comps and all(c[1] for c in comps) else ""

       
        if v_reading:
            status, source, reading = "ATTESTED_DIRECT", "OSL", v_reading
        elif diri_reading:
            status, source, reading = "ATTESTED_DIRECT", "DIRI", diri_reading
        elif ogsl_reading:
            status, source, reading = "ATTESTED_DIRECT", "OGSL", ogsl_reading
        elif syll_reading:
            status, source, reading = "ATTESTED_DIRECT", "SYLLABARY_CM", syll_reading
        elif nested_in:
            status, source, reading = "NESTED_IN_LONGER_FORM", "", []
        else:
            status, source, reading = "NO_ATTESTED_READING", "", []

        status_by_form[cf] = status
        reading_by_form[cf] = "|".join(reading)
        table_rows.append({"compound_form": cf, "compound_form_normalized": norm,
                           "PhoneticVersion_Compound": "|".join(reading), "reading_status": status,
                           "reading_source": source, "nested_in_forms": "; ".join(nested_in),
                           "component_reading_inferred": inferred})

    return table_rows, status_by_form, reading_by_form

# STAGE 3 sign catalogue: attach phonetic typing to every sign (using Stage 2's compound readings) and extend coverage with sign names attested only in the historical syllabary


def clean_osl_value(v):
    """v13: usable @v value: no language-tagged lemmas (%akk ...), no
    multi-word values, trailing '?' removed."""
    v = v.strip()
    if not v or v.startswith("%") or " " in v:
        return ""
    return v.rstrip("?")


def reading_key(v):
    return v.strip().translate(SUBSCRIPT_TO_ASCII).lower()


def add_osl_values(v8_rows, entity_v_index):
    """v13: fill gaps in the readings of simple-sign rows with OSL @v values.
    Returns the list of conflicts (OSL value already given to another sign)."""
    simple = [r for r in v8_rows if r["typePhonetic_Version"] == "Single Sign Reading"]
    owner = {}
    for r in simple:
        for v in r["phonetic_version"].split("|"):
            if v.strip():
                owner.setdefault(reading_key(v), r.get("osl_form") or r["sign_name"])
    conflicts, seen_conf = [], set()
    for r in v8_rows:
        r.setdefault("osl_v_added", "")
    for r in simple:
        if r["sign_source"] != "OSL":
            continue
        entity = r.get("osl_form") or r["sign_name"]
        values = [clean_osl_value(v) for v in entity_v_index.get(entity, {}).get("v_values", [])]
        added = []
        for v in values:
            if not v:
                continue
            k = reading_key(v)
            if k not in owner:
                owner[k] = entity
                added.append(v)
            elif owner[k] != entity and (k, entity) not in seen_conf:
                seen_conf.add((k, entity))
                conflicts.append({"reading": v, "osl_sign": entity,
                                  "catalogue_sign": owner[k]})
        if added:
            existing = [v.strip() for v in r["phonetic_version"].split("|") if v.strip()]
            r["phonetic_version"] = " | ".join(existing + added)
            r["osl_v_added"] = " | ".join(added)
    return conflicts


def link_syllabary_rows(v8_rows, entity_v_index, reading_by_form, unicode_ref):
    """v13: link names that come only from the historical syllabaries to OSL
    when the link is unambiguous:
      - the name is an OSL sign/form name with its own code point
        -> unicode_id filled (structural_hint unicode_via_osl_name);
      - the name is an OSL value of exactly one simple sign
        -> unicode_id filled (unicode_via_osl_value);
      - the name is an OSL value of exactly one COMPOUND sign (PA3 = pa₃ of
        |IGI.RU|) -> the row becomes a reference to that compound
        (typePhonetic_Version 'Syllabary Name Of OSL Compound',
        compound_form = |IGI.RU|), so that it no longer hides the compound
        reading from the parser.
    Ambiguous names are only marked (osl_value_ambiguous)."""
    name_uid = {}
    value_owner = defaultdict(set)      # reading -> {("atomic", uid, ucun) | ("compound", form)}
    for name, header in entity_v_index.items():
        uid = header.get("own_uid", "")
        if uid:
            name_uid.setdefault(reading_key(normalize_name(name)), (uid, header.get("ucun", "")))
            for v in header.get("v_values", []):
                v = clean_osl_value(v)
                if v:
                    value_owner[reading_key(v)].add(("atomic", uid, header.get("ucun", "")))
    for form, readings in reading_by_form.items():
        for v in readings.split("|"):
            v = clean_osl_value(v)
            if v:
                value_owner[reading_key(v)].add(("compound", form, ""))
    linked = Counter()
    for r in v8_rows:
        if r["sign_source"] == "OSL" or r["unicode_id"]:
            continue
        key = reading_key(normalize_name(r["sign_name"]))
        owners = value_owner.get(key, set())
        if key in name_uid:
            uid, ucun = name_uid[key]
            r["unicode_id"], r["sign_grapheme"] = uid, ucun or unicode_ref.get(uid, "")
            r["structural_hint"] = "unicode_via_osl_name"
            linked["unicode_via_osl_name"] += 1
        elif len(owners) == 1:
            kind, target, ucun = next(iter(owners))
            if kind == "atomic":
                r["unicode_id"], r["sign_grapheme"] = target, ucun or unicode_ref.get(target, "")
                r["structural_hint"] = "unicode_via_osl_value"
                linked["unicode_via_osl_value"] += 1
            else:
                r["typePhonetic_Version"] = "Syllabary Name Of OSL Compound"
                r["compound_form"] = target
                r["structural_hint"] = "osl_value_of_compound"
                linked["osl_value_of_compound"] += 1
        elif len(owners) > 1:
            r["structural_hint"] = "osl_value_ambiguous"
            linked["osl_value_ambiguous"] += 1
        else:
            linked["no_osl_match"] += 1
    return linked


def link_syllabary_rows_normalized(v8_rows, entity_v_index, reading_by_form,
                                   unicode_ref, osl_path):
    """v13.3: second link of the syllabary names that are still without a
    code point, by the normalized key of the name (block NORMALIZATION OF SIGN NAMES).
    Order: a. name = OSL sign / form; b. readings = values of exactly one
    OSL sign; c. N9 split into components with code points.
    Returns (new_rows, new_table_rows, review_rows, counter); the rows that
    are replaced by components (c) are removed from v8_rows in place."""
    aliases = snn.load_osl_aliases(osl_path)
    osl_values = snn.load_osl_values(osl_path)
    resolver = snn.NameResolver(list(entity_v_index), aliases, osl_values)
    compound_forms = set(reading_by_form)
    # code points of the OSL rows of the catalogue itself. entity_v_index is
    # not enough: a @form with the same name as a @sign (DE₂, AŠ@t) replaces
    # the header of the @sign there, and the @form has no code of its own
    row_code = {}
    for r in v8_rows:
        uid = r["unicode_id"].replace(" [unverified]", "").strip()
        if r["sign_source"] == "OSL" and uid in unicode_ref and \
                r["sign_structure"] in ("atomic", "atomic_with_decompositions"):
            row_code.setdefault(r.get("osl_form") or r["sign_name"], uid)

    def own_code(name):
        uid = entity_v_index.get(name, {}).get("own_uid", "")
        return uid if uid in unicode_ref else row_code.get(name, "")

    def ucun(name, uid):
        return entity_v_index.get(name, {}).get("ucun", "") or unicode_ref.get(uid, "")

    def target_of(osl_name):
        """('code', uid) / ('compound', form) / None for one OSL entity."""
        if not osl_name:
            return None
        uid = own_code(osl_name)
        if uid:
            return ("code", uid)
        if osl_name in compound_forms:
            return ("compound", osl_name)
        return None

    def apply(r, osl_name, target, method, review):
        kind, value = target
        if kind == "code":
            r["unicode_id"], r["sign_grapheme"] = value, ucun(osl_name, value)
            r["structural_hint"] = f"unicode_via_{method}"
        else:
            r["typePhonetic_Version"] = "Syllabary Name Of OSL Compound"
            r["compound_form"] = value
            r["structural_hint"] = f"osl_compound_via_{method}"
        review.append({"syllabary_name": r["sign_name"], "sign_source": r["sign_source"],
                       "method": method, "osl_sign": osl_name,
                       "unicode_id": value if kind == "code" else "",
                       "readings": r["phonetic_version"][:120],
                       "same_name_in_osl": "yes" if snn.key(osl_name) == snn.key(r["sign_name"])
                       else "NO: check the identity"})

    review, new_rows, new_table, removed = [], [], [], set()
    counter = Counter()
    for i, r in enumerate(v8_rows):
        if r["sign_source"] == "OSL" or r["unicode_id"] or \
                r["typePhonetic_Version"] != "Single Sign Reading":
            continue
        name = r["sign_name"]
        # a. the name itself (N1-N8)
        osl_name = resolver.name(name)
        target = target_of(osl_name)
        if not target and resolver.alias(name):         # N8: @aka / @pname
            osl_name = resolver.alias(name)
            target = target_of(osl_name)
        if target:
            apply(r, osl_name, target, "osl_name_norm", review)
            counter["a_name"] += 1
            continue
        # b. the readings: values of exactly one OSL entity
        owner_sets = []
        for v in r["phonetic_version"].split("|"):
            owners = osl_values.get(snn.reading_key(v.strip()), [])
            if owners:
                owner_sets.append(set(owners))
        common = set.intersection(*owner_sets) if owner_sets else set()
        if len(common) == 1:
            osl_name = next(iter(common))
            target = target_of(osl_name)
            # a NAME of several signs must have as many components as the OSL
            # sign: a link BI.AŠ2.A.AN -> |ZIZ₂.A.AN| would lose a sign in the
            # counts. A one-word name (ENGIZ of Uruk2) is a label of the sign.
            n_parts = len(snn.split_top(name))
            if target and n_parts > 1 and len(snn.split_top(osl_name)) != n_parts:
                target = None
                counter["b_rejected_other_length"] += 1
            if target:
                apply(r, osl_name, target, "osl_reading", review)
                counter["b_readings"] += 1
                continue
        # c. N9: a sequence whose components all have a code point
        comps = resolver.components(name)
        if comps and all(own_code(c) for c in comps):
            uids = [own_code(c) for c in comps]
            glyphs = [ucun(c, u) for c, u in zip(comps, uids)]
            for pos, (uid, glyph) in enumerate(zip(uids, glyphs), start=1):
                new_rows.append({**r, "unicode_id": uid, "sign_grapheme": glyph,
                                 "sign_structure": "compound",
                                 "structural_hint": "syllabary_sequence_split",
                                 "component_position": str(pos), "osl_form": "",
                                 "sign_type": "Type_2", "compound_form": name,
                                 "compound_grapheme": "".join(glyphs),
                                 "compound_unicode": "; ".join(uids),
                                 "typePhonetic_Version": "Attested Compound Reading"})
            readings = [v.strip() for v in r["phonetic_version"].split("|") if v.strip()]
            new_table.append({"compound_form": name,
                              "compound_form_normalized": normalize_name(name),
                              "PhoneticVersion_Compound": "|".join(readings),
                              "reading_status": "ATTESTED_DIRECT",
                              "reading_source": "SYLLABARY_CM", "nested_in_forms": "",
                              "component_reading_inferred": ""})
            review.append({"syllabary_name": name, "sign_source": r["sign_source"],
                           "method": "N9_split", "osl_sign": " + ".join(comps),
                           "unicode_id": "; ".join(uids),
                           "readings": r["phonetic_version"][:120],
                           "same_name_in_osl": "split"})
            removed.add(i)
            counter["c_split"] += 1
            continue
        counter["still_without_code"] += 1
    v8_rows[:] = [r for i, r in enumerate(v8_rows) if i not in removed]
    return new_rows, new_table, review, counter


def build_v8_rows(sign_rows, status_by_form, reading_by_form, diri_readings, ogsl_readings):
    v8_rows = []
    covered_names = set()
    for raw in sign_rows:
        row = dict(raw)
        row["sign_source"] = "OSL"
        ss = row["sign_structure"]
        norm = normalize_name(row["sign_name"])

        if ss in ("atomic", "atomic_with_decompositions"):
            row["typePhonetic_Version"] = "Single Sign Reading"
           
            # v13.2 (fix of a v13.1 regression): a @form that got the code point
            # of a registered @sign with the same name (structural_hint
            # "uid_via_same_name_sign", e.g. |ZI&ZI| under |ZI&ZI.LAGAB|) is a
            # different sign from its parent. The Diri/OGSL look-up below works
            # by the PARENT's name (sign_name), so it would give this form the
            # parent's readings (numun2, gug4, šub5 -> |ZI&ZI|). Such rows are
            # skipped here; their own @v values are added later by add_osl_values.
            same_name_form = row.get("structural_hint") == "uid_via_same_name_sign"
            if not row["phonetic_version"].strip() and not same_name_form:
                if norm in diri_readings:
                    row["phonetic_version"] = "|".join(diri_readings[norm])
                    row["structural_hint"] = "phonetic_via_diri"
                elif norm in ogsl_readings:
                    row["phonetic_version"] = "|".join(ogsl_readings[norm])
                    row["structural_hint"] = "phonetic_via_ogsl"
        elif ss == "compound":
            status = status_by_form.get(row["compound_form"], "NO_ATTESTED_READING")
            row["typePhonetic_Version"] = TYPE_PHONETIC_LABELS[status]
            row["phonetic_version"] = reading_by_form.get(row["compound_form"], "") if status == "ATTESTED_DIRECT" else ""
        else:
            row["typePhonetic_Version"] = "No Sign Identity"
            row["phonetic_version"] = ""
         
            if norm in diri_readings:
                row["phonetic_version"] = "|".join(diri_readings[norm])
                row["structural_hint"] = "phonetic_via_diri"
            elif norm in ogsl_readings:
                row["phonetic_version"] = "|".join(ogsl_readings[norm])
                row["structural_hint"] = "phonetic_via_ogsl"

        v8_rows.append(row)
        covered_names.add(norm)
        if row["compound_form"]:
            covered_names.add(normalize_name(row["compound_form"]))
    return v8_rows, covered_names


def build_syllabary_only_rows(path, covered_names):
    name_to_readings = defaultdict(list)
    name_to_source = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            name, reading = row["sign_name"].strip(), row["phonetic_reading"].strip()
            if not name or not reading:
                continue
            name_to_readings[name].append(reading)
            name_to_source[name] = row["source"].strip()

    rows = []
    for name, readings in sorted(name_to_readings.items()):
        if normalize_name(name) in covered_names:
            continue
        prefix = make_variant_prefix(name)
        rows.append({"unicode_id": "", "sign_grapheme": "",
                     "sign_source": SOURCE_LABELS.get(name_to_source.get(name, ""), name_to_source.get(name, "")),
                     "sign_structure": "not_identified", "structural_hint": "", "component_position": "",
                     "sign_name": name, "osl_form": "", "osl_form_id": f"{prefix}_v1",
                     "sign_type": "Type_3", "compound_form": "", "compound_grapheme": "", "compound_unicode": "",
                     "typePhonetic_Version": "Single Sign Reading", "phonetic_version": "|".join(readings),
                     "unicodeTrLit": "", "syllabary_sign": name, "signList_analogue": ""})
    return rows


def write_csv(rows, path, fieldnames):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        w.writeheader(); w.writerows(rows)


# ENTRY POINT

def main():
    check_inputs()
    unicode_ref = load_unicode_reference(INPUT_UNICODE)
    phon_ref = load_phonetic_reference(INPUT_PHONETIC)

    print(f"\n[Parsing] {INPUT_ASL}: classifying every sign, decomposing compounds")
    sign_rows, entity_v_index = parse_osl(INPUT_ASL, unicode_ref)
    sign_rows = assign_variant_ids(sign_rows)
    sign_rows = join_phonetics(sign_rows, phon_ref)
    print(f"  {len(sign_rows)} rows classified")

    print(f"\n[Step 3] Building compound_form_reading_table.csv")
    name_to_readings = load_syllabary(INPUT_SYLLABARY)
    diri_readings = load_diri_lexical(INPUT_DIRI)
    ogsl_readings = load_ogsl(INPUT_OGSL)
    print(f"  {len(diri_readings)} distinct sign sequences with attested Diri readings")
    print(f"  {len(ogsl_readings)} distinct sign sequences with attested OGSL readings")
    table_rows, status_by_form, reading_by_form = build_compound_table(
        sign_rows, entity_v_index, name_to_readings, diri_readings, ogsl_readings)

    print(f"\n[Step 4] Building {OUTPUT_V8}")
    v8_rows, covered_names = build_v8_rows(sign_rows, status_by_form, reading_by_form, diri_readings, ogsl_readings)
    v8_rows += build_syllabary_only_rows(INPUT_SYLLABARY, covered_names)
    # v13: OSL @v values fill gaps; syllabary names linked to OSL signs
    conflicts = add_osl_values(v8_rows, entity_v_index)
    linked = link_syllabary_rows(v8_rows, entity_v_index, reading_by_form, unicode_ref)
    # v13.3: second link by the normalized key (block NORMALIZATION OF SIGN NAMES)
    new_rows, new_table, review, linked2 = link_syllabary_rows_normalized(
        v8_rows, entity_v_index, reading_by_form, unicode_ref, INPUT_ASL)
    v8_rows += new_rows
    table_rows += new_table
    write_csv(review, OUTPUT_LINKS, ["syllabary_name", "sign_source", "method", "osl_sign",
                                     "unicode_id", "readings", "same_name_in_osl"])
    print(f"  v13.3 normalized link of syllabary names: {dict(linked2)} -> {OUTPUT_LINKS}")

    # v13.3: the compound table is written after the link (it now also holds
    # the syllabary sequences split by N9)
    write_csv(table_rows, OUTPUT_COMPOUND_TABLE, list(table_rows[0].keys()))
    stats = Counter(r["reading_status"] for r in table_rows)
    src_stats = Counter(r["reading_source"] for r in table_rows if r["reading_source"])
    print(f"  {len(table_rows)} rows -> {OUTPUT_COMPOUND_TABLE}")
    print(f"  ATTESTED_DIRECT {stats['ATTESTED_DIRECT']}, NESTED {stats['NESTED_IN_LONGER_FORM']}, "
          f"NONE {stats['NO_ATTESTED_READING']}")
    print(f"    via OSL: {src_stats['OSL']}, via DIRI: {src_stats['DIRI']}, "
          f"via OGSL: {src_stats['OGSL']}, via SYLLABARY_CM: {src_stats['SYLLABARY_CM']}")
    write_csv(conflicts, OUTPUT_CONFLICTS, ["reading", "osl_sign", "catalogue_sign"])
    n_added = sum(1 for r in v8_rows if r.get("osl_v_added"))
    n_values = sum(len(r["osl_v_added"].split("|")) for r in v8_rows if r.get("osl_v_added"))
    print(f"  OSL @v values added: {n_values} values in {n_added} rows; "
          f"conflicts recorded: {len(conflicts)} -> {OUTPUT_CONFLICTS}")
    print(f"  syllabary names linked to OSL: {dict(linked)}")
    write_csv(v8_rows, OUTPUT_V8, V8_FIELDNAMES)
    print(f"  {len(v8_rows)} rows, {len({r['sign_name'] for r in v8_rows})} unique sign_name -> {OUTPUT_V8}")


if __name__ == "__main__":
    main()
