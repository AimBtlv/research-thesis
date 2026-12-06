# Unicode Assignment In The Pipeline: Line-By-Line Code Notes

*Scripts: `02_join_unicode_syllabary_CM.py`,     
 `03_build_rest_unicode_signs.py`,     
 `06_build_sign_catalogue_v13.py`,    
 `07_parse_atf_to_tokens_v14.py`,    
 `08_tokens_to_grapheme_v14.py`.           
Line numbers refer to the current versions of the scripts.*

The only source of code points is OSL (`@list U+…` and `@useq` lines in `osl.asl`). The syllabaries (like `Syllabary_CM.csv`)supply names and readings, never codes. A code counts as verified only if it is in the reference list of 1,234 Unicode cuneiform signs (`1_unicodeSigns.csv`).

Each fragment below is followed by notes on the names created in this project (functions, variables, dictionaries). 


`06_build_sign_catalogue_v13.py`, lines 319-322 (function `_classify_entity_base`)

```text
own_uid_raw, useq_val = header["own_uid"], header["useq"]   — take the raw code (@list U+…) and the @useq line of the OSL entry, empty strings if absent
own_uid = ""                                                 — default: the sign has no code
if own_uid_raw:                                              — does the OSL entry have a code of its own? (an empty string counts as "no")
    own_uid = own_uid_raw                                    — if yes, keep the code as it is, e.g. "U+1227A"…
              if own_uid_raw in unicode_ref                  — …provided it is in the reference list of 1,234 signs…
              else own_uid_raw + " [unverified]"             — …otherwise keep it, but append the mark " [unverified]"
```

**Project names**
- `header` is the dictionary returned by `parse_entity_header` (lines 225-234) for one OSL entry. Keys: `own_uid`, `useq`, `ucun`, `catalog_refs`, `v_values`, `is_fake`.
- `unicode_ref` is a dictionary built from `1_unicodeSigns.csv` (function `load_unicode_reference`, lines 349-357). Key: code (`"U+1227A"`), value: glyph (`"𒉺"`). The expression `own_uid_raw in unicode_ref` checks whether such a key exists.
- Line 322 is a single line in the source. It is split into three parts here only for the explanation: it is one Python *conditional expression*, `A if condition else B`.



*Each of the 1,234 code points is matched to a syllabary sign, first by name and then by reading. OSL then checks the match through the code point itself. If the syllabary names a different sign, the match is rejected, 18 such cases are listed for review. Result: 779 signs matched.*

`02_join_unicode_syllabary_CM.py`, lines 217-218

```text
td = deep_normalize(row["transliteration"])   — bring the Unicode name of the sign to one comparable form
name = by_name.get(td) or by_key.get(td)      — look it up among syllabary sign NAMES first, if not found, among syllabary READINGS
```

Lines 224-234

```text
osl_names = osl_by_code.get(row["unicode_id"], [])                        — which OSL sign(s) carry this code point? (empty list if none)
if name and osl_names                                                     — a syllabary match exists AND OSL knows this code…
   and not any(same_sign_name(name, o) for o in osl_names):               — …but the syllabary sign is NOT the OSL sign
    rescue = next((s for o in osl_names                                   — try to find a syllabary sign whose name equals the OSL name…
                   for s in syll_names_by_norm.get(norm_key(o, keep_variant=True), [])), None)   — …None if there is no such sign
    disagreements.append({...})                                           — (lines 228-233) record the case for review
    name = rescue                                                         — replace the match: OSL decides, None means "send to Step 1.3"
```

