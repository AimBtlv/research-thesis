#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 08_tokens_to_grapheme_v15.py (= 2_txt_to_grapheme_v15.py)
Description: Workflow Stage 1, Step 5.2. atf_tokens.csv -> grapheme.csv, the
             main table of the analysis. ONE ROW = ONE TOKEN: one reading of
             the transliteration and the sign it was resolved to.
             For every token the script adds
               - the graphemes of its sign on the two levels (shallow, deep),
                 taken from sign_graphemes.csv of Step 4b (12): the decision
                 about a grapheme is made once, in the catalogue, not here;
               - the Unicode code point(s) and the glyph, only to display the
                 sign (a compound without its own code point has the codes of
                 its components, separated by a space);
               - the metadata of the tablet from the CDLI catalogue.
             A sign name that is not in sign_graphemes.csv (a sequence
             'A + B' built by the parser, or a new name) is decomposed here
             with the same functions of 12 and written to the warnings.
             Broken, unreadable, numeral, alternative and unresolved tokens
             are not rows of grapheme.csv (they stay in atf_tokens.csv).
             v15.0 (graphemic workflow): the layer of the sign function
             (LOGO / SYLL, scripts 08a and 08b) is no longer used, and a
             compound is no longer split into one row per Unicode component.
             v15.2: signs that Unicode does not encode get the private code
             (PUA) given to them by the supervisor (font proof "Varianti
             cuneiformi", 2026-12-10), from 2-dataset/DataProfile/pua/
             pua_signs.csv (only rows with use = yes). The column code_type
             says where the code comes from: UNICODE, PUA, UNICODE+PUA or
             NONE. A PUA code only DISPLAYS the sign: the graphemes and every
             count of the analysis are the same with or without it.
Author: Aima
Date: 2026-12-11
Version: 15.2 (PUA codes of the supervisor for signs without Unicode;
         15.1: a token without any grapheme, e.g. |X+X|, is not a row)
Usage: python3 08_tokens_to_grapheme_v15.py [atf_file_or_folder metadata_csv_or_folder]
"""

import csv
import importlib.util
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

# CONFIGURATION

# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[0]                                   # research-thesis/
INPUTDATA = ROOT / "2-dataset" / "InputData"
OUT = HERE / "output"
OUTPUT_DIR = OUT / "step5"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# whole OB corpus and its CDLI catalogue export (one CSV, 16,911 rows)
DEFAULT_ATF = INPUTDATA / "1.downloadCorpusATF" / "OBP_full" / "practiceOBP_all.atf"
DEFAULT_META = INPUTDATA / "1.downloadCorpusATF" / "OBP_full" / "allOBP_metadata_16911.csv"

INPUT_CATALOGUE = OUT / "step4" / "sign_catalogue_v13.csv"
INPUT_GRAPHEMES = OUT / "step4" / "sign_graphemes.csv"      # Step 4b (12)
# v15.2: private codes (PUA) of the supervisor for signs without Unicode
INPUT_PUA = ROOT / "2-dataset" / "DataProfile" / "pua" / "pua_signs.csv"
INPUT_TOKENS = OUTPUT_DIR / "atf_tokens.csv"
OUTPUT_GRAPHEME = OUTPUT_DIR / "grapheme.csv"
OUTPUT_WARNINGS = OUTPUT_DIR / "warnings_grapheme.csv"

SEP = " "      # separator of graphemes and of code points inside one cell

GRAPHEME_FIELDS = [
    # where
    "artifact_id", "word_id", "line_num", "line_ref",
    # the reading: only the key that led to the sign
    "reading", "token_kind", "confidence", "source",
    # the sign
    "sign_name", "grapheme_name", "unicode_id", "sign_grapheme", "code_type",
    # the graphemes (the unit of the analysis)
    "shallow", "n_shallow", "deep", "n_deep", "decomposition_source",
    # the text
    "determinative", "editorial_state",
    # the tablet
    "corpus_id", "genre_name", "provenance", "modern", "archaeological_context",
    "period_index", "period_dates", "languages", "is_school_text",
    "genre_uncertain", "period_uncertain", "provenience_uncertain",
]

META_FIELDS = ("corpus_id", "genre_name", "provenance", "modern", "archaeological_context",
               "period_index", "period_dates", "languages", "is_school_text",
               "genre_uncertain", "period_uncertain", "provenience_uncertain")
TOKEN_KINDS_IN_TABLE = ("atomic", "compound", "sequence")


def load_grapheme_module():
    """12_build_sign_graphemes.py starts with a digit: loaded by its path."""
    path = HERE / "12_build_sign_graphemes.py"
    spec = importlib.util.spec_from_file_location("sign_graphemes", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules["sign_graphemes"] = module
    spec.loader.exec_module(module)
    return module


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



# STAGE 4 ONE ROW PER TOKEN


class GraphemeLookup:
    """Sign name -> graphemes on both levels, from sign_graphemes.csv; a name
    that is not in the table is decomposed with the functions of 12."""

    def __init__(self, table: dict, module):
        self.table, self.module = table, module
        self.cache = {}
        self.not_in_table = Counter()

    def _one(self, name: str) -> dict:
        row = self.table.get(name)
        if row is not None:
            return {"grapheme_name": row["grapheme_name"],
                    "shallow": row["shallow"].split(), "deep": row["deep"].split(),
                    "source": row["decomposition_source"]}
        self.not_in_table[name] += 1
        d = self.module.decompose(name)
        return {"grapheme_name": d["normalised_name"], "shallow": d["shallow"],
                "deep": d["deep"], "source": "NOT_IN_TABLE"}

    def get(self, name: str) -> dict:
        if name in self.cache:
            return self.cache[name]
        if name in self.table or " + " not in name:
            out = self._one(name)
        else:
            # a sequence built by the parser (GIŠ + TUG₂ + |ŠE.NAGA|): the
            # graphemes of its members one after the other; X is unreadable
            members = [self._one(m) for m in name.split(" + ") if m.strip() and m != "X"]
            sources = {m["source"] for m in members}
            out = {"grapheme_name": " + ".join(m["grapheme_name"] for m in members),
                   "shallow": [g for m in members for g in m["shallow"]],
                   "deep": [g for m in members for g in m["deep"]],
                   "source": "SEQUENCE" if sources <= {"RULES", "PROFESSOR"}
                   else "SEQUENCE/NOT_IN_TABLE"}
        self.cache[name] = out
        return out


def load_pua(path, module) -> dict:
    """grapheme_name -> PUA code ('U+E108'), only rows with use = yes. The
    names are normalised with the functions of 12, so that they match the
    column grapheme_name whatever their spelling in the file."""
    pua = {}
    if not Path(path).exists():
        return pua
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if r.get("use", "").strip().lower() != "yes":
                continue
            key = module.decompose(r["sign_name"].strip())["normalised_name"]
            pua.setdefault(key, r["pua_code"].strip().upper())
    return pua


def code_glyph(code: str) -> str:
    """The character of a code point 'U+E108' (shown only with the font of the
    supervisor for a PUA code)."""
    return chr(int(code[2:], 16))


class DisplayCodes:
    """(unicode_id, glyph, code_type) of a token, only to DISPLAY the sign.
    Order of the sources for every sign (whole token or member of a sequence):
      1. a simple sign with its own Unicode code point;
      2. the PUA code of the supervisor for the whole sign;
      3. the Unicode components of the compound in the catalogue;
      4. the PUA code of its parts at the top level ('.'):
         |LAGAR@g&LAGAR@g.LAGAR@g&LAGAR@g| -> E109 E109."""

    def __init__(self, atomic_lookup, compound_components, pua, module):
        self.atomic, self.components, self.pua, self.module = \
            atomic_lookup, compound_components, pua, module
        self.norm = {}

    def _normalised(self, name: str) -> str:
        if name not in self.norm:
            self.norm[name] = self.module.decompose(name)["normalised_name"]
        return self.norm[name]

    def _top_parts(self, name: str) -> list:
        """Parts of a name at its top level '.' (empty if it is not a sequence)."""
        node = self.module.Parser(self.module.normalise_writing(name), set())
        try:
            tree = node.parse()
        except self.module.ParseError:
            return []
        return [self.module.render(p) for p in tree.parts] if tree.kind == "seq" else []

    def _one(self, name: str, compound: bool) -> list:
        """List of (code, glyph, kind) for one sign."""
        info = self.atomic.get(name)
        if info and not compound and is_code_point(info["unicode_id"]):
            return [(info["unicode_id"].replace(" [unverified]", ""), info["sign_grapheme"], "UNICODE")]
        key = self._normalised(name)
        if key in self.pua:
            return [(self.pua[key], code_glyph(self.pua[key]), "PUA")]
        if info and is_code_point(info["unicode_id"]) and name not in self.components:
            return [(info["unicode_id"].replace(" [unverified]", ""), info["sign_grapheme"], "UNICODE")]
        comps = [(uid.replace(" [unverified]", ""), glyph, "UNICODE")
                 for _, uid, glyph in self.components.get(name, []) if uid]
        if comps:
            return comps
        parts = self._top_parts(name)
        if parts and all(p in self.pua for p in parts):
            return [(self.pua[p], code_glyph(self.pua[p]), "PUA") for p in parts]
        return []

    def get(self, row: dict) -> tuple:
        name, kind = row["resolved_name"], row["token_kind"]
        if kind == "sequence":
            codes = [c for n in name.split(" + ") if n.strip() and n != "X"
                     for c in self._one(n.strip(), compound=n.strip() in self.components)]
        else:
            codes = self._one(name, compound=(kind == "compound"))
        kinds = {k for _, _, k in codes}
        code_type = "NONE" if not codes else ("UNICODE+PUA" if len(kinds) > 1 else kinds.pop())
        return SEP.join(c for c, _, _ in codes), "".join(g for _, g, _ in codes), code_type


EMPTY_META = {"artifact_id": "", "corpus_id": "", "genre_name": "", "provenance": "",
              "modern": "", "archaeological_context": "", "period_index": "",
              "period_dates": "", "languages": "", "is_school_text": "",
              "genre_uncertain": "", "period_uncertain": "", "provenience_uncertain": ""}


def process_tokens(tokens_path, lookup, display, artifact_meta_index, atf_meta_index, writer):
    stats, missing = Counter(), defaultdict(list)
    with open(tokens_path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            kind = row["token_kind"]
            stats["tokens_in"] += 1
            meta = (artifact_meta_index.get(row["p_number"])
                    or atf_meta_index.get(row["p_number"])
                    or {**EMPTY_META, "artifact_id": row["p_number"]})
            if kind not in TOKEN_KINDS_IN_TABLE:
                stats["skipped_" + kind] += 1
                if kind == "unresolved":
                    missing[row["raw_atf_token"]].append(
                        (row["word_id"], meta.get("provenance", ""), meta.get("period_index", "")))
                continue
            g = lookup.get(row["resolved_name"])
            if not g["shallow"]:
                # v15.1: a sequence of unreadable signs only (|X+X|) has no
                # grapheme: it is counted like an unreadable token
                stats["skipped_no_grapheme"] += 1
                continue
            uid, glyph, code_type = display.get(row)
            stats["code_" + code_type] += 1
            if not uid:
                stats["tokens_without_code"] += 1
                missing[row["resolved_name"]].append(
                    (row["word_id"], meta.get("provenance", ""), meta.get("period_index", "")))
            stats["rows"] += 1
            stats["shallow"] += len(g["shallow"])
            stats["deep"] += len(g["deep"])
            stats["source_" + g["source"]] += 1
            writer.writerow({
                "artifact_id": meta.get("artifact_id") or row["p_number"],
                "word_id": row["word_id"], "line_num": row["line_num"],
                "line_ref": row.get("line_ref", ""),
                "reading": row["raw_atf_token"], "token_kind": kind,
                "confidence": row["confidence"], "source": row["source"],
                "sign_name": row["resolved_name"], "grapheme_name": g["grapheme_name"],
                "unicode_id": uid, "sign_grapheme": glyph, "code_type": code_type,
                "shallow": SEP.join(g["shallow"]), "n_shallow": len(g["shallow"]),
                "deep": SEP.join(g["deep"]), "n_deep": len(g["deep"]),
                "decomposition_source": g["source"],
                "determinative": row.get("determinative", ""),
                "editorial_state": row.get("editorial_state", ""),
                **{k: meta.get(k, "") for k in META_FIELDS},
            })
    return stats, missing


# MAIN


def main(atf_folder: str = str(DEFAULT_ATF), metadata_folder: str = str(DEFAULT_META)):
    for need in (INPUT_CATALOGUE, INPUT_GRAPHEMES, INPUT_TOKENS):
        if not need.exists():
            sys.exit(f"[ERROR] not found: {need}\n        run 06, 12 and 07 first")
    module = load_grapheme_module()
    lookup = GraphemeLookup(module.load_table(INPUT_GRAPHEMES), module)
    print(f"[INFO] {len(lookup.table):,} sign names in {INPUT_GRAPHEMES.name}")

    atomic_lookup, compound_components = load_sign_lookup(INPUT_CATALOGUE)
    pua = load_pua(INPUT_PUA, module)
    display = DisplayCodes(atomic_lookup, compound_components, pua, module)
    print(f"[INFO] code points for display: {len(atomic_lookup):,} simple signs, "
          f"{len(compound_components):,} compounds, {len(pua)} PUA codes ({INPUT_PUA.name})")

    artifact_meta_index = load_all_artifact_metadata(metadata_folder)
    print(f"[INFO] {len(artifact_meta_index):,} tablets with CDLI artifact metadata")
    atf_meta_index = load_all_atf_metadata(atf_folder)
    fallback_used = set(atf_meta_index) - set(artifact_meta_index)
    print(f"  {len(fallback_used)} tablet(s) use the ATF-header fallback")

    print(f"[INFO] Processing {INPUT_TOKENS}")
    with open(OUTPUT_GRAPHEME, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=GRAPHEME_FIELDS, extrasaction="ignore")
        w.writeheader()
        stats, missing = process_tokens(INPUT_TOKENS, lookup, display, artifact_meta_index,
                                        atf_meta_index, w)

    print(f"\n[RESULT] {stats['rows']:,} token rows -> {OUTPUT_GRAPHEME}")
    print(f"  graphemes: shallow {stats['shallow']:,}, deep {stats['deep']:,}")
    print(f"  tokens without a code point to display: {stats['tokens_without_code']:,}")
    print("  code type: " + ", ".join(
        f"{k[5:]} {v:,}" for k, v in sorted(stats.items()) if k.startswith("code_")))
    print("  decomposition source: " + ", ".join(
        f"{k[7:]} {v:,}" for k, v in sorted(stats.items()) if k.startswith("source_")))
    print("  not rows of grapheme.csv: " + ", ".join(
        f"{k[8:]} {v:,}" for k, v in sorted(stats.items()) if k.startswith("skipped_")))

    with open(OUTPUT_WARNINGS, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["word_id", "name", "problem", "provenance", "period_index", "count"])
        grouped = defaultdict(list)
        for name, occ in missing.items():
            for word_id, prov, per in occ:
                grouped[(name, prov, per)].append(word_id)
        for (name, prov, per), ids in sorted(grouped.items(), key=lambda kv: -len(kv[1])):
            problem = ("not in sign_graphemes.csv" if name in lookup.not_in_table
                       else "no code point / unresolved")
            w.writerow([ids[0], name, problem, prov, per, len(ids)])
        for name, n in lookup.not_in_table.most_common():
            w.writerow(["", name, "decomposed here: not in sign_graphemes.csv", "", "", n])
    print(f"[WARNINGS] {len(missing):,} names without code point or unresolved, "
          f"{len(lookup.not_in_table):,} names not in the table -> {OUTPUT_WARNINGS}")


if __name__ == "__main__":
    if len(sys.argv) > 2:
        main(sys.argv[1], sys.argv[2])
    else:
        for need in (DEFAULT_ATF, DEFAULT_META):
            if not need.exists():
                sys.exit(f"[ERROR] not found: {need}\n        give both as arguments: "
                         f"python3 {Path(__file__).name} <atf_file_or_folder> <metadata_csv_or_folder>")
        main(str(DEFAULT_ATF), str(DEFAULT_META))
