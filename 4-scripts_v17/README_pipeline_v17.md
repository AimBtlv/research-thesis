# Pipeline v17: graphemic workflow

Scripts of Stage 1 (data annotation) of the thesis *Signs in School and Other Texts of the Old Babylonian Period*. Run of 11.12.2026; all numbers below are counted from the output files of that run.

The pipeline turns the CDLI transliterations (ATF) into `grapheme.csv`: one row per token (one reading of the transliteration and the sign it stands for), with the graphemes of that sign on two levels of decomposition. What counts as a grapheme is decided **once, in the sign catalogue** (Step 4b), not while the corpus is parsed. Readings are only the key that leads from the transliteration to the sign; they are not analysed.

## Run

```bash
cd research-thesis/4-scripts_v17
python3 00_run_pipeline.py              # whole pipeline, about 2 minutes
python3 00_run_pipeline.py --list       # list the steps only
python3 00_run_pipeline.py --from 12    # from script 12 to the end
```

| Order | Script | Step | Output |
|---|---|---|---|
| 1 | `01_build_syllabary_CM.py` | 1.1 | `step1/Syllabary_CM.csv` (19,338 rows, without Uruk2) |
| 2 | `02_join_unicode_syllabary_CM.py` | 1.2 | 776 signs matched, 458 left for OSL, 18 disagreements |
| 3 | `03_build_rest_unicode_signs.py` | 1.3 | 458 signs described from OSL |
| 4 | `04_join_matched_rest_signs.py` | 1.4 | 1,234 Unicode signs (1,032 with a reading) |
| 5 | `05_build_diri_lexical_list.py` | 2 | Diri list, 4,084 lines |
| 6 | `06_build_sign_catalogue_v13.py` | 3-4 | `step4/sign_catalogue_v13.csv` (8,515 rows) |
| 7 | `11_apply_manual_check.py` | 6.0b | decisions of the professor applied (nothing on the first run) |
| 8 | `12_build_sign_graphemes.py` | 4b | `step4/sign_graphemes.csv` (4,518 sign names) |
| 9 | `07_parse_atf_to_tokens_v15.py` | 5.1 | `step5/atf_tokens.csv` (2,284,702 tokens) |
| 10 | `08_tokens_to_grapheme_v15.py` | 5.2 | `step5/grapheme.csv` (2,085,862 rows) |
| 11 | `09_verify_pipeline.py` | check | PASS / DIFF table |
| 12 | `10_build_manual_check.py` | 6.0a | `manual_check_v2/P02-P16` |

## Step 4b: graphemes of the signs

A grapheme is a sign identified by its OSL name after normalisation; the Unicode code point only displays it. For every name of the catalogue, script 12:

1. normalises the writing (`ŠU2` → `ŠU₂`, ASCII `x` → `×`);
2. keeps the modifiers `@g` (gunû), `@s` (šešig), `@t` (tenû), `@n` (nutillû) and removes `@c @f @z @k @v @r @h`, rotations (`@90`) and variant marks (`~a`);
3. decomposes the name on two levels:
   - **shallow**: `.` (sequence), `+` (joined) and `&` (above) are split; `×`, `%`, `@` between two signs and `n×` keep the sign as one grapheme;
   - **deep**: every operator is split, down to the simple signs;
4. applies the professor's decisions of file P16.

Precedence of the operators, weakest first: `.` `+`, then `×`, then `&` `%` `@`, then repetition, then modifiers. Special cases are recorded in the column `log` (`plus_inside_times`, `modifier_on_group`, `numeral_sign`, `placeholder`, `removed_@c` ...).

Result: 4,518 names; 2,112 distinct graphemes on the shallow level and 859 on the deep level; the two levels differ for 1,658 names.

## grapheme.csv (one row = one token)

| Group | Columns |
|---|---|
| position | `artifact_id`, `word_id`, `line_num`, `line_ref` |
| reading (lookup key only) | `reading`, `token_kind`, `confidence`, `source` |
| sign | `sign_name`, `grapheme_name`, `unicode_id`, `sign_grapheme` |
| graphemes | `shallow`, `n_shallow`, `deep`, `n_deep`, `decomposition_source` |
| text | `determinative`, `editorial_state` |
| tablet | `corpus_id`, `genre_name`, `provenance`, `modern`, `archaeological_context`, `period_index`, `period_dates`, `languages`, `is_school_text`, `genre_uncertain`, `period_uncertain`, `provenience_uncertain` |

Graphemes inside a cell are separated by a space. Example: *iti* → |UD×(U.U.U)| → shallow `|UD×(U.U.U)|`, deep `UD U U U`. The run gives 2,248,568 graphemes on the shallow level and 2,352,192 on the deep level (597 and 333 distinct graphemes in the corpus).

## Manual check

`10` builds the questions, the professor answers in the column `decision`, `11` applies the answers before the next run (`--from 11`). Answers are kept in `2-dataset/DataProfile/step6/professor_decisions.csv`.

| File | Rows | Question | Decisions |
|---|---|---|---|
| P02 | 16 | compound name that is also a simple sign (log) | CONFIRM, REJECT, UNSURE |
| P09 | 3 | syllabary name without Unicode | LINK_TO_OSL, KEEP_AS_NAME, NOT_A_SIGN, UNSURE |
| P10 | 702 | one reading, two signs (OSL / catalogue) | USE_OSL, KEEP_CATALOGUE, NORMALISATION, UNSURE |
| P11 | 18 | syllabary and OSL disagree about a Unicode sign | CONFIRM_OSL, USE_SYLLABARY, UNSURE |
| P12 | 461 | unresolved tokens | NEW_READING, EDITORIAL_MARKUP, BROKEN, KEEP_UNRESOLVED, PARSER_RULE, UNSURE |
| P15 | 30 | name that took the code of another sign (log) | CONFIRM, UNSURE |
| P16 | 826 | graphemes of the compound signs of the corpus | OK, CORRECT (+ `correct_shallow` / `correct_deep`), UNSURE |

## Validation

`09_verify_pipeline.py` compares every step with the reference numbers of this run. The gold standard (50 tablets, `goldStandard_v2/run_all.py`, Step 6.7) agrees with the pipeline on graphemes with F1 = 99.7 % on both levels (school 99.4 %, practical 99.9 %).

## Changes from v16

- the proto-cuneiform list Uruk2 is not used (01, 02: `USE_URUK2 = False`); 116 of 2.08 million tokens change, mostly sign names in qualifiers that now get their OSL name;
- new Step 4b (12): graphemes of every sign of the catalogue;
- 07: `line_ref` written by the parser; spans of several readings are not merged into one compound (`MERGE_READING_SPANS = False`, about 2,440 graphemes or 0.1 % differ); inferred readings are not used;
- 08: one row per token with the graphemes on both levels; the layer of the sign function (LOGO / SYLL, 08a, 08b) is removed;
- 10, 11: files about readings of compounds and Unicode components (P01, P03-P08, P13, P14) are no longer built; new file P16;
- 09: new reference numbers and checks of Step 4b.

## Open questions

1. Is `syllabary_uruk2.txt` the list to be removed?
2. Is `@r` removed? Are `~a`, `~b` removed?
3. A modifier on a bracketed group (`|UD.(GIŠ%GIŠ)@g.AN|`): one grapheme on the deep level?
4. Order of the components on the deep level (`×`: outer sign first; `&`: top first).
5. Are determinatives and numbers counted as graphemes?
6. *eš₁₈*: the syllabary gives AŠ, OSL (*eš₁₈-dar*) gives AŠ@t.