**Project names**
- `row` is one row of `1_unicodeSigns.csv` (lines 215-216). Columns: `unicode_id`, `sign_grapheme`, `transliteration` (the English Unicode name).
- `deep_normalize` (lines 54-101) turns a name into one comparable form: capitals, subscripts → digits, × → X, SH → Š, GUNU → @G, TENU → @T, SQUARED → X4, spaces removed.
- `by_name` and `by_key` (lines 199-203) are two indexes of the syllabary: normalised sign name to name, normalised reading to name. **The first entry** found wins.
- `osl_by_code` (function `load_osl_names_by_code`, lines 151-170) maps a code point to the OSL name that carry exactly this code in their own `@list U+` line. Deprecated entries (`@sign-`, `@form-`) are skipped.
- `same_sign_name` (lines 188-191) answers whether two names denote the same sign in two notations, e.g. syllabary `GA2×A+HA` = OSL `|GA₂×(A.HA)|`.
- `norm_key` (lines 173-185) is the comparison key used by `same_sign_name`. It unifies subscripts, Ŋ/G, Ḫ/H, the position of repetition numbers (OSL `3×AN` = syllabary `ANx3`) and the operators.
- `syll_names_by_norm` (lines 209-211) maps that key to the syllabary names. With `keep_variant=True` the mark `~a` is kept, so a form (KALAM~a) never replaces a sign (KALAM).
- `disagreements` (line 212) is the list written to `step1_syllabary_osl_disagreements.csv` (18 rows).


*The other 455 code points are described directly from the OSL `@sign` entry that carries that `@list U+` code.*

`03_build_rest_unicode_signs.py`, lines 118-121 (inside `parse_osl`)

```text
elif re.match(r"@list\s+U\+", line):                   — the line of the @sign block is a code line "@list U+…"
    m2 = re.match(r"@list\s+(U\+[0-9A-Fa-f]+)", line)  — cut out the code itself, e.g. "U+1227A"
    if m2 and unicode_id is None:                      — only if no code has been taken from this block yet…
        unicode_id = m2.group(1).upper()               — …store it in upper case: the FIRST code of the block wins
```

Lines 179-182 (inside `build_missing_rows`)

```text
if uid in osl:                                                  — is there an OSL @sign block with this code?
    o = osl[uid]                                                — take that block
    syllabary  = o["sign_name"]                                 — the OSL name becomes the sign name of the row
    phonetics  = " | ".join(o["values"]) if o["values"] else "" — all @v readings, joined by " | "; empty if none
```

**Project names**
- `osl` is the dictionary returned by `parse_osl` (lines 72-153): code point → `{sign_name, uname, ucun, values}`. Only `@sign` blocks with a `@list U+` line are included.
- `uid` is a code point from `missing_ids` (line 170): the codes of `1_unicodeSigns.csv` that Step 1.2 did not match (455).
- `values` holds the `@v` readings of the block, without deprecated `@v-` lines and without values tagged `%akk` (lines 128-134).



*Every OSL entry (`@sign` and `@form`) is classified in a fixed order*

**3.1. Own `@list U+` to simple sign**

`06_build_sign_catalogue_v13.py`, lines 226-230 (function `parse_entity_header`)

```text
own_uid = ""                                    — default: no code
for line in lines:                              — go through the header lines of one OSL entry
    m = re.match(r'^@list\s+(U\+\S+)', line.strip())   — is this a code line "@list U+…"?
    if m:                                       — if yes…
        own_uid = m.group(1).strip(); break     — …keep the code and stop: the first code wins
```

Lines 324-329

```text
if own_uid:                                     — the entry has its own code
    if useq_val:                                — …and also a @useq decomposition
        return {"sign_type": "Type_1",          — a sign with its own code
                "sign_structure": "atomic_with_decompositions", ...}   — whose composition is also known (e.g. |DUB.TI|)
    return {"sign_type": "Type_1", "sign_structure": "atomic",   — otherwise: a plain simple sign
            "structural_hint": "", "own_uid": own_uid, "component_uids": []}   — with its code and no components
```

**Project names**
- `lines` are the lines of one entry up to its first `@form` (function `split_entity_lines`, lines 215-222).
- `Type_1 / Type_2 / Type_3` is the Unicode status of a catalogue row: own code / composed of coded parts / no code. It is a different notion from `sign_type` (LOGO / SYLL) in grapheme.csv.
- `sign_structure` takes the values `atomic`, `atomic_with_decompositions`, `compound`, `not_identified` (documented in `4.doc_sign_catalogue_v13.md`).

