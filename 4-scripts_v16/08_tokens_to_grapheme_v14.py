#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 08_tokens_to_grapheme_v14.py (= 2_txt_to_grapheme_v14.py)
Description: Workflow Stage 1, Step 5 (part 2). atf_tokens.csv -> grapheme.csv
             (one row per sign occurrence) + warnings_grapheme.csv.
             v13 changes (everything else as in v12):
             1. Simple signs are looked up under the same identity as in
                part 1 v13: a registered variant under its own name (MAŠ₂ ->
                U+12227), otherwise under the parent name; parent names stay
                available as a fallback key.
             2. sign_type uses the new column 'underscore_region' of
                atf_tokens.csv: 'sumerogram' -> LOGO, 'akkadian' -> SYLL;
                only tokens outside underscores keep the letter-case rule
                (still an open question for Sumerian texts).
             v14 changes (on top of v13):
             3. New column 'editorial_state' copied from atf_tokens.csv
                (restored / supplied / superfluous): rows are kept, Stage 2
                decides whether to count them.
             4. token_kind 'unreadable' (x) is skipped like 'broken': an
                unreadable sign has no identity and no reading.
             v14.2 changes:
             5. Default input: the whole OB corpus (practiceOBP_all.atf) and
                ONE CDLI catalogue CSV for the metadata
                (allOBP_metadata_16911.csv); a folder of artifacts_*.csv
                files is still accepted.
             6. The fallback metadata reader (ATF header lines) splits a file
                with many tablets at its '&P...' lines.
             v14.4 changes:
             7. sign_type of simple signs is decided BY LANGUAGE AND CONTEXT
                with the rules of the gold standard (08a_function_layer.py,
                08b_goldlib.py): Sumerian verbal prefixes, roots, suffixes,
                divine names, Akkadian words inside Sumerian texts, _..._,
                gloss, lexical classifiers. The letter-case rule is only a
                fallback (language of the tablet unknown, or token not
                aligned with the gold-rule signs).
             8. New columns: sign_function (LOGO / SYLL / DET / NUM /
                UNCLEAR, for every row, compounds included), function_rule,
                function_needs_check, line_ref (side:column:line).
             Uses sign_catalogue_v13.csv, atf_tokens.csv from part 1 v14,
             osl.asl and the ATF text (for the function rules).
             v14.6 changes (normalization of sign names, see 07 v14.6):
             9. token_kind 'sequence' (a qualifier or sign name that is a
                sequence of known signs, resolved_name 'GIŠ + TUG₂'): one row
                per sign, is_compound COMPOUND, component_position 1, 2 ...,
                the code point of every sign from the catalogue.
             10. token_kind 'alternative' (editorial a/b) is skipped like
                 'unreadable': the editor did not decide which sign it is.
Version: 14.6

