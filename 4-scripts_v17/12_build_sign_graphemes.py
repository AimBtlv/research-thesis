#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Name: 12_build_sign_graphemes.py
Description: Workflow Stage 1, Step 4b. Graphemes of every sign of the
             catalogue. This is the place where the identity of a grapheme is
             decided, once for every sign name, before the corpus is parsed.
             For every name of sign_catalogue_v13.csv (sign_name, osl_form,
             compound_form):
               1. the modifiers are normalised: kept @g (gunû), @s (šešig),
                  @t (tenû), @n (nutillû); removed @c @f @z @k @v @r @h, the
                  rotations (@90 ...) and the variant marks ~a, ~b;
               2. the name is decomposed on two levels:
                  - shallow: only signs standing beside each other are split
                    ('.' sequence, '+' joined, '&' one above the other);
                    a sign with '×' (inscribed), '%' (crossed), '@' between
                    two signs (opposed) or 'n×' (repeated) stays ONE grapheme;
                  - deep: every operator is split, down to the simple signs;
               3. the decisions of the professor (file P16 of the manual
                  check, applied by 11_apply_manual_check.py and written to
                  output/step6/professor_grapheme_rules.csv) replace the
                  automatic result of their sign.
             The Unicode code point is NOT used to identify a grapheme: it
             only displays the sign. The functions of this script are also
             used by 08 (a name that is not in the table) and by the
             comparison with the gold standard.
             Run order: after 06 and 11, before 07 (see 00_run_pipeline.py).
             Outputs (output/step4/):
               sign_graphemes.csv         one row per sign name
               sign_graphemes_report.md   summary of the run