**3.2. `@useq` to compound sign**

Lines 331-333

```text
if useq_val:                                    — no own code, but a @useq line exists
    return {"sign_type": "Type_2", "sign_structure": "compound",   — the entry is a compound sign
            "structural_hint": "", "own_uid": "",                  — without a code of its own
            "component_uids": useq_to_uplus_list(useq_val)}        — its components = the codes listed in @useq
```

Lines 185-191

```text
def xhex_to_uplus(token):                       — convert one OSL code notation into the standard one
    token = token.strip()                       — remove spaces
    return "U+" + token[1:].upper()             — "x1227A" → "U+1227A"…
           if re.match(r'^x[0-9A-Fa-f]+$', token) else token   — …only for a real hex code. X, O, ? stay as they are

def useq_to_uplus_list(useq_val):               — split a whole @useq line
    return [xhex_to_uplus(p.strip())            — convert each part…
            for p in useq_val.split(".") if p.strip()]   — …cut at the dots: "x1227A.x121FB" to ["U+1227A", "U+121FB"]
```

**Project names**
- `useq_val` is the content of the `@useq` line of the entry (`header["useq"]`), e.g. `x1227A.x121FB` for |PA.LU|.
- `component_uids` is the ordered list of component codes. Its order becomes `component_position` (1, 2, …) in the catalogue and in grapheme.csv.

**3.3. Name with × or & -> split by name**

Lines 335-343

```text
reason = classify_no_unicode_reason(name)       — why has this entry no code? (by the shape of its name)
if reason in ('COMPOUND_TIMES', 'COMPOUND_LIGATURE'):   — the name contains × or &
    operator = '×' if reason == 'COMPOUND_TIMES' else '&'   — choose the operator to cut at
    comps = try_decompose_juxtaposition(name, operator, sign_index)   — try to find a code for every part
    if comps:                                   — all parts found
        return {"sign_type": "Type_2", "sign_structure": "compound", ..., "component_uids": comps}   — a compound with these codes
    return {..., "structural_hint": "compound_unresolved", ...}   — a part is missing: no code, marked for manual review (P13)
```

Lines 287-296 (function `try_decompose_juxtaposition`)

```text
for part in parts:                              — each part of the name, e.g. "LAGAB" and "AŠ@c"
    base = re.sub(r'@[a-zA-Z0-9]+$', '', part).strip()   — the same part without its modifier: "AŠ@c" → "AŠ"
    uid = (lookup_component_uid(part, sign_index)   — 1) the part with its modifier among the @sign entries
           or lookup_component_uid(part, FORM_INDEX)   — 2) the part with its modifier among the @form entries
           or lookup_component_uid(base, sign_index))   — 3) only then the part without the modifier
    if not uid:                                 — one part has no code…
        return []                               — …so the whole split fails (no partial compounds)
    comps.append(uid)                           — otherwise add the code of this part
```

**Project names**
- `classify_no_unicode_reason` (lines 253-260) sorts names without a code by their shape: `COMPOUND_TIMES` (×), `COMPOUND_LIGATURE` (&), `COMPOUND_PLUS` (+), `MODIFIER_VARIANT` (@g, ~a), `CATALOG_ONLY` (LAK240), `PLAIN_OR_OTHER`.
- `sign_index` is built in `parse_osl` (line 432): OSL `@sign` name → its `header`. Deprecated `@sign-` entries are not included.
- `FORM_INDEX` (line 276, filled at lines 445-446) holds the `@form` entries that have their own code from the reference list. It was added in v13.1 (fix P01), so that a modifier such as AMAR@t is not lost.
- `lookup_component_uid` (lines 263-270) looks a name up with and without the pipes `|…|` and returns its code, or `""`.