"""

import csv
import re
from pathlib import Path
from collections import defaultdict

# v14.4: gold function rules (08a_function_layer.py + 08b_goldlib.py in this folder)
import importlib.util as _ilu
import sys as _sys


def _load_helper(module_name: str, file_name: str):
    """Load a helper script of this folder whose file name starts with a
    digit (08a_..., 08b_...), which a plain 'import' cannot do."""
    path = Path(__file__).resolve().parent / file_name
    spec = _ilu.spec_from_file_location(module_name, path)
    module = _ilu.module_from_spec(spec)
    _sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


fl = _load_helper("function_layer", "08a_function_layer.py")


# CONFIGURATION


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
# v14.2: whole OB corpus and its CDLI catalogue export (one CSV, 16,911 rows)
DEFAULT_ATF = INPUTDATA / "1.downloadCorpusATF" / "OBP_full" / "practiceOBP_all.atf"
DEFAULT_META = INPUTDATA / "1.downloadCorpusATF" / "OBP_full" / "allOBP_metadata_16911.csv"

INPUT_CATALOGUE = OUT / "step4" / "sign_catalogue_v13.csv"
# v14.4: osl.asl for the gold function rules (08a_function_layer.py)
INPUT_OSL = UA / "6_osl.asl"
INPUT_TOKENS = OUTPUT_DIR / "atf_tokens.csv"
OUTPUT_GRAPHEME = OUTPUT_DIR / "grapheme.csv"
OUTPUT_WARNINGS = OUTPUT_DIR / "warnings_grapheme.csv"

GRAPHEME_FIELDS = [
    "unicode_id", "sign_grapheme", "sign_trlitScien", "sign_phonetic",
    "sign_translation", "sign_type", "is_compound", "component_position",
    "word_id", "confidence", "source",
    "artifact_id", "corpus_id", "genre_name", "provenance", "modern",
    "archaeological_context", "period_index", "period_dates", "languages",
    "is_school_text", "genre_uncertain", "period_uncertain", "provenience_uncertain",
    "editorial_state",
    # v14.4: function by language and context (same rules as the gold standard)
    "sign_function", "function_rule", "function_needs_check", "line_ref",
]

# STAGE 1  LOAD sign_catalogue_v13.csv (formerly allograph_all)

CODE_POINT_RE = re.compile(r"^U\+[0-9A-F]{4,6}( \[unverified\])?$")


def is_code_point(value: str) -> bool:
    """v14.5: True only for a real code point (U+12000, also 'U+12550
    [unverified]'); False for the placeholders X, O, ? of osl.asl and for ''."""
    return bool(CODE_POINT_RE.match(value.strip()))



def load_sign_lookup(path: str) -> tuple:
    """
    Returns (atomic_lookup, compound_components).
    atomic_lookup:       {sign_name: {unicode_id, sign_grapheme, unicodeTrLit}}
                          only rows with sign_structure in ('atomic',
                          'atomic_with_decompositions') or syllabary-only
                          simple signs  one canonical row per name.
    compound_components: {compound_form: [(position, unicode_id, sign_grapheme), ...]}
                          sorted by component_position.
    """
    atomic_lookup = {}
    compound_raw = defaultdict(list)

    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    # v13: same sign identity as part 1 (registered variants under own name)
    registered = {r["sign_name"] for r in rows if not r.get("osl_form")}
    parent_fallback = {}
    own_row = {}          # v14.5 (fix P15)
    # v14.5 (fix P06): one compound form can be listed under several entries
    # of osl.asl (|AŠ.AŠ| as a @sign and as a @form of another sign). Only the
    # components of the FIRST entry are used; before, the components of all
    # entries were appended, so |AŠ.AŠ| got 4 components instead of 2.
    first_entity = {}
    if True:
        for row in rows:
            if row["sign_structure"] == "compound":
                cf = row["compound_form"]
                entity = (row["sign_name"], row.get("osl_form", ""))
                if first_entity.setdefault(cf, entity) != entity:
                    continue
                pos = int(row["component_position"]) if row["component_position"] else 0
                uid, glyph = row["unicode_id"], row["sign_grapheme"]
                # v14.5 (fix P07): a placeholder of osl.asl (X, O, ?) is not a
                # code point: the component is kept, but without a code
                if not is_code_point(uid):
                    uid, glyph = "", ""
                compound_raw[cf].append((pos, uid, glyph))
            elif row["typePhonetic_Version"] == "Single Sign Reading":
                form = row.get("osl_form", "")
                # v14.5 (fix P15): the sign's OWN row (no osl_form) gives the
                # code point of a registered name. Before, the first row won,
                # and a @form row of ANOTHER sign with an inherited code came
                # first for 30 names: da -> U+12009 (A₂) instead of U+12055
                # (DA), ri, nam, u, kal ... (74,102 rows of grapheme.csv)
                if not form and row["sign_name"] not in own_row:
                    own_row[row["sign_name"]] = {
                        "unicode_id": row["unicode_id"],
                        "sign_grapheme": row["sign_grapheme"],
                        "unicodeTrLit": row["unicodeTrLit"]}
                name = form if form and form in registered else row["sign_name"]
                # the parent name is kept as a fallback key (second pass)
                parent_fallback.setdefault(row["sign_name"], {
                    "unicode_id": row["unicode_id"],
                    "sign_grapheme": row["sign_grapheme"],
                    "unicodeTrLit": row["unicodeTrLit"]})
                if name not in atomic_lookup:
                    atomic_lookup[name] = {
                        "unicode_id": row["unicode_id"],
                        "sign_grapheme": row["sign_grapheme"],
                        "unicodeTrLit": row["unicodeTrLit"],
                    }

    for name, info in own_row.items():        # v14.5 (fix P15): own row wins
        if info["unicode_id"]:
            atomic_lookup[name] = info
    for name, info in parent_fallback.items():
        atomic_lookup.setdefault(name, info)   # only names still missing
    compound_components = {
        cf: sorted(comps, key=lambda c: c[0]) for cf, comps in compound_raw.items()
    }
    return atomic_lookup, compound_components



# STAGE 2 sign_type FROM raw_atf_token 


def determine_sign_type(raw_atf_token: str, token_kind: str,
                        underscore_region: str = "") -> str:
    """LOGO/SYLL is a property of a single atomic token's actual case in
    the source text. Compounds are their own category, not assigned a
    LOGO/SYLL value at all (see module docstring, point 4)."""
    if token_kind in ("compound", "sequence"):          # v14.6: sequence
        return "COMPOUND"
    if token_kind == "numeral":
        return "NUMERAL"
    if token_kind == "unresolved":
        return "UNKNOWN"
    # v13: the ATF underscore marks the second language of the text
    if underscore_region == "sumerogram":
        return "LOGO"
    if underscore_region == "akkadian":
        return "SYLL"
    first_alpha = next((c for c in raw_atf_token if c.isalpha()), None)
    if first_alpha is None:
        return "UNKNOWN"
    return "LOGO" if first_alpha.isupper() else "SYLL"


# STAGE 3 — ATF METADATA (&, #, @ header lines)  unchanged in logic


PERIOD_TABLE = [
    ("uruk", "Uruk", 3400), ("jemdet nasr", "Jemdet Nasr", 3000),
    ("early dynastic i", "Early Dynastic I", 2900),
    ("early dynastic ii", "Early Dynastic II", 2750),
    ("early dynastic iii", "Early Dynastic IIIa", 2600),
    ("early dynastic", "Early Dynastic", 2700),
    ("old akkadian", "Old Akkadian", 2340), ("lagash ii", "Lagash II", 2150),
    ("ur iii", "Ur III", 2100), ("old babylonian", "Old Babylonian", 1900),
    ("old assyrian", "Old Assyrian", 1900),
    ("middle babylonian", "Middle Babylonian", 1400),
    ("middle assyrian", "Middle Assyrian", 1300),
    ("neo-assyrian", "Neo-Assyrian", 700), ("neo-babylonian", "Neo-Babylonian", 600),
    ("late babylonian", "Late Babylonian", 400), ("achaemenid", "Achaemenid", 500),
    ("hellenistic", "Hellenistic", 300),
]

CORPUS_TABLE = [
    ("lexical", "SCHOOL", "Lexical / school corpus"),
    ("school", "SCHOOL", "Lexical / school corpus"),
    ("eduba", "SCHOOL", "Lexical / school corpus"),
    ("administrative", "ADMIN", "Administrative corpus"),
    ("admin", "ADMIN", "Administrative corpus"),
    ("legal", "LEGAL", "Legal corpus"), ("literary", "LIT", "Literary corpus"),
    ("hymn", "LIT", "Literary corpus"), ("myth", "LIT", "Literary corpus"),
    ("ritual", "LIT", "Literary corpus"), ("letter", "LETTER", "Letters"),
    ("trade", "TRADE", "Trade / commercial corpus"),
    ("royal", "ROYAL", "Royal inscriptions"),
    ("mathematical", "MATH", "Mathematical corpus"),
    ("astronomical", "ASTRO", "Astronomical corpus"),
]

PROVENANCE_CONTEXT = {
    "nippur": "Nippur", "ur": "Ur", "uruk": "Uruk", "lagash": "Lagash",
    "girsu": "Lagash", "umma": "Umma", "eridu": "Eridu", "sippar": "Sippar",
    "babylon": "Babylon", "assur": "Assur", "nineveh": "Nineveh",
    "larsa": "Larsa", "isin": "Isin", "eshnunna": "Eshnunna", "adab": "Adab",
    "kish": "Kish", "shuruppak": "Shuruppak", "drehem": "Ur",
    "garšana": "Garšana", "ebla": "Ebla", "mari": "Mari",
}


GENRE_TO_CORPUS = [
    ("lexical", "SCHOOL"), ("school", "SCHOOL"), ("administrative", "ADMIN"),
    ("legal", "LEGAL"), ("literary", "LIT"), ("letter", "LETTER"),
    ("royal", "ROYAL"), ("mathematical", "MATH"), ("astronomical", "ASTRO"),
    ("omen", "OMEN"), ("ritual", "LIT"), ("lexical", "SCHOOL"),
]


PERIOD_SPLIT_RE = re.compile(r'^(.*?)\s*\(([^()]*)\)\s*$')
PROVENANCE_MODERN_RE = re.compile(r'^(.*?)\s*\(mod\.\s*([^()]*)\)\s*$', re.IGNORECASE)


def split_period(period_str: str) -> tuple:
    """'ED IIIa (ca. 2600-2500 BC)' to ('ED IIIa', 'ca. 2600-2500 BC').
    Returns (period_index, period_dates), if there is no parenthetical
    part at all, period_dates is left empty rather than guessed."""
    m = PERIOD_SPLIT_RE.match(period_str)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return period_str.strip(), ""


def split_provenance(provenance_str: str) -> tuple:
    """'Shuruppak (mod. Fara)' - ('Shuruppak', 'Fara'). Only the specific
    'mod. X' convention is split off; a parenthetical that isn't a modern-
    name gloss (i.e. an uncertainty marker) is left attached to
    provenance untouched, rather than guessed apart."""
    m = PROVENANCE_MODERN_RE.match(provenance_str)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return provenance_str.strip(), ""


def metadata_from_row(row) -> dict:
    """Reads one CDLI artifacts_{artifact_id}.csv export directly  the
    authoritative source when available, in preference to guessing period/
    genre/provenance by keyword-matching noisy ATF body text. Preserves
    CDLI's own uncertainty flags rather than discarding them: a genre or
    period marked uncertain in the source should stay visibly uncertain
    here, not be presented with the same confidence as a certain one."""
    p_number = f"P{int(row['artifact_id']):06d}"
    genres = row.get("genres", "").strip()
    corpus_id = ""
    for kw, cid in GENRE_TO_CORPUS:
        if kw in genres.lower():
            corpus_id = cid
            break

    provenience_raw = row.get("provenience", "").strip()
    provenience, modern = split_provenance(provenience_raw)
    arch_context = ""
    for city, context in PROVENANCE_CONTEXT.items():
        if city in provenience.lower():
            arch_context = context
            break

    period_index, period_dates = split_period(row.get("period", "").strip())

    return {
        "artifact_id": p_number,
        "corpus_id": corpus_id,
        "genre_name": genres,
        "provenance": provenience,
        "modern": modern,
        "archaeological_context": arch_context,
        "period_index": period_index,
        "period_dates": period_dates,
        "languages": row.get("languages", "").strip(),
        "is_school_text": row.get("is_school_text", "0").strip(),
        "genre_uncertain": row.get("genres_uncertain", "0").strip(),
        "period_uncertain": row.get("is_period_uncertain", "0").strip(),
        "provenience_uncertain": row.get("is_provenience_uncertain", "0").strip(),
    }


def load_artifact_metadata_csv(path) -> dict:
    """Reads one CDLI artifacts_{artifact_id}.csv export (first row)."""
    with open(path, encoding="utf-8-sig") as f:
        return metadata_from_row(next(csv.DictReader(f)))


def load_all_artifact_metadata(metadata_folder: str) -> dict:
    """Returns {p_number: metadata_dict}, one entry per artifacts_*.csv
    file found. This is the primary metadata source, load_all_atf_metadata
    (keyword-matching against ATF header text) is used only as a fallback
    for any P-number with no matching artifacts_*.csv."""
    index = {}
    src = Path(metadata_folder)
    if src.is_file():          # v14.2: one catalogue CSV with many tablets
        with open(src, encoding="utf-8-sig") as f:
            for row in csv.DictReader(f):
                try:
                    meta = metadata_from_row(row)
                    index[meta["artifact_id"]] = meta
                except (KeyError, ValueError):
                    continue
        return index
    for path in src.glob("**/artifacts_*.csv"):
        try:
            meta = load_artifact_metadata_csv(path)
            index[meta["artifact_id"]] = meta
        except (StopIteration, KeyError, ValueError):
            continue  # malformed or empty metadata file — fall back per-tablet
    return index


def parse_atf_metadata(header_text: str, p_number: str) -> dict:
    meta = {"artifact_id": p_number, "corpus_id": "", "genre_name": "",
            "provenance": "", "modern": "", "archaeological_context": "",
            "period_index": "", "period_dates": "", "languages": "",
            "is_school_text": "", "genre_uncertain": "",
            "period_uncertain": "", "provenience_uncertain": ""}
    full_text = header_text.lower()

    lang_m = re.search(r'#atf:\s*lang\s+(\S+)', header_text)
    if lang_m:
        lang_map = {"sux": "Sumerian", "akk": "Akkadian", "qpn": "Proper nouns",
                    "sux-x-emesal": "Emesal", "ebl": "Eblaite", "hit": "Hittite",
                    "elx": "Elamite"}
        meta["languages"] = lang_map.get(lang_m.group(1).lower(), lang_m.group(1).upper())

    for kw, label, date in PERIOD_TABLE:
        if kw in full_text:
            meta["period_index"], meta["period_dates"] = label, str(date)
            break
    for kw, cid, gname in CORPUS_TABLE:
        if kw in full_text:
            meta["corpus_id"], meta["genre_name"] = cid, gname
            break
    for city, context in PROVENANCE_CONTEXT.items():
        if city in full_text:
            meta["provenance"], meta["archaeological_context"] = city.capitalize(), context
            break
    return meta


def load_all_atf_metadata(atf_folder: str) -> dict:
    """Returns {p_number: metadata_dict}."""
    index = {}
    src = Path(atf_folder)
    files = [src] if src.is_file() else src.glob("**/*.atf")   # v14.2: file or folder
    for atf_path in files:
        file_text = atf_path.read_text(encoding="utf-8", errors="replace")
        # v14.2: one block per '&P...' line (a file may hold many tablets)
        starts = [m.start() for m in re.finditer(r'(?m)^&\s*P\d+', file_text)] or [0]
        for a, b in zip(starts, starts[1:] + [len(file_text)]):
            text = file_text[a:b]
            pm = re.search(r'&\s*(P\d+)', text)
            p_number = pm.group(1) if pm else atf_path.stem
            header_lines = [l for l in text.splitlines() if re.match(r'^[&#@$]', l.strip())]
            index.setdefault(p_number, parse_atf_metadata("\n".join(header_lines), p_number))
    return index

# STAGE 4 EXPAND TOKENS INTO grapheme.csv ROWS


def iter_tablets(tokens_path: str):
    """v14.4: atf_tokens.csv rows grouped by tablet (rows of one tablet are
    consecutive), so that the function layer sees one whole tablet."""
    with open(tokens_path, encoding="utf-8-sig") as f:
        group, current = [], None
        for row in csv.DictReader(f):
            if row["p_number"] != current and group:
                yield current, group
                group = []
            current = row["p_number"]
            group.append(row)
        if group:
            yield current, group


def tablet_functions(p_number: str, rows: list, atf_blocks: dict, osl,
                     languages: str, stats: dict) -> list:
    """v14.4: function of every token of one tablet by language and context
    (gold rules); None where the fallback letter-case rule must be used."""
    block = atf_blocks.get(p_number)
    lang = fl.tablet_language(block, languages) if block else ""
    if not lang:
        stats["tablets_language_unknown"] += 1
        return [None] * len(rows)
    gold_signs = fl.label_tablet(block, lang, "#atf: use lexical" in block, osl)
    return fl.align_functions([(r["raw_atf_token"], r["token_kind"]) for r in rows],
                              gold_signs)


def process_tokens(tokens_path: str, atomic_lookup: dict, compound_components: dict,
                    artifact_meta_index: dict, atf_meta_index: dict,
                    atf_blocks: dict = None, osl=None) -> tuple:
    records = []
    missing = {}
    stats = defaultdict(int)

    for p_number, tablet_rows in iter_tablets(tokens_path):
        meta0 = artifact_meta_index.get(p_number) or {}
        functions = (tablet_functions(p_number, tablet_rows, atf_blocks, osl,
                                      meta0.get("languages", ""), stats)
                     if osl is not None else [None] * len(tablet_rows))
        for row, fn in zip(tablet_rows, functions):
            meta = artifact_meta_index.get(row["p_number"])
            if meta is None:
                meta = atf_meta_index.get(row["p_number"], {
                    "artifact_id": row["p_number"], "corpus_id": "", "genre_name": "",
                    "provenance": "", "modern": "", "archaeological_context": "",
                    "period_index": "", "period_dates": "", "languages": "",
                    "is_school_text": "", "genre_uncertain": "",
                    "period_uncertain": "", "provenience_uncertain": "",
                })
            sign_type = determine_sign_type(row["raw_atf_token"], row["token_kind"],
                                            row.get("underscore_region", ""))
            # v14.4: function by language and context (gold rules);
            # letter case only as a fallback (language unknown / not aligned)
            if fn is not None:
                sign_function, function_rule, fn_check, line_ref = fn
                stats["tokens_by_rules"] += 1
            else:
                sign_function = sign_type if sign_type in ("LOGO", "SYLL") else ""
                function_rule, fn_check, line_ref = "fallback:letter_case", 1, ""
                if row["token_kind"] in ("atomic", "compound"):
                    stats["tokens_fallback"] += 1
            if row["token_kind"] == "atomic" and sign_function:
                sign_type = sign_function
            base = {
                "sign_translation": "",
                "editorial_state": row.get("editorial_state", ""),
                "sign_function": sign_function, "function_rule": function_rule,
                "function_needs_check": fn_check, "line_ref": line_ref,
                "sign_type": sign_type,
                "word_id": row["word_id"],
                "confidence": row["confidence"],
                "source": row["source"],
                **{k: meta.get(k, "") for k in
                   ("artifact_id", "corpus_id", "genre_name", "provenance", "modern",
                    "archaeological_context", "period_index", "period_dates", "languages",
                    "is_school_text", "genre_uncertain", "period_uncertain", "provenience_uncertain")},
            }

            if row["token_kind"] == "compound":
                components = compound_components.get(row["resolved_name"], [])
                if not components:
                    missing.setdefault(row["resolved_name"], []).append(
                        (row["word_id"], meta.get("provenance",""), meta.get("period_index","")))
                    records.append({**base, "unicode_id": "", "sign_grapheme": "",
                                    "sign_trlitScien": row["resolved_name"],
                                    "sign_phonetic": row["raw_atf_token"],
                                    "is_compound": "COMPOUND", "component_position": ""})
                    continue
                for position, unicode_id, sign_grapheme in components:
                    records.append({**base, "unicode_id": unicode_id,
                                    "sign_grapheme": sign_grapheme,
                                    "sign_trlitScien": row["resolved_name"],
                                    "sign_phonetic": row["raw_atf_token"],
                                    "is_compound": "COMPOUND",
                                    "component_position": position})

            elif row["token_kind"] == "atomic":
                info = atomic_lookup.get(row["resolved_name"])
                if info is None:
                    missing.setdefault(row["resolved_name"], []).append(
                        (row["word_id"], meta.get("provenance",""), meta.get("period_index","")))
                    info = {"unicode_id": "", "sign_grapheme": "", "unicodeTrLit": ""}
                records.append({**base, "unicode_id": info["unicode_id"],
                                "sign_grapheme": info["sign_grapheme"],
                                "sign_trlitScien": row["resolved_name"],
                                "sign_phonetic": row["raw_atf_token"],
                                "is_compound": "SIMPLE", "component_position": ""})

            elif row["token_kind"] == "sequence":
                # v14.6: one row per sign of the sequence ('GIŠ + TUG₂')
                for position, name in enumerate(row["resolved_name"].split(" + "), start=1):
                    info = atomic_lookup.get(name)
                    if info is None or not info["unicode_id"]:
                        missing.setdefault(name, []).append(
                            (row["word_id"], meta.get("provenance", ""), meta.get("period_index", "")))
                    info = info or {"unicode_id": "", "sign_grapheme": ""}
                    records.append({**base, "unicode_id": info["unicode_id"],
                                    "sign_grapheme": info["sign_grapheme"],
                                    "sign_trlitScien": row["resolved_name"],
                                    "sign_phonetic": row["raw_atf_token"],
                                    "is_compound": "COMPOUND",
                                    "component_position": position})

            elif row["token_kind"] in ("broken", "unreadable", "alternative"):   # v14.6
                continue 
            elif row["token_kind"] == "numeral":
                continue 

            else:  # unresolved
                missing.setdefault(row["raw_atf_token"], []).append(
                    (row["word_id"], meta.get("provenance",""), meta.get("period_index","")))
                continue 

    return records, missing, stats


# MAIN


def main(atf_folder: str = str(DEFAULT_ATF), metadata_folder: str = str(DEFAULT_META)):
    print(f"[INFO] Loading {INPUT_CATALOGUE}")
    atomic_lookup, compound_components = load_sign_lookup(INPUT_CATALOGUE)
    print(f"  atomic signs indexed: {len(atomic_lookup)}")
    print(f"  compound forms indexed: {len(compound_components)}")

    print(f"[INFO] Loading artifact metadata from {metadata_folder}")
    artifact_meta_index = load_all_artifact_metadata(metadata_folder)
    print(f"  {len(artifact_meta_index)} tablets with CDLI artifact metadata")

    print(f"[INFO] Loading ATF header metadata from {atf_folder} (fallback only)")
    atf_meta_index = load_all_atf_metadata(atf_folder)
    fallback_used = set(atf_meta_index) - set(artifact_meta_index)
    print(f"  {len(fallback_used)} tablet(s) will use ATF-header fallback: {sorted(fallback_used) or 'none'}")

    print(f"[INFO] Loading {INPUT_OSL} and ATF texts for the function rules (v14.4)")
    osl = fl.OSLIndex(str(INPUT_OSL))
    atf_blocks = fl.load_atf_blocks(atf_folder)
    print(f"  {len(atf_blocks)} tablets")

    print(f"[INFO] Processing {INPUT_TOKENS}")
    records, missing, stats = process_tokens(INPUT_TOKENS, atomic_lookup, compound_components,
                                             artifact_meta_index, atf_meta_index,
                                             atf_blocks, osl)
    print(f"  function by language and context: {stats['tokens_by_rules']} tokens; "
          f"letter-case fallback: {stats['tokens_fallback']} sign tokens; "
          f"tablets with unknown language: {stats['tablets_language_unknown']}")

    with open(OUTPUT_GRAPHEME, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=GRAPHEME_FIELDS, extrasaction="ignore")
        w.writeheader()
        w.writerows(records)
    print(f"\n[RESULT] {len(records)} sign-occurrence rows -> {OUTPUT_GRAPHEME}")

    n_uid = sum(1 for r in records if is_code_point(r["unicode_id"]))   # v14.5: X / O are not codes
    print(f"  Unicode resolved: {n_uid} / {len(records)} ({100*n_uid/len(records):.1f}%)")

    type_c = defaultdict(int)
    for r in records:
        type_c[r["sign_type"]] += 1
    print(f"\n  sign_type distribution:")
    for t, c in sorted(type_c.items(), key=lambda x: -x[1]):
        print(f"    {t:10} {c:6}  ({100*c/len(records):.1f}%)")

    if missing:
        with open(OUTPUT_WARNINGS, "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["word_id", "unresolved_name", "sign_type", "provenance", "period_index", "count"])
           
            grouped = defaultdict(list)
            for name, occurrences in missing.items():
                for word_id, provenance, period_index in occurrences:
                    grouped[(name, provenance, period_index)].append(word_id)
            rows = sorted(grouped.items(), key=lambda kv: -len(kv[1]))
            for (name, provenance, period_index), word_ids in rows:
                w.writerow([word_ids[0], name, "UNKNOWN", provenance, period_index, len(word_ids)])
        print(f"\n[WARNINGS] {len(missing)} unique unresolved names, "
              f"{sum(len(v) for v in missing.values())} total occurrences -> {OUTPUT_WARNINGS}")



if __name__ == "__main__":
    import sys
    if len(sys.argv) > 2:
        main(sys.argv[1], sys.argv[2])
    else:
        for need in (DEFAULT_ATF, DEFAULT_META):
            if not need.exists():
                sys.exit(f"[ERROR] not found: {need}\n"
                         f"        give both as arguments: python3 {Path(__file__).name} "
                         f"<atf_file_or_folder> <metadata_csv_or_folder>")
        main(str(DEFAULT_ATF), str(DEFAULT_META))