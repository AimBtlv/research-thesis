#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 07_parse_atf_to_tokens_v15.py (= 1_transferTrLit_Sign_v15.py)
Description: Workflow Stage 1, Step 5.1. Reads the ATF transliterations and
             finds, for every reading, the sign of the catalogue
             (sign_catalogue_v13.csv): one row per token in atf_tokens.csv.
             The reading is only the key that leads to the sign; the graphemes
             of the sign are added in Step 5.2 (08).
             v15.0 (graphemic workflow):
               - every token gets line_ref = surface:column:line, written as
                 in the gold standard (obv:1:3), from the @obverse / @reverse /
                 @column lines of the ATF;
               - MERGE_READING_SPANS = False: a span of several readings
                 (ku3-babbar) is no longer merged into one compound sign of
                 the reading table; every reading is resolved as a sign of its
                 own. The graphemes are the same, and the cases where the
                 merged compound had other glyphs (manual check P08) disappear;
               - USE_INFERRED = False: guessed readings of compounds (joined
                 readings of the components) are not used at all.
             A single reading of a compound sign (am = |GUD×KUR|, iti =
             |UD×(U.U.U)|) is still resolved as before.
Author: Aima
Date: 2026-12-11
Version: 15.0
Usage: python3 07_parse_atf_to_tokens_v15.py [atf_file_or_folder]
"""
import csv
import re
import sys
import unicodedata
from pathlib import Path
from collections import defaultdict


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

# v15.0: graphemic workflow (see the docstring)
MERGE_READING_SPANS = False   # True = v14 behaviour (ku3-babbar -> one compound)
USE_INFERRED = False          # True = v14 behaviour (guessed compound readings)


# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
from pathlib import Path as _P
ROOT = _P(__file__).resolve().parents[1]                 # research-thesis/
DP = ROOT / "2-dataset" / "DataProfile"
UA = DP / "step1"                           # input folder of Steps 1-4
PROF = UA / "2_professorsFiles"
INPUTDATA = ROOT / "2-dataset" / "InputData"
OUT = _P(__file__).resolve().parent / "output"
OUTPUT_DIR = OUT / "step5"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# v14.2: the whole Old Babylonian corpus (717 school + 16,189 practical tablets)
DEFAULT_ATF = INPUTDATA / "1.downloadCorpusATF" / "OBP_full" / "practiceOBP_all.atf"

INPUT_CATALOGUE = OUT / "step4" / "sign_catalogue_v13.csv"
INPUT_COMPOUND_TABLE = OUT / "step4" / "compound_form_reading_table_v13.csv"
INPUT_OSL = UA / "6_osl.asl"                 # v14.6: N8 aliases, N13 OSL values

OUTPUT_TOKENS_CSV = OUTPUT_DIR / "atf_tokens.csv"
OUTPUT_WARNINGS_CSV = OUTPUT_DIR / "warnings.csv"
OUTPUT_TXT_DIR = OUTPUT_DIR / "txt"

SUB_MAP = str.maketrans("₀₁₂₃₄₅₆₇₈₉", "0123456789")

TOKENS_FIELDNAMES = [
    "p_number", "line_num", "line_ref", "word_id", "raw_atf_token",
    "resolved_name", "token_kind", "confidence", "source", "determinative",
    "underscore_region", "editorial_state",
]

# NORMALISATION


def normalize_name(s: str) -> str:
    return s.strip('|').translate(SUB_MAP).lower()


# v14.3: the syllabaries write the emphatic consonants with a cedilla
# (ş U+015F, ţ U+0163), OSL and CDLI ATF with a dot below (ṣ U+1E63,
# ṭ U+1E6D). A second, FALLBACK index uses one folded form, so that the
# catalogue reading 'aţ' (syllabary) matches the ATF reading 'aṭ' (at,).
# It is used only when the exact lookup finds nothing: an exact OSL reading
# always wins (ṭi₂ = TI₂ in OSL, but ţi2 = HI in the syllabary).
CEDILLA_MAP = str.maketrans({"ş": "ṣ", "Ş": "Ṣ", "ţ": "ṭ", "Ţ": "Ṭ"})
FOLDED_SIMPLE = {}
SYLL_NO_CODE = set()     # v14.6 (N12): syllabary names without code point
CATALOGUE_NAMES = set()  # v14.6: every sign_name / osl_form of the catalogue
RESOLVER = None          # v14.6: snn.NameResolver, built in main()


def fold_emphatics(key: str) -> str:
    return key.translate(CEDILLA_MAP)


def x_operator_variants(name: str) -> set:
    """For the narrow, confirmed case where a compound's own attested
    reading IS its own structural name (no deeper phonetic value  see
    project notes), the sign-name operator × may appear in the source ATF
    text as Unicode × or ASCII x. Returns the set of equivalent forms.
    Deliberately NOT applied to ordinary phonetic readings, which never
    contain a structural operator character."""
    variants = {name}
    if '×' in name:
        variants.add(name.replace('×', 'x'))
    if 'x' in name:
        variants.add(name.replace('x', '×'))
    return variants


# ─────────────────────────────────────────────────────────────────────────────
# STAGE 1 — LOAD THE THREE DICTIONARIES
# ─────────────────────────────────────────────────────────────────────────────

def sign_identity(row: dict, registered: set) -> str:
    """v13: name under which a catalogue row is resolved (shared by part 1
    and part 2 of Step 5)."""
    form = row.get("osl_form", "")
    return form if form and form in registered else row["sign_name"]


def load_simple_dict(path: str) -> dict:
    """{normalized_reading: sign_name}, atomic signs only (typePhonetic_Version
    == 'Single Sign Reading'). This already includes the Diri/OGSL fallback
    readings baked into sign_catalogue_v13.csv —no separate lookup needed."""
    d = {}
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    # v14.6 (N12): names of Uruk2 (archaic list) come last, so that an Old
    # Babylonian reading is never taken by an archaic sign name first
    rows.sort(key=lambda r: r.get("sign_source", "") == "Uruk2")
    CATALOGUE_NAMES.clear()
    CATALOGUE_NAMES.update(n for r in rows for n in (r["sign_name"], r.get("osl_form", "")) if n)
    SYLL_NO_CODE.clear()
    SYLL_NO_CODE.update(r["sign_name"] for r in rows
                        if r.get("sign_source", "OSL") != "OSL"
                        and r["typePhonetic_Version"] == "Single Sign Reading"
                        and not r["unicode_id"].strip())
    # v13: names registered as signs of their own (rows without osl_form)
    registered = {r["sign_name"] for r in rows if not r.get("osl_form")}
    if True:
        for row in rows:
            if row["typePhonetic_Version"] != "Single Sign Reading":
                continue
            if not row["phonetic_version"].strip():
                continue
            # v13: a variant that is a registered sign of its own (MAŠ₂,
            # own code point U+12227) is resolved under its own name instead
            # of the parent's (KUN); a purely graphic variant (ASAL₂~a) keeps
            # the parent's name, because ATF does not record the form
            own_name = sign_identity(row, registered)
            for reading in row["phonetic_version"].split("|"):
                reading = reading.strip()
                if reading:
                    d.setdefault(normalize_name(reading), own_name)
    # v14.3: fallback index with ş/ţ folded to ṣ/ṭ (exact keys first)
    FOLDED_SIMPLE.clear()
    for key, name in d.items():
        FOLDED_SIMPLE.setdefault(fold_emphatics(key), name)
    return d


def load_compound_dicts(path: str) -> tuple:
    """Returns (attested_dict, inferred_dict, source_by_form).
    attested_dict:  {normalized_reading: compound_form}
    inferred_dict:  {normalized_reading: compound_form}  (guesses only)
    source_by_form: {compound_form: reading_source}
    Also expands the narrow self-citing-name subset with × / x variants."""
    attested, inferred, source_by_form = {}, {}, {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            cf = row["compound_form"]
            cf_norm = normalize_name(cf)

            if row["reading_status"] == "ATTESTED_DIRECT" and row["PhoneticVersion_Compound"]:
                source_by_form[cf] = row["reading_source"]
                for reading in row["PhoneticVersion_Compound"].split("|"):
                    reading = reading.strip()
                    if not reading:
                        continue
                    r_norm = normalize_name(reading)
                    attested.setdefault(r_norm, cf)
                    # narrow self-citing case: reading IS the compound's own name
                    if r_norm == cf_norm:
                        for variant in x_operator_variants(r_norm):
                            attested.setdefault(variant, cf)

            if row["component_reading_inferred"]:
                r_norm = normalize_name(row["component_reading_inferred"])
                inferred.setdefault(r_norm, cf)

    return attested, inferred, source_by_form



# STAGE 2 LINE PREPROCESSING 




ASCII_DIACRITIC_TABLE = [
    # order impotant: longer/quote-marked forms before the bare digraph
    (r"s'", "ṣ"), (r"S'", "Ṣ"), (r's,', "ṣ"), (r'S,', "Ṣ"),
    (r's"', "š"), (r'S"', "Š"),
    (r"t'", "ṭ"), (r"T'", "Ṭ"), (r't,', "ṭ"), (r'T,', "Ṭ"),
    (r"sz", "š"), (r"SZ", "Š"),
    (r"h,", "h"), (r"H,", "H"),          # v14.6: ASCII ATF h, = ḫ (written h here)
]

AT_MODIFIER_TABLE = [
    ("@x", "×"), ("@+", "+"), ("@\\", "@t"), ("@;", "@g"), ("@/", "@g"),
    ("@|", "&"), ("@#", "@"),
    ("@^", ""), ("@'", ""), ("@.", ""), ("@>", ""), ("@:", ""), ("@<", ""),
]

INLINE_DOLLAR_COMMENT_RE = re.compile(r'\(\$.*?\$\)')
# v14: [ ] < > << >> are NOT removed here any more; they are read as
# editorial states in editorial_segments()
UNWANTED_GLYPHS_RE = re.compile(r'["*?!;]|⌜|⌝|#')      # v14.6: ';' too


def preprocess_line(raw: str) -> str:
    """line cleanup only.
    Order important: ASCII diacritics, @-modifiers,the general unwanted-glyph strip,"""
    line = raw

    # inline ($ ... $) structural comments: remove
    line = INLINE_DOLLAR_COMMENT_RE.sub('', line)
    # v14.8 (T6): <(...)> is IMPLICIT text of the editor (what a ditto sign
    # MIN repeats, MIN<(gu-un ni-sa-nu)>): not written on the tablet, removed
    line = re.sub(r'<\([^<>]*?\)>', ' ', line)
    # v14.6 (T2): glosses {{...}} are signs written on the tablet: read as
    # normal text (the language shift %a inside is skipped later)
    line = line.replace('{{', ' ').replace('}}', ' ')
    # v14.6 (T3): a bracket group that stands alone, (x) or (...), is not a
    # qualifier: its brackets are dropped
    # (v14.7: not after + . % & ×: |(ŠIR.LU.SU)%(ŠIR.LU.SU)|)
    line = re.sub(r'(?<![\w|)\]⸣#!?*}+.%&×])\(([^()]*)\)', r'\1', line)
    # v14.6 (T1): '.' inside |...| belongs to the compound, not to the word
    line = re.sub(r'\|[^|\s]+\|', lambda m: m.group(0).replace('.', '+'), line)
    line = protect_bracket_spaces(line)

    for old, new in ASCII_DIACRITIC_TABLE:
        line = line.replace(old, new)
    for old, new in AT_MODIFIER_TABLE:
        line = line.replace(old, new)

    # combining-diacritic folding
    line = line.replace('g̃', 'g').replace('ḫ', 'h')

    line = re.sub(r'\.\.\.+', '…', line)          # ellipsis
    line = UNWANTED_GLYPHS_RE.sub('', line)       # damage,collation,editorial flags
    line = re.sub(r'⸢|⸣', '', line)
    line = re.sub(r'\s+', ' ', line).strip()

    # x(A.B) -> x(A+B) : disambiguation-parenthesis dot -> plus, so the
    # tokenizer's dot-splitting doesn't misread the qualifier itself
    def _fix_paren(m):
        return m.group(0).replace('.', '+')
    line = re.sub(r'\([^()]*\.[^()]*\)', _fix_paren, line)

    return line


MARKS = ("<<", ">>", "<", ">", "[", "]", "_")

# v14.6 (T1): a space inside (...) does not cut a word: MIN(gu za)
NBSP = "\u2063"   # invisible separator: not matched by \s


def protect_bracket_spaces(line: str) -> str:
    out, depth = [], 0
    for ch in line:
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth = max(0, depth - 1)
        out.append(NBSP if ch == " " and depth > 0 else ch)
    return "".join(out)


def mark_parts(word: str, state: dict) -> tuple:
    """v14: read the editorial marks of one ATF word WITHOUT cutting the word.
    The word is split into parts exactly like split_word_into_parts() would
    split the clean word ('-' and '.'), and every part gets the flags
    {'logo', 'restored', 'supplied', 'superfluous'} that are active on any of
    its characters. The state dict carries open marks to the next word of
    the same line (_iti udru u4_, [ki-ib-ra-tim]). Returns
    (clean_word, [flags of part 0, flags of part 1, ...]); parts that consist
    only of marks are dropped."""
    parts, flags_list, seps = [], [], []
    buf, active, sep_before = "", {}, ""

    def close_part(sep):
        nonlocal buf, active, sep_before
        if buf:
            if parts:
                seps.append(sep_before or "-")
            parts.append(buf)
            flags_list.append(active)
        buf, active = "", {}
        sep_before = sep

    i = 0
    while i < len(word):
        two, ch = word[i:i + 2], word[i]
        if two in ("<<", ">>"):
            state["superfluous"] = two == "<<"; i += 2; continue
        if ch in "<>":
            state["supplied"] = ch == "<"; i += 1; continue
        if ch in "[]":
            state["restored"] = ch == "["; i += 1; continue
        if ch == "_":
            state["logo"] = not state["logo"]; i += 1; continue
        if ch in "-.:":                     # v14.6: ':' like '.'
            close_part(ch); i += 1; continue
        buf += ch
        for k, v in state.items():          # union of flags over the part
            if v:
                active[k] = True
        i += 1
    close_part("")
    clean = parts[0] if parts else ""
    for sep, part in zip(seps, parts[1:]):
        clean += sep + part
    return clean, flags_list


def union_flags(flags_list: list, span: tuple) -> dict:
    out = {}
    for f in flags_list[span[0]:span[1]]:
        out.update(f)
    return out


def editorial_label(flags: dict) -> str:
    return ",".join(k for k in ("restored", "supplied", "superfluous") if flags.get(k))


DETERMINATIVE_RE = re.compile(r'\{[^{}]*\}')


def strip_determinatives(word: str) -> tuple:
    """Determinatives ({d}, {ki}, {giš}...) are grammatical classifiers,
    not signs to be phonetically resolved themselves. Returns
    (word_without_determinatives, list_of_determinatives_found).

    A determinative sitting strictly between two other signs with no
    existing hyphen/dot on either side (e.g. 'gal{d}la') is replaced with
    a hyphen, not deleted outright deleting it would silently fuse the
    surrounding signs into a phantom sequence that never existed in the
    source ('gal' + 'la' to 'galla'). Where a separator already exists
    immediately adjacent, no extra hyphen is inserted."""
    found = DETERMINATIVE_RE.findall(word)

    def _replace(m):
        start, end = m.span()
        before_ok = start == 0 or word[start - 1] in "-. "
        after_ok = end == len(word) or word[end] in "-. "
        return "" if (before_ok or after_ok) else "-"

    cleaned = DETERMINATIVE_RE.sub(_replace, word)
    return cleaned, found

# STAGE 3 — TOKENIZATION

_LRVS_EXCEPTION = re.compile(r'^[lrvs]e?\??\.')


def split_word_into_parts(word: str) -> tuple:
    """Splits one space-delimited word on both '-' and '.' together,
    preserving the original separators so a matched span can be
    reconstructed byte-for-byte from the source text."""
    pieces = re.split(r'([-.:])', word)        # v14.6: ':' like '.' 
    parts = pieces[0::2]
    seps = pieces[1::2]
    return parts, seps


def join_span(parts: list, seps: list, i: int, j: int) -> str:
    """Reconstructs the original substring covering parts[i:j], including
    its original separators, exactly as it appeared in the source word."""
    out = []
    for k in range(i, j):
        out.append(parts[k])
        if k < j - 1:
            out.append(seps[k])
    return "".join(out)


def tokenize_word(word: str, attested_dict: dict, inferred_dict: dict) -> list:
    """Returns a list of dicts: {text, resolved, kind, confidence, source}.
    'kind' is 'compound' or 'atomic_candidate' (single-sign resolution
    happens later, in resolve_atomic). Two full passes over the whole word:
    pass 1 (attested) must exhaust every position before pass 2 (inferred)
    is tried anywhere, so a synthesised guess can never pre-empt a real
    attested match starting a little further along the same word."""
    lrvs_prefix = ""
    m = _LRVS_EXCEPTION.match(word)
    if m:
        lrvs_prefix = m.group(0)
        word = word[len(lrvs_prefix):]
        if not word:
            return [{"text": lrvs_prefix, "kind": "atomic_candidate"}]

    parts, seps = split_word_into_parts(word)
    n = len(parts)
    # state: None = unresolved, else the finished token dict
    slots = [None] * n
    # v15.0: no merging of spans of several readings (graphemic workflow)
    i = 0 if MERGE_READING_SPANS else n
    while i < n:
        if slots[i] is not None:
            i += 1
            continue
        matched = False
        for j in range(n, i, -1):
            if j - i < 2:
                continue
            span_text = join_span(parts, seps, i, j)
            norm = normalize_name(span_text)
            if norm in attested_dict and attested_dict[norm] not in PLACEHOLDER_FORMS:
                cf = attested_dict[norm]
                slots[i] = {"text": span_text, "resolved": cf, "kind": "compound",
                            "confidence": "attested", "span": (i, j)}
                for k in range(i + 1, j):
                    slots[k] = "consumed"
                i = j
                matched = True
                break
        if not matched:
            i += 1

    # PASS 2 (v15.0: only with USE_INFERRED)
    i = 0 if USE_INFERRED else n
    while i < n:
        if slots[i] is not None:
            i += 1
            continue
        matched = False
        for j in range(n, i, -1):
            if j - i < 2:
                continue
            if any(slots[k] is not None for k in range(i, j)):
                continue  # would overlap an attested match — never allowed
            span_text = join_span(parts, seps, i, j)
            norm = normalize_name(span_text)
            if norm in inferred_dict and inferred_dict[norm] not in PLACEHOLDER_FORMS:
                cf = inferred_dict[norm]
                slots[i] = {"text": span_text, "resolved": cf, "kind": "compound",
                            "confidence": "inferred", "span": (i, j)}
                for k in range(i + 1, j):
                    slots[k] = "consumed"
                i = j
                matched = True
                break
        if not matched:
            i += 1

    # remaining unresolved single positions -> atomic candidates
    tokens = []
    i = 0
    while i < n:
        if slots[i] is None:
            tokens.append({"text": parts[i], "kind": "atomic_candidate",
                           "span": (i, i + 1)})
            i += 1
        elif slots[i] == "consumed":
            i += 1  # already emitted as part of a compound span
        else:
            tokens.append(slots[i])
            i += 1
    if lrvs_prefix:
        # v14: spans are relative to the word after the prefix
        for t in tokens:
            if "span" in t:
                t["span"] = (t["span"][0] + 1, t["span"][1] + 1)
        tokens.insert(0, {"text": lrvs_prefix, "kind": "atomic_candidate",
                          "span": (0, 1)})
    return tokens


NAME_INDEX = {}   # v14: normalised sign name -> (canonical name, kind)

# v14.4 (fix P08a): compound forms of the catalogue with a placeholder
# component (X, O, ? instead of a code point, e.g. |NA₂.X| = ni-ir). A span of
# SEVERAL readings (ni-ir) is not merged into such a compound: every reading
# is resolved as a sign of its own (ni + ir). A single reading (zimbir) is
# still matched; Step 5.2 then stores the placeholder without a code.
PLACEHOLDER_FORMS = set()


def load_placeholder_forms(catalogue_path: str) -> set:
    out = set()
    with open(catalogue_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if r["sign_structure"] == "compound" and r["compound_form"]:
                uid = r["unicode_id"].replace(" [unverified]", "").strip()
                if not re.fullmatch(r"U\+[0-9A-F]{4,6}", uid):
                    out.add(r["compound_form"])
    return out


def build_name_index(catalogue_path: str) -> dict:
    """v14: every sign name of the catalogue (simple signs under the same
    identity as load_simple_dict, parent names, compound forms) so that a
    sign NAME written in ATF (DU, SU3@g, |LAGABxTIL|, qualifier in brackets)
    can be resolved directly."""
    with open(catalogue_path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    registered = {r["sign_name"] for r in rows if not r.get("osl_form")}
    index = {}
    for r in rows:
        if r["typePhonetic_Version"] == "Single Sign Reading":
            index.setdefault(normalize_name(sign_identity(r, registered)),
                             (sign_identity(r, registered), "atomic"))
    for r in rows:
        if r["typePhonetic_Version"] == "Single Sign Reading":
            index.setdefault(normalize_name(r["sign_name"]), (r["sign_name"], "atomic"))
        elif r["sign_structure"] == "compound" and r["compound_form"]:
            index.setdefault(normalize_name(r["compound_form"]), (r["compound_form"], "compound"))
    return index


ATF_TIMES_RE = re.compile(r"(?<=[A-Z0-9₀-₉)@])x(?=[A-Z(|])")


def lookup_sign_name(name: str):
    """v14: ATF sign name -> (canonical, kind) or None. ATF writes the
    operator × as 'x' and the qualifier dot as '+' (see preprocess_line)."""
    candidates = [name, name.replace("+", "."), ATF_TIMES_RE.sub("×", name),
                  ATF_TIMES_RE.sub("×", name.replace("+", "."))]
    for cand in candidates:
        for key in (normalize_name(cand), normalize_name("|" + cand.strip("|") + "|")):
            if key in NAME_INDEX:
                return NAME_INDEX[key]
    if RESOLVER is None:
        return None
    # v14.6 N1-N8: the normalized key, then the @aka / @pname of osl.asl;
    # N10: a name in capitals that is a reading (MUŠ2, GAG, US2)
    hits = [RESOLVER.name(name), RESOLVER.alias(name), RESOLVER.value(name)]
    for hit in hits:
        if hit and normalize_name(hit) in NAME_INDEX:
            return NAME_INDEX[normalize_name(hit)]
    # v14.6 N9 / N10: a sequence of known signs (|GIŠ+TUG2| = GIŠ + TUG₂);
    # v14.7: also the OSL name found for it (nanna -> |ŠEŠ.KI| = ŠEŠ + KI)
    for cand in [name] + [h for h in hits if h]:
        comps = RESOLVER.components(cand)
        if comps and all(normalize_name(c) in NAME_INDEX for c in comps):
            return " + ".join(NAME_INDEX[normalize_name(c)][0] for c in comps), "sequence"
    # a sign of the catalogue without readings and without code point
    # (SUKUD, |KASKAL.LAK764|): identified, Step 5.2 lists it in the warnings
    for hit in hits:
        if hit and hit in CATALOGUE_NAMES:
            return hit, "atomic"
    return None


def lookup_osl_value(reading: str):
    """v14.6 N13: a reading in no dictionary -> the only OSL sign that has it
    as @v value, if this sign is in the catalogue. Returns (name, kind) or None."""
    if RESOLVER is None:
        return None
    hit = RESOLVER.value(reading)
    if hit and normalize_name(hit) in NAME_INDEX:
        return NAME_INDEX[normalize_name(hit)]
    return None


QUALIFIER_RE = re.compile(r"^(.+?)\((.+)\)$")


def resolve_single_piece(text: str, simple_dict: dict, attested_dict: dict,
                          source_by_form: dict) -> tuple:
    """Returns (resolved_name, token_kind, source). Priority is simple_dict
    FIRST, attested_dict only as a fallback  confirmed necessary on real
    data: 'u3' has both an ordinary atomic reading (|IGI.DIB|) and an
    unrelated attested DIRI compound reading (|IGI.LU|) for the exact same
    string, and the common syllable use must win by default, not the rare
    compound one. This applies to every single, un-hyphenated piece,
    whether it is a whole bare word (n==1) or a leftover piece inside a
    longer hyphenated word that PASS 1/2 left untouched.

    The broken-text marker '…' is checked FIRST, before either
    dictionary, and short-circuits straight to token_kind='broken'. This
    matters specifically for a piece like the '…' in '…-ka-du' (from ATF
    '[...]-ka-du'): the whole-word check in process_atf_text only ever
    sees a lone bare '…', never one embedded inside a longer hyphenated
    word, so without this second check here too, that piece would reach
    simple_dict and hit the same coincidental 'xxx' collision.

    'source' is always one of OSL/DIRI/OGSL/SYLLABARY_CM (looked up the
    same way as any other compound match) or empty  never a separate,
    made-up label for this fallback path."""
    if is_broken_marker(text):
        return text, "broken", ""
    # v14: unreadable sign, numerals inside words, bare digits
    # v14.6: also x| and |x (a pipe left by a broken compound)
    if text.lower().strip("|") in ("x", "(x)"):
        return "X", "unreadable", ""
    # v14.6: editorial alternative a/b (ša/ta): no decision of the scribe
    if "/" in text and not re.fullmatch(r"\d+/\d+(\(.+\))?", text):
        return text, "alternative", ""
    if is_numeral(text) or re.fullmatch(r"\d+(/\d+)?", text) or \
            re.fullmatch(r"[n\d+/]+\([^()]+\)", text):      # n+1(aš), 1/2
        return text, "numeral", ""
    # v14: qualified reading reading(SIGN): the sign in brackets decides
    # (sign names are written in capitals or between pipes)
    m = QUALIFIER_RE.match(text)
    if m and (m.group(2)[:1].isupper() or m.group(2).startswith("|")):
        hit = lookup_sign_name(m.group(2))
        if hit:
            return hit[0], hit[1], "QUALIFIER"
        return text, "unresolved", ""
    # v14.6: SIGN(lower-case gloss), e.g. MIN(gu za) of the lexical lists:
    # the sign before the brackets is what is written
    if m and m.group(1)[:1].isupper() and not m.group(2)[:1].isupper():
        hit = lookup_sign_name(m.group(1))
        if hit:
            return hit[0], hit[1], "QUALIFIER"
    norm = normalize_name(text)
    # v14.6 N12: a syllabary name without code point does not hide the
    # attested reading of an OSL compound (babila₂ -> |KA₂.AN.RA|)
    if norm in simple_dict and simple_dict[norm] in SYLL_NO_CODE and norm in attested_dict:
        cf = attested_dict[norm]
        return cf, "compound", source_by_form.get(cf, "")
    if norm in simple_dict:
        return simple_dict[norm], "atomic", ""
    if norm in attested_dict:
        cf = attested_dict[norm]
        return cf, "compound", source_by_form.get(cf, "")
    # v14.3: fallback for ş/ţ (syllabaries) vs ṣ/ṭ (ATF)
    folded = fold_emphatics(norm)
    if folded in FOLDED_SIMPLE:
        return FOLDED_SIMPLE[folded], "atomic", ""
    # v14: a sign NAME written in ATF (capitals or pipes)
    if text[:1].isupper() or text.startswith("|"):
        hit = lookup_sign_name(text)
        if hit:
            return hit[0], hit[1], ""
    # v14.6 N13: the @v values of osl.asl (only one sign has the reading)
    hit = lookup_osl_value(text)
    if hit:
        return hit[0], hit[1], "OSL_VALUE"
    return text, "unresolved", ""


# ─────────────────────────────────────────────────────────────────────────────
# STAGE 4 — PROCESS ONE ATF FILE
# ─────────────────────────────────────────────────────────────────────────────

NUMERAL_RE = re.compile(r"^n?\d*(/\d+)?\([\w@'~]+\)$", re.UNICODE)
NUMERAL_PART = r"(\(?n\)?|\d+(/\d+)?)(\([\w@'~]+\))?"
NUMERAL_SUM_RE = re.compile(NUMERAL_PART + r"(\+" + NUMERAL_PART + r")+(\+…)?", re.UNICODE)
SEXAGESIMAL_RE = re.compile(r"\d+(:\d+)+")


def is_broken_marker(word: str) -> bool:
    """The collapsed ellipsis '…' marks text broken/missing on the tablet
    (from ATF '[...]'), not an unidentified sign. It must never reach the
    dictionaries at all: the sign catalogue happens to contain a real,
    unrelated catalogue entry (sign name 'xxx', a placeholder for an
    undeciphered sign) whose own attested reading is literally the string
    '…', a coincidental character collision confirmed on real data. Without
    this check, every broken-text marker silently resolved to that
    placeholder sign instead of being recognised as broken text."""
    return word == "…"


def is_numeral(word: str) -> bool:
    """ATF numerals ('1(disz)', '1/2(disz)', 'n(iku)', '5(gesz2@c)') are a
    counting-system notation, not phonetic sign content, and are never
    looked up in the sign dictionaries. 'n' alone is the ORACC convention
    for an indeterminate/illegible quantity."""
    # v14.6 (T5): numbers joined by '+' (1(diš)+n, 2(u)+3(diš)) and the
    # sexagesimal notation of the editor (1:30, 2:7:30)
    return word == "n" or bool(NUMERAL_RE.match(word)) or \
        bool(NUMERAL_SUM_RE.fullmatch(word)) or bool(SEXAGESIMAL_RE.fullmatch(word))


# ─────────────────────────────────────────────────────────────────────────────

def find_p_number(text: str) -> str:
    m = re.search(r'&\s*(P\d+)', text)
    return m.group(1) if m else "UNKNOWN"


def split_tablets(text: str) -> list:
    """v14.1: one ATF file may hold many tablets (e.g. the merged OBP.atf).
    Split it into blocks, one per '&P...' header line, so that every tablet
    gets its own p_number. A file with one tablet gives one block."""
    starts = [m.start() for m in re.finditer(r'(?m)^&\s*P\d+', text)]
    if len(starts) <= 1:
        return [text]
    return [text[a:b] for a, b in zip(starts, starts[1:] + [len(text)])]


# v15.0: surface and column of a line, read exactly as the gold standard
# reads them (goldlib.iter_text_lines), so that line_ref is the same on both
# sides: '@obverse' -> obv, '@column 2' -> column 2, '@tablet' keeps the
# surface. line_ref = first three letters of the surface : column : line.
SURFACE_TAGS = ("obverse", "reverse", "left", "right", "top", "bottom", "edge", "seal",
                "envelope", "tablet", "case", "surface", "fragment", "object", "prism",
                "face", "docket")


def update_position(at_line: str, surface: str, column: str) -> tuple:
    tag = at_line[1:].split()[0] if len(at_line) > 1 else ""
    if tag in SURFACE_TAGS:
        if tag in ("tablet", "envelope", "case", "object"):
            surface = tag if tag not in ("tablet", "object") else surface
        else:
            surface = at_line[1:].strip()
        column = ""
    elif tag == "column":
        column = at_line.split(None, 1)[1].strip() if " " in at_line else ""
    return surface, column


def process_atf_text(text: str, simple_dict: dict, attested_dict: dict,
                      inferred_dict: dict, source_by_form: dict,
                      token_rows: list, txt_lines: list, missing: dict) -> None:
    p_number = find_p_number(text)
    word_counter = 0
    # v13: meaning of _..._ depends on the base language of the text
    m_lang = re.search(r'#atf:\s*lang\s+(\S+)', text)
    base_lang = m_lang.group(1).lower() if m_lang else ""
    region_label = "akkadian" if base_lang.startswith("sux") else "sumerogram"

    surface, column = "", ""          # v15.0: position of the line (line_ref)
    for raw_line in text.splitlines():
        line = raw_line.rstrip("\n")
        if line.rstrip().startswith("@"):
            surface, column = update_position(line.rstrip(), surface, column)
            continue
        if not line.strip() or re.match(r'^([&#@$>]|\|\|)', line.strip()):
            continue
        m = re.match(r'^(\S+)\s+(.*)', line)
        if not m:
            continue
        line_num, content = m.group(1), m.group(2).strip()
        if not content:
            continue
        line_ref = f"{(surface or 'obverse')[:3]}:{column}:{line_num.rstrip('.')}"

        cleaned = preprocess_line(content)
        plain = re.sub(r"[_\[\]<>]", "", cleaned).replace(NBSP, " ")   # txt mirror without marks
        txt_lines.append(f"{line_num}\t{plain}")
        state = {"logo": False, "restored": False, "supplied": False,
                 "superfluous": False}   # all regions closed at line start

        for raw_word in cleaned.split(" "):
            if not raw_word:
                continue
            if raw_word in ("&",):
                continue         # v13: column separator, not a token
            # v14.2: ATF markup of lexical lists is not a word:
            # %a / %s / %sux ... = language shift, '=' = column separator,
            # '~' = repetition mark of bilingual lists
            if raw_word in ("=", "~") or re.fullmatch(r"%[a-z][a-z0-9-]*", raw_word):
                continue
            # v14.6: a word of marks only ($, /, ', :, %) is not a token
            if re.fullmatch(r"[$/'%:,()\u2063]+", raw_word):
                continue
            raw_word = raw_word.replace(NBSP, " ")
            # v14: determinatives first (also restored ones), then marks
            no_det, dets = strip_determinatives(raw_word)
            det_str = ";".join(d.strip("{}").strip("[]<>_") for d in dets)
            word, part_flags = mark_parts(no_det, state)
            # drop empty pieces left by adjacent determinatives
            word = re.sub(r"[-.:]{2,}", "-", word).strip("-.:")
            if not word:
                continue  # a bare determinative with nothing else - nothing to tokenize
            if len(re.split(r"[-.:]", word)) != len(part_flags):
                part_flags = [union_flags(part_flags, (0, len(part_flags)))] * \
                    len(re.split(r"[-.:]", word))      # safety: keep alignment
            word_counter += 1
            word_id = f"{p_number}_{word_counter}"
            whole = union_flags(part_flags, (0, len(part_flags)))
            region = region_label if whole.get("logo") else ""
            editorial = editorial_label(whole)
            if True:
                if is_broken_marker(word):
                    token_rows.append({
                        "p_number": p_number, "line_num": line_num, "line_ref": line_ref, "word_id": word_id,
                        "raw_atf_token": word, "resolved_name": word,
                        "token_kind": "broken", "confidence": "", "source": "",
                        "determinative": det_str, "underscore_region": region,
                        "editorial_state": editorial,
                    })
                    continue

                if is_numeral(word):
                    token_rows.append({
                        "p_number": p_number, "line_num": line_num, "line_ref": line_ref, "word_id": word_id,
                        "raw_atf_token": word, "resolved_name": word,
                        "token_kind": "numeral", "confidence": "", "source": "",
                        "determinative": det_str, "underscore_region": region,
                        "editorial_state": editorial,
                    })
                    continue

                for tok in tokenize_word(word, attested_dict, inferred_dict):
                    tf = union_flags(part_flags, tok.get("span", (0, len(part_flags))))
                    region = region_label if tf.get("logo") else ""
                    editorial = editorial_label(tf)
                    if tok["kind"] == "compound":
                        token_rows.append({
                            "p_number": p_number, "line_num": line_num, "line_ref": line_ref, "word_id": word_id,
                            "raw_atf_token": tok["text"], "resolved_name": tok["resolved"],
                            "token_kind": "compound", "confidence": tok["confidence"],
                            "source": source_by_form.get(tok["resolved"], "") if tok["confidence"] == "attested" else "",
                            "determinative": det_str, "underscore_region": region,
                        "editorial_state": editorial,
                        })
                    else:
                        resolved, kind, source = resolve_single_piece(tok["text"], simple_dict, attested_dict, source_by_form)
                        if kind == "unresolved":
                            missing[normalize_name(tok["text"])] = missing.get(normalize_name(tok["text"]), 0) + 1
                        token_rows.append({
                            "p_number": p_number, "line_num": line_num, "line_ref": line_ref, "word_id": word_id,
                            "raw_atf_token": tok["text"], "resolved_name": resolved,
                            "token_kind": kind,
                            "confidence": "attested" if kind in ("atomic", "compound", "sequence") else "",
                            "source": source,
                            "determinative": det_str, "underscore_region": region,
                        "editorial_state": editorial,
                        })


# MAIN


def main(atf_folder: str):
    print(f"[INFO] Loading dictionaries")
    simple_dict = load_simple_dict(INPUT_CATALOGUE)
    attested_dict, inferred_dict, source_by_form = load_compound_dicts(INPUT_COMPOUND_TABLE)
    NAME_INDEX.update(build_name_index(INPUT_CATALOGUE))   # v14
    # v14.6: resolver of the normalized names (catalogue names first, then OSL)
    global RESOLVER
    if Path(INPUT_OSL).exists():
        RESOLVER = snn.NameResolver([c for c, _ in NAME_INDEX.values()],
                                    snn.load_osl_aliases(INPUT_OSL),
                                    snn.load_osl_values(INPUT_OSL))
        print(f"  v14.6 normalized names: {len(RESOLVER.by_key)} keys ({INPUT_OSL.name})")
    else:
        print(f"  [WARN] {INPUT_OSL} not found: rules N8 and N13 are off")
    PLACEHOLDER_FORMS.update(load_placeholder_forms(INPUT_CATALOGUE))   # v14.4
    print(f"  compound forms with a placeholder component: {len(PLACEHOLDER_FORMS)}")
    print(f"  sign-name index: {len(NAME_INDEX)} names")
    print(f"  simple_dict: {len(simple_dict)} readings")
    print(f"  attested_compound_dict: {len(attested_dict)} readings")
    print(f"  inferred_compound_dict: {len(inferred_dict)} readings")

    Path(OUTPUT_TXT_DIR).mkdir(parents=True, exist_ok=True)
    
    src = Path(atf_folder)
    atf_files = [src] if src.is_file() else sorted(src.glob("**/*.atf"))   # v14.2: one file or a folder
    print(f"[INFO] {len(atf_files)} ATF file(s) found in {atf_folder}")

    all_token_rows = []
    missing = {}

    for atf_path in atf_files:
        file_text = atf_path.read_text(encoding="utf-8")
        blocks = split_tablets(file_text)
        for text in blocks:
            p_number = find_p_number(text)
            txt_lines = []
            process_atf_text(text, simple_dict, attested_dict, inferred_dict,
                              source_by_form, all_token_rows, txt_lines, missing)
            txt_path = Path(OUTPUT_TXT_DIR) / f"{p_number}.txt"
            txt_path.write_text("\n".join(txt_lines) + "\n", encoding="utf-8")
        if len(blocks) == 1:
            print(f"  [OK] {atf_path.name} -> {p_number}.txt")
        else:
            print(f"  [OK] {atf_path.name}: {len(blocks)} tablets")

    with open(OUTPUT_TOKENS_CSV, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TOKENS_FIELDNAMES)
        w.writeheader()
        w.writerows(all_token_rows)
    print(f"\n[RESULT] {len(all_token_rows)} token rows -> {OUTPUT_TOKENS_CSV}")

    if missing:
        with open(OUTPUT_WARNINGS_CSV, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["normalized_token", "count"])
            for tok, cnt in sorted(missing.items(), key=lambda x: -x[1]):
                w.writerow([tok, cnt])
        print(f"[WARNINGS] {len(missing)} unique unresolved tokens -> {OUTPUT_WARNINGS_CSV}")

    n_compound = sum(1 for r in all_token_rows if r["token_kind"] == "compound")
    n_atomic = sum(1 for r in all_token_rows if r["token_kind"] == "atomic")
    n_unresolved = sum(1 for r in all_token_rows if r["token_kind"] == "unresolved")
    n_unreadable = sum(1 for r in all_token_rows if r["token_kind"] == "unreadable")
    print(f"  unreadable (x): {n_unreadable}")
    for k in ("sequence", "alternative"):                     # v14.6
        print(f"  {k}: {sum(1 for r in all_token_rows if r['token_kind'] == k)}")
    print(f"  resolved by OSL value (N13): "
          f"{sum(1 for r in all_token_rows if r['source'] == 'OSL_VALUE')}")
    print(f"\n  compound: {n_compound}, atomic: {n_atomic}, unresolved: {n_unresolved}")



if __name__ == "__main__":
    import sys
    atf_dir = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_ATF)
    if not Path(atf_dir).exists():
        sys.exit(f"[ERROR] ATF file or folder not found: {atf_dir}\n"
                 f"        give it as argument: python3 {Path(__file__).name} <atf_file_or_folder>")
    main(atf_dir)