**3.4. `@form` without anything to parent's code**

Lines 486-494

```text
if (cls["sign_type"] == "Type_3"                — the form got no code…
        and not cls["component_uids"]           — …no components…
        and not cls["own_uid"]                  — …no own code…
        and cls["structural_hint"] != "compound_unresolved"):   — …and is not a failed compound split
    parent_uid = sign_header["own_uid"]         — take the code of the parent @sign
    if parent_uid:                              — the parent has a code
        inherited = parent_uid if parent_uid in unicode_ref else parent_uid + " [unverified]"   — the same verified/unverified rule as in section 0
        cls = dict(cls)                         — copy the result, so the original is not changed
        cls["own_uid"] = inherited              — the form takes the parent's code
        cls["sign_structure"] = "atomic"        — and counts as a simple sign
        cls["structural_hint"] = "inherited_from_parent"   — with a note on where the code comes from
```

**Project names**
- `cls` is the classification of one entry returned by `classify_entity`: `sign_type`, `sign_structure`, `structural_hint`, `own_uid`, `component_uids`.
- `sign_header` is the `header` of the parent `@sign` whose block contains this `@form` (line 457).
- `structural_hint` is a short note on how the row was classified. All its values are listed in `4.doc_sign_catalogue_v13.md`, Resolution 2.

**3.5. `@form` named like a registered `@sign` to that sign's code**

Lines 305-314 (function `classify_entity`)

```text
cls = _classify_entity_base(name, header, sign_index, unicode_ref)   — first the ordinary classification (3.1-3.3, 3.6)
if cls["sign_structure"] != "compound":         — this rule only concerns entries classified as compounds
    return cls                                  — anything else is returned unchanged
same = sign_index.get(name) or sign_index.get(f"|{name.strip('|')}|")   — is there a @sign with exactly this name? (with or without pipes)
if same is not None and same is not header      — such a @sign exists and it is a different entry…
   and same.get("own_uid"):                     — …that has its own code
    uid = same["own_uid"]                       — take that code
    return {"sign_type": "Type_1", "sign_structure": "atomic",   — the form is that sign, not a compound
            "structural_hint": "uid_via_same_name_sign", ...}   — note: code taken from the @sign of the same name (P02)
```

**Project names**
- `_classify_entity_base` (lines 318-346) is the basic classification (rules 3.1, 3.2, 3.3, 3.6). The leading underscore marks it as an internal helper.
- `classify_entity` (lines 300-315) adds rule 3.5 on top of it. Example from the docstring: the form |HI×BAD| is the sign KAM, U+12130.

**3.6. Nothing applies → no code**

Lines 345-346

```text
return {"sign_type": "Type_3", "sign_structure": "not_identified",   — no code and no decomposition
        "structural_hint": "", "own_uid": "", "component_uids": []}   — the row stays in the catalogue, but without a code
```

## 4. Names Found Only In The Syllabaries 

Such names are linked to OSL only when an unambiguous match exists.      
Five outcomes are possible:
• the name matches the name of an OSL sign that has a code point  -that code point is assigned (19 names);
• the name matches the @v value of exactly one simple sign.       -that sign’s code point is assigned (53);
• the name matches the value of exactly one compound sign         -the entry becomes a cross-reference to that compound sign (34; SIPA → |PA.LU|);
• there are multiple candidates                                   -the entry is flagged as ambiguous, and no code point is assigned (6);
• there are no matches                                            -no code point is assigned (2,289, mostly archaic signs of the Uruk period).

Lines 739-764 (function `link_syllabary_rows`)