Author: Aima
Date: 2026-12-11
Version: 1.0
Usage: python3 12_build_sign_graphemes.py
"""

import csv
import re
import sys
from collections import Counter
from pathlib import Path

# --- Paths (relative to the repository: research-thesis/<scripts folder>/<this file>) ---
HERE = Path(__file__).resolve().parent
OUT = HERE / "output"
CATALOGUE = OUT / "step4" / "sign_catalogue_v13.csv"
PROFESSOR_RULES = OUT / "step6" / "professor_grapheme_rules.csv"     # written by 11
OUTPUT_TABLE = OUT / "step4" / "sign_graphemes.csv"
OUTPUT_REPORT = OUT / "step4" / "sign_graphemes_report.md"

# --- Modifiers (professor's notes, point 3) ---
KEEP_MODIFIERS = {"g", "s", "t", "n"}               # gunû, šešig, tenû, nutillû
DROP_MODIFIERS = {"c", "f", "z", "k", "v", "r", "h"}  # position / writing variants
# @ + digits (@90, @180) = rotation: always dropped
# ~a, ~b = variant form of OSL: dropped (open question 3 of the professor)
DROP_VARIANT_MARKS = True

# separator of graphemes inside one cell of sign_graphemes.csv and grapheme.csv
# (sign names never contain a space)
SEP = " "

SUBSCRIPT = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
PLACEHOLDERS = {"X", "O", "?", "N"}
# a number sign written as count(SIGN), e.g. 1(BAN₂), 4(AŠ), 3(U@c)@v,
# N/3(DIŠ): one grapheme; its modifiers are normalised like any other
NUMERAL_SIGN = re.compile(r"([\dN]+(?:/\d+)?)\(([^()]+)\)((?:@[a-z0-9]+|~[a-z0-9]+)*)")
NUMERAL_START = re.compile(r"([\dN]+(?:/\d+)?)\(([^()]+)\)")
# names of sign lists: the digits are a number, not an index (N07, LAK123)
LIST_PREFIXES = {"N", "C", "LAK", "REC", "ZATU", "KWU", "BAU", "ELLES", "ABZL", "MZL",
                 "RSP", "HZL", "ABZ"}


# =============================================================================
# 1. NORMALISATION OF THE WRITING OF A NAME
# =============================================================================

def normalise_writing(name: str) -> str:
    """One way of writing a sign name: no outer pipes, subscript indices,
    × for the ASCII x operator, Ŋ for Ĝ, Š for SZ. The modifiers are not
    touched here (see the parser)."""
    s = name.strip().strip("|").strip()
    s = s.replace("Ĝ", "Ŋ").replace("G̃", "Ŋ").replace("SZ", "Š")
    # ASCII x between two signs is the operator × (GA2xNUN, |ENxGAN2@t|)
    s = re.sub(r"(?<=[A-ZŠŊṢṬḪ0-9₀-₉)])x(?=[A-ZŠŊṢṬḪ(0-9])", "×", s)
    # also after a modifier or a variant mark (|DUG~bxDIN|, |GA₂@gxX|)
    s = re.sub(r"(?<=[@~][a-z])x(?=[A-ZŠŊṢṬḪ(])", "×", s)
    # ASCII index digits after a capital letter -> subscript (ŠU2 -> ŠU₂);
    # digits after '@' (@90) and before '×' (3×AN) are not indices
    # (sign-list numbers such as N07, LAK123, C703 keep plain digits)
    s = re.sub(r"([A-ZŠŊṢṬḪ]+)(\d+)",
               lambda m: m.group(0) if m.group(1) in LIST_PREFIXES
               else m.group(1) + m.group(2).translate(SUBSCRIPT), s)
    return s


# =============================================================================
# 2. PARSER OF A SIGN NAME (OSL notation)
# =============================================================================
# Precedence, from the weakest to the strongest operator:
#   '.' and '+'        signs beside each other / joined
#   '×'                second sign inscribed in the first (right-associative:
#                      GA₂×NUN&NUN = GA₂×(NUN&NUN), as in OSL)
#   '&' '%' '@'        above, crossed, opposed
#   n×                 repetition (3×AN)
#   modifiers          @g @s @t @n (kept), others removed
# A '@' followed by a lower-case letter or a digit is a modifier;
# a '@' followed by a sign name or '(' is the operator "opposed".

class Node:
    """kind: 'atom' (name), 'group' (bracketed, with modifiers), 'seq'
    (list of parts), 'bin' (op, left, right), 'rep' (n, part)."""
    __slots__ = ("kind", "name", "mods", "parts", "op", "n")

    def __init__(self, kind, name="", mods=None, parts=None, op="", n=0):
        self.kind, self.name, self.mods = kind, name, mods or []
        self.parts, self.op, self.n = parts or [], op, n


class ParseError(Exception):
    pass


class Parser:
    def __init__(self, text: str, log: set):
        self.s, self.i, self.log = text, 0, log

    def peek(self, k=0):
        j = self.i + k
        return self.s[j] if j < len(self.s) else ""

    def parse(self) -> Node:
        m = NUMERAL_SIGN.fullmatch(self.s)
        if m:                                       # 1(BAN₂): a number sign
            self.log.add("numeral_sign")
            count, inner, after = m.groups()
            inner_name = Parser(inner, self.log).primary_text()
            self.s, self.i = after, 0
            return Node("atom", name=f"{count}({inner_name})", mods=self.modifiers())
        node = self.seq()
        if self.i != len(self.s):
            raise ParseError(f"unexpected '{self.s[self.i:]}'")
        return node

    def seq(self) -> Node:
        parts = [self.xexpr()]
        while self.peek() in (".", "+"):
            self.i += 1
            parts.append(self.xexpr())
        return parts[0] if len(parts) == 1 else Node("seq", parts=parts)

    def xexpr(self) -> Node:
        left = self.bexpr()
        if self.peek() == "×":
            self.i += 1
            # a '+' after '×' continues the inscribed argument, as in the
            # names of the syllabary (UD×U+U+U = |UD×(U.U.U)|, KA×ME+ME =
            # |KA×(ME.ME)|); the same rule is used by the parser (07)
            right = [self.xexpr()]
            while self.peek() == "+":
                self.i += 1
                right.append(self.xexpr())
                self.log.add("plus_inside_times")
            right = right[0] if len(right) == 1 else Node("seq", parts=right)
            return Node("bin", op="×", parts=[left, right])
        return left

    def bexpr(self) -> Node:
        left = self.unary()
        while True:
            c = self.peek()
            if c in ("&", "%"):
                self.i += 1
                left = Node("bin", op=c, parts=[left, self.unary()])
            elif c == "@" and (self.peek(1).isupper() or self.peek(1) == "("):
                self.i += 1
                left = Node("bin", op="@", parts=[left, self.unary()])
            else:
                return left

    def unary(self) -> Node:
        m = re.match(r"(\d+)×", self.s[self.i:])
        if m:                                       # 3×AN, (4×ZA)×KUR
            self.i += m.end()
            return Node("rep", n=int(m.group(1)), parts=[self.primary()])
        return self.primary()

    def primary(self) -> Node:
        if self.peek() == "(":
            self.i += 1
            inner = self.seq()
            if self.peek() != ")":
                raise ParseError("missing ')'")
            self.i += 1
            mods = self.modifiers()
            if not mods:
                return inner                        # brackets only group
            self.log.add("modifier_on_group")       # (GIŠ%GIŠ)@g
            return Node("group", mods=mods, parts=[inner])
        m = NUMERAL_START.match(self.s[self.i:])
        if m:                                       # number sign inside a compound
            self.log.add("numeral_sign")
            self.i += m.end()
            inner = Parser(m.group(2), self.log).primary_text()
            return Node("atom", name=f"{m.group(1)}({inner})", mods=self.modifiers())
        m = re.match(r"[^.+×&%@()~]+", self.s[self.i:])
        if not m:
            raise ParseError(f"no sign name at '{self.s[self.i:]}'")
        self.i += m.end()
        name = m.group(0)
        if name in PLACEHOLDERS:
            self.log.add("placeholder")
        return Node("atom", name=name, mods=self.modifiers())

    def primary_text(self) -> str:
        """A simple sign with its modifiers, written back (inside a number sign)."""
        node = self.primary()
        return render(node, top=False)

    def modifiers(self) -> list:
        """Read @g@s..., @90 and ~a after a name or a bracket. Returns the
        KEPT modifiers; the removed ones are written to the log."""
        kept = []
        while True:
            m = re.match(r"@([a-z]+|\d+)", self.s[self.i:])
            if m:
                self.i += m.end()
                mod = m.group(1)
                if mod in KEEP_MODIFIERS:
                    kept.append(mod)
                elif mod.isdigit() or mod in DROP_MODIFIERS:
                    self.log.add(f"removed_@{mod}")
                else:
                    kept.append(mod)
                    self.log.add(f"unknown_modifier_@{mod}")
                continue
            m = re.match(r"~([a-z]+\d*)", self.s[self.i:])
            if m:
                self.i += m.end()
                if DROP_VARIANT_MARKS:
                    self.log.add(f"removed_~{m.group(1)}")
                else:
                    kept.append("~" + m.group(1))
                continue
            return kept


# =============================================================================
# 3. WRITING A NODE BACK AND THE TWO LEVELS
# =============================================================================

def mods_text(mods):
    return "".join(m if m.startswith("~") else "@" + m for m in mods)


def render(node: Node, top=True) -> str:
    """Canonical OSL-like writing of a node (pipes around compounds). Brackets
    as in OSL: around a complex operand of an operator, never inside a
    plain sequence (|KA×GAN₂@t.ŠA|, |GA₂×(NUN&NUN)|, |(LAGAB×U)&(LAGAB×U)|)."""
    if node.kind == "atom":
        return node.name + mods_text(node.mods)
    if node.kind == "group":
        inner = "(" + render(node.parts[0], False) + ")" + mods_text(node.mods)
    elif node.kind == "seq":
        inner = ".".join(render(p, False) for p in node.parts)
    elif node.kind == "rep":
        inner = f"{node.n}×" + render_operand(node.parts[0])
    else:                                            # bin
        inner = render_operand(node.parts[0]) + node.op + render_operand(node.parts[1])
    return f"|{inner}|" if top else inner


def render_operand(node: Node) -> str:
    """An operand of an operator: brackets around anything that is not a
    simple sign (with or without modifiers) or a bracketed group."""
    if node.kind in ("atom", "group"):
        return render(node, top=False)
    return "(" + render(node, top=False) + ")"


def shallow(node: Node) -> list:
    """Split '.', '+' and '&'; everything else is one grapheme."""
    if node.kind == "seq":
        return [g for p in node.parts for g in shallow(p)]
    if node.kind == "bin" and node.op == "&":
        return shallow(node.parts[0]) + shallow(node.parts[1])
    return [render(node)]


def deep(node: Node) -> list:
    """Split every operator, down to the simple signs. A modifier written on a
    bracketed group, (GIŠ%GIŠ)@g, belongs to the whole group, so the group
    stays one grapheme (marked 'modifier_on_group' in the log)."""
    if node.kind == "seq" or node.kind == "bin":
        return [g for p in node.parts for g in deep(p)]
    if node.kind == "rep":
        return deep(node.parts[0]) * node.n
    return [render(node)]


def decompose(name: str) -> dict:
    """Sign name of the parser -> dict with normalised name, both levels, log."""
    log = set()
    members = [m.strip() for m in name.split(" + ") if m.strip()]   # sequence token
    if len(members) > 1:
        log.add("sequence_token")
    norm, sh, dp = [], [], []
    for m in members:
        text = normalise_writing(m)
        try:
            node = Parser(text, log).parse()
        except ParseError as e:
            log.add(f"parse_error:{e}")
            norm.append(text)
            sh.append(text)
            dp.append(text)
            continue
        norm.append(render(node))
        sh += shallow(node)
        dp += deep(node)
    return {"normalised_name": " + ".join(norm), "shallow": sh, "deep": dp,
            "log": sorted(log)}


# =============================================================================
# 4. THE TABLE OF THE CATALOGUE
# =============================================================================

TABLE_FIELDS = ["sign_name", "name_role", "grapheme_name", "shallow", "n_shallow",
                "deep", "n_deep", "levels_differ", "decomposition_source",
                "professor_check_id", "log"]


def load_table(path=OUTPUT_TABLE) -> dict:
    """sign name -> row of sign_graphemes.csv (used by 08 and by the gold comparison)."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r["sign_name"]: r for r in csv.DictReader(f)}