```text
for r in v8_rows:                                           — go through all catalogue rows
    if r["sign_source"] == "OSL" or r["unicode_id"]:        — skip OSL rows and rows that already have a code…
        continue                                            — …only syllabary-only rows without a code remain
    key = reading_key(normalize_name(r["sign_name"]))       — normalise the name: "SIPA" → "sipa"
    owners = value_owner.get(key, set())                    — which OSL signs have this string as a @v value?
    if key in name_uid:                                     — 4.1: the name is itself an OSL sign name with a code
        uid, ucun = name_uid[key]                           — take that code and glyph
        r["unicode_id"], r["sign_grapheme"] = uid, ucun or unicode_ref.get(uid, "")   — write them into the row
        r["structural_hint"] = "unicode_via_osl_name"       — note how the link was made
        linked["unicode_via_osl_name"] += 1                 — count it (19)
    elif len(owners) == 1:                                  — exactly one OSL sign has this value
        kind, target, ucun = next(iter(owners))             — take that one owner
        if kind == "atomic":                                — 4.2: the owner is a simple sign
            r["unicode_id"], r["sign_grapheme"] = target, ucun or unicode_ref.get(target, "")   — take its code and glyph
            r["structural_hint"] = "unicode_via_osl_value"  — note how the link was made
            linked["unicode_via_osl_value"] += 1            — count it (53)
        else:                                               — 4.3: the owner is a compound
            r["typePhonetic_Version"] = "Syllabary Name Of OSL Compound"   — the row stops being a "simple sign"
            r["compound_form"] = target                     — and points to the compound, e.g. "|PA.LU|"
            r["structural_hint"] = "osl_value_of_compound"  — note how the link was made
            linked["osl_value_of_compound"] += 1            — count it (34)
    elif len(owners) > 1:                                   — 4.4: several OSL signs have this value
        r["structural_hint"] = "osl_value_ambiguous"        — only marked, no link, no code
        linked["osl_value_ambiguous"] += 1                  — count it (6)
    else:                                                   — 4.5: no OSL sign has this value
        linked["no_osl_match"] += 1                         — count it (2,289); the row stays without a code
```

**Project names**
- `v8_rows` are all rows of the catalogue (`sign_catalogue_v13.csv`) before it is written. The name `v8` is historical (catalogue version 8).
- `sign_source` is the origin of a row: `OSL`, `Uruk2`, `Syllabary_CM` or `Additional Sources` (set in `build_v8_rows` and `build_syllabary_only_rows`).
- `normalize_name` (lines 154-155) removes the pipes `|…|` and turns subscript digits into plain digits: `|KA₂.AN|` → `KA2.AN`.
- `reading_key` (lines 670-671) turns subscript digits into plain digits and lowers the case: `SIPA` → `sipa`, `sib₂` → `sib2`.
- `value_owner` (lines 724-737) maps a normalised `@v` value to the set of its owners: `("atomic", code, glyph)` for simple signs with a code, `("compound", form, "")` for compounds. For *sipa* it holds one owner: `("compound", "|PA.LU|", "")`.
- `name_uid` (lines 723-728) maps a normalised OSL name to `(code, glyph)`, only for entries with their own code.
- `reading_by_form` is the compound reading table built in Step 3 (`build_compound_table`, lines 605-656): compound → its readings joined by `|`.
- `clean_osl_value` (lines 661-667) is applied to every value before it enters `value_owner`. It drops values tagged `%akk` and values of several words, and removes a final `?`.
- `typePhonetic_Version` is the reading status of a catalogue row (six values, `4.doc_sign_catalogue_v13.md`, § 6). Only rows with `Single Sign Reading` enter the parser's dictionary of simple signs.
- `linked` (line 738) is a counter. Its totals are printed when script 06 runs.

## 5. Parsing The Corpus 

*Each ATF reading is resolved to a sign name. Simple signs are tried first, then attested compound readings. Names written in capitals and qualified readings such as reading(SIGN) are looked up by name.*

`07_parse_atf_to_tokens_v14.py`, lines 504-524 (function `resolve_single_piece`)

```text
m = QUALIFIER_RE.match(text)                    — is the piece a qualified reading like "sipa(|PA.LU|)"?
if m and (m.group(2)[:1].isupper()              — the part in brackets is a sign name in capitals…
          or m.group(2).startswith("|")):       — …or a compound name in pipes
    hit = lookup_sign_name(m.group(2))          — then the SIGN in brackets decides, not the reading
    if hit:                                     — the sign is in the catalogue…
        return hit[0], hit[1], "QUALIFIER"      — …return its name and kind; source = QUALIFIER
    return text, "unresolved", ""               — the sign in brackets is unknown: unresolved
norm = normalize_name(text)                     — normalise the reading: "sipa" stays "sipa", "du₁₁" becomes "du11"
if norm in simple_dict:                         — 1) simple signs first
    return simple_dict[norm], "atomic", ""      — found: a simple sign
if norm in attested_dict:                       — 2) then attested readings of compounds
    cf = attested_dict[norm]                    — the compound, e.g. "|PA.LU|"
    return cf, "compound", source_by_form.get(cf, "")   — found: a compound, with the source of its reading (OSL, DIRI…)
# v14.3: fallback for ş/ţ (syllabaries) vs ṣ/ṭ (ATF)
folded = fold_emphatics(norm)                   — 3) replace ş/ţ by ṣ/ṭ
if folded in FOLDED_SIMPLE:                     — look again among simple signs with this spelling
    return FOLDED_SIMPLE[folded], "atomic", ""  — found: a simple sign
# v14: a sign NAME written in ATF (capitals or pipes)
if text[:1].isupper() or text.startswith("|"):  — 4) the piece is written as a sign name (DU, |LAGAB×TIL|)
    hit = lookup_sign_name(text)                — look it up by name
    if hit:                                     — found…
        return hit[0], hit[1], ""               — …return its name and kind
```

If none of the steps succeeds, line 525 returns `text, "unresolved", ""`. Such tokens go to `warnings.csv` and to file P12.

**Project names**
- `QUALIFIER_RE` (line 469) is the pattern of a qualified reading: `reading(SIGN)`.
- `lookup_sign_name` (lines 457-466) finds a sign by name in `NAME_INDEX`, trying ATF spellings: `x` as ×, `+` as `.`.
- `NAME_INDEX` (line 412, built by `build_name_index`, lines 433-451) maps every sign name of the catalogue to `(name, kind)`: simple signs, parent names and compound forms.
- `normalize_name` in script 07 (lines 46-47) also lowers the case. This differs from the function with the same name in script 06, which keeps the case.
- `simple_dict` (function `load_simple_dict`, lines 90-118) maps a reading to a simple sign. It is built only from rows with `typePhonetic_Version = "Single Sign Reading"`.
- `attested_dict` and `source_by_form` (function `load_compound_dicts`, lines 121-150) map an attested reading to a compound, and a compound to the source of its reading.
- `fold_emphatics` and `FOLDED_SIMPLE` (lines 56-61, filled at lines 115-117) are a fallback index for one spelling difference: the syllabaries write ş, ţ (cedilla), OSL and CDLI write ṣ, ṭ (dot below).

## 6. grapheme.csv 

*The code is copied from the catalogue. Nothing is decided anew at this step.*

**6.1. A sign's own row wins**

`08_tokens_to_grapheme_v14.py`, lines 162-166 and 180-182 (function `load_sign_lookup`)

```text
if not form and row["sign_name"] not in own_row:   — a row WITHOUT osl_form = the sign's own row; take the first one only
    own_row[row["sign_name"]] = {                  — remember it under the sign name
        "unicode_id": row["unicode_id"],           — its code
        "sign_grapheme": row["sign_grapheme"],     — its glyph
        "unicodeTrLit": row["unicodeTrLit"]}       — its Unicode transliteration
...
for name, info in own_row.items():                 — after all rows are read
    if info["unicode_id"]:                         — if the sign's own row has a code…
        atomic_lookup[name] = info                 — …it replaces whatever row came first (fix P15)
```