def catalogue_names(path) -> dict:
    """Every sign name of the catalogue with the roles it plays there:
    'sign' (sign_name of an OSL / syllabary entry), 'form' (osl_form),
    'compound' (compound_form)."""
    roles = {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            for col, role in (("sign_name", "sign"), ("osl_form", "form"),
                              ("compound_form", "compound")):
                name = r.get(col, "").strip()
                if name:
                    roles.setdefault(name, set()).add(role)
    return roles


def load_professor_rules(path) -> dict:
    """sign name -> {'shallow': [...], 'deep': [...], 'check_id': ...}. An empty
    cell keeps the automatic result of that level."""
    rules = {}
    if not path.exists():
        return rules
    with open(path, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            rules[r["sign_name"]] = {
                "shallow": r.get("shallow", "").split(),
                "deep": r.get("deep", "").split(),
                "check_id": r.get("check_id", "")}
    return rules


def main():
    if not CATALOGUE.exists():
        sys.exit(f"[ERROR] not found: {CATALOGUE}\n        run 06_build_sign_catalogue_v13.py first")
    roles = catalogue_names(CATALOGUE)
    rules = load_professor_rules(PROFESSOR_RULES)
    print(f"[1] {len(roles):,} sign names in {CATALOGUE.name}; "
          f"{len(rules)} decisions of the professor ({PROFESSOR_RULES.name})")

    rows, logs, unused_rules = [], Counter(), set(rules)
    for name in sorted(roles):
        d = decompose(name)
        source, check_id = "RULES", ""
        rule = rules.get(name)
        if rule:
            unused_rules.discard(name)
            d["shallow"] = rule["shallow"] or d["shallow"]
            d["deep"] = rule["deep"] or d["deep"]
            source, check_id = "PROFESSOR", rule["check_id"]
        for item in d["log"]:
            logs[item.split(":")[0]] += 1
        rows.append({"sign_name": name, "name_role": ";".join(sorted(roles[name])),
                     "grapheme_name": d["normalised_name"],
                     "shallow": SEP.join(d["shallow"]), "n_shallow": len(d["shallow"]),
                     "deep": SEP.join(d["deep"]), "n_deep": len(d["deep"]),
                     "levels_differ": "yes" if d["shallow"] != d["deep"] else "",
                     "decomposition_source": source, "professor_check_id": check_id,
                     "log": "; ".join(d["log"])})

    OUTPUT_TABLE.parent.mkdir(parents=True, exist_ok=True)
    with open(OUTPUT_TABLE, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=TABLE_FIELDS)
        w.writeheader()
        w.writerows(rows)

    n_differ = sum(1 for r in rows if r["levels_differ"])
    n_prof = sum(1 for r in rows if r["decomposition_source"] == "PROFESSOR")
    lines = ["# Sign graphemes (Step 4b)", "",
             f"- sign names in the catalogue: {len(rows):,}",
             f"- distinct graphemes, shallow level: "
             f"{len({g for r in rows for g in r['shallow'].split()}):,}",
             f"- distinct graphemes, deep level: "
             f"{len({g for r in rows for g in r['deep'].split()}):,}",
             f"- names whose two levels differ: {n_differ:,}",
             f"- names decided by the professor (P16): {n_prof}",
             f"- decisions of the professor for a name not in the catalogue: {len(unused_rules)}",
             "", "## Log of the decomposition (number of names)", "",
             "| log item | names |", "|---|---|",
             *[f"| {k} | {v:,} |" for k, v in logs.most_common()]]
    if unused_rules:
        lines += ["", "Names of P16 not found in the catalogue: " + ", ".join(sorted(unused_rules))]
    OUTPUT_REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines[2:8]))
    print(f"[2] written: {OUTPUT_TABLE}\n            {OUTPUT_REPORT}")


if __name__ == "__main__":
    main()