**Project names**
- `form` is the `osl_form` column of the catalogue row: the name of an OSL `@form` (a variant), or empty for the sign itself.
- `own_row` (line 135) holds the sign's own rows. The fix was needed because a `@form` row of ANOTHER sign could come first and give a wrong code: for example *da* took U+12009 (A₂) instead of U+12055 (DA), 74,102 rows of grapheme.csv.
- `atomic_lookup` (line 127) is the final dictionary sign name → `{unicode_id, sign_grapheme, unicodeTrLit}` used for every simple-sign token.

**6.2. One row per component**

Lines 507-513 (function `process_tokens`)

```text
for position, unicode_id, sign_grapheme in components:   — for each component of the compound, in order
    records.append({**base,                    — one new row, with the tablet's metadata
                    "unicode_id": unicode_id,  — the component's own code (PA: U+1227A)
                    "sign_grapheme": sign_grapheme,   — its glyph (𒉺)
                    "sign_trlitScien": row["resolved_name"],   — the name of the whole compound (|PA.LU|)
                    "sign_phonetic": row["raw_atf_token"],     — the reading as written in ATF (sipa)
                    "is_compound": "COMPOUND",                 — the row belongs to a compound
                    "component_position": position})           — the position of the component (1, 2, …)
```

**Project names**
- `components` are taken from `compound_components` (built by `load_sign_lookup`): compound `[(position, code, glyph), …]`, sorted by position. Only the components of the first OSL entry of a compound are used (fix P06).
- `base` (lines 482-495) is the part shared by all rows of one token: `sign_type`, `sign_function`, `word_id`, `confidence`, `source`, CDLI metadata.
- `records` is the list of all rows written to grapheme.csv.
- `resolved_name` and `raw_atf_token` are columns of `atf_tokens.csv`: the sign found by script 07 and the reading as it stands in the transliteration.

**6.3. OSL placeholders without a code**

Lines 107-113 and 152-153

```text
CODE_POINT_RE = re.compile(r"^U\+[0-9A-F]{4,6}( \[unverified\])?$")   — what a real code looks like: "U+" + 4-6 hex digits, optionally " [unverified]"

def is_code_point(value: str) -> bool:         — is this value a real code?
    """..."""                                  — (lines 111-112) docstring
    return bool(CODE_POINT_RE.match(value.strip()))   — True for "U+1227A", False for "X", "O", "?" or ""
...
if not is_code_point(uid):                     — a component of a compound is a placeholder…
    uid, glyph = "", ""                        — …keep the component, but without code and glyph (fix P07)
```

**Project names**
- `CODE_POINT_RE` accepts codes marked ` [unverified]`. They count as codes in grapheme.csv and can be filtered out at the analysis stage.
- `X`, `O`, `?` are placeholders in `@useq` lines of `osl.asl` for a component that has no code (e.g. |NA₂.X|).

**6.4. No code in the catalogue  -empty `unicode_id`**

Lines 516-520

```text
info = atomic_lookup.get(row["resolved_name"])    — look up the code of the simple sign found by script 07
if info is None:                                  — the sign name is not in the catalogue at all…
    missing.setdefault(row["resolved_name"], []).append(   — …record it as a warning…
        (row["word_id"], meta.get("provenance",""), meta.get("period_index","")))   — …with the word, the site and the period
    info = {"unicode_id": "", "sign_grapheme": "", "unicodeTrLit": ""}   — write the row anyway, with empty code and glyph
```

**Project names**
- `missing` (line 450) collects unknown names. It is written to `warnings_grapheme.csv`.
- `meta` is the CDLI metadata of the tablet (`provenance`, `period_index`, `is_school_text` and others).
- A syllabary name such as KA.AN.RA *is* in the catalogue, but with an empty code. In that case `atomic_lookup.get()` returns a record with `""`, not `None`. The token is written without a code and does not reach `warnings_grapheme.csv`. Such tokens are collected separately by script 10 in file P09 (30 names, 1,537 tokens).
