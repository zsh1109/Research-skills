#!/usr/bin/env python3
"""Consistency check for a response letter in the house format.

Usage:
    python check_letter.py letter.docx [--revisions revisions.json] [--manuscript revised.docx|.tex]

Checks
  structure   Comment#n numbering continuous per reviewer; "Responses to Comment#n"
              matches the comment above it; reviewer Roman numerals in order;
              empty response slots.
  revisions   "Revision:" when a response has a single excerpt, "Revision 1..k" in
              sequence otherwise; "(in ...)" wording.
  references  (with --revisions) every "Section X", "Table N", "Fig. N" in labels and
              response text exists in the revised manuscript.
  excerpts    (with --revisions, using its manuscript or --manuscript) every quoted
              revision paragraph appears verbatim in the current manuscript — catches
              letters that quote an older version of the text.
Exit code 1 if any ERROR is found.
"""
import argparse
import json
import os
import re
import sys
import unicodedata

import docx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import letterfmt as lf  # noqa: E402
import scaffold_parse as sp  # noqa: E402

W = lf.W
GENERIC_LOC = re.compile(r"^(Abstract|Title|Index Terms|Keywords|Introduction|Conclusions?|References|"
                         r"Appendix.*|Acknowledg.*|Tables?|Figures?|Figs?\.?|Figures? and [Tt]ables?|"
                         r"Tables? and [Ff]igures?|Supplementary.*|Nomenclature|Highlights|Whole manuscript)$")


def norm(s):
    s = unicodedata.normalize("NFKC", s)
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = re.sub(r"[‐-‒–—−]", "-", s)
    s = re.sub(r"[​­]", "", s)
    return re.sub(r"\s+", " ", s).strip()


def is_blue(p, color):
    runs = [r for r in p.iter(W + "r") if "".join(t.text or "" for t in r.iter(W + "t")).strip()]
    if not runs:
        return False
    hit = 0
    for r in runs:
        rpr = r.find(W + "rPr")
        c = rpr.find(W + "color") if rpr is not None else None
        if c is not None and (c.get(W + "val") or "").upper() == color:
            hit += 1
    return hit / len(runs) >= 0.6


def manuscript_text(path):
    if path.lower().endswith(".tex"):
        import extract_revisions_tex as et
        return norm(et.plain_fulltext(path))
    import extract_revisions as er
    d = docx.Document(path)
    parts = []
    for el in er.body_elements(d):
        for p in el.iter(W + "p"):
            parts.append("".join(t for t, _ in er.scan_runs(p, None, None)))
    return norm(" ".join(parts))


SEC_TOKEN = r"(?:[IVXLC]+(?:\.[A-Z](?:\.\d+)?)?|\d+(?:\.\d+)*)"
RE_SEC_REF = re.compile(r"\bSections?\s+(%s(?:\s*(?:[-–]|,|and|to)\s*%s)*)" % (SEC_TOKEN, SEC_TOKEN))
RE_TAB_REF = re.compile(r"\bTables?\s+((?:[IVXLC]+|\d+)(?:\s*(?:[-–]|,|and)\s*(?:[IVXLC]+|\d+))*)")
RE_FIG_REF = re.compile(r"\b(?:Figs?\.|Figures?)\s*((?:\d+)(?:\s*(?:[-–]|,|and)\s*\d+)*)")


def tokens(s, tok):
    return re.findall(tok, s)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("letter")
    ap.add_argument("--revisions")
    ap.add_argument("--manuscript")
    ap.add_argument("--color", default=lf.REV_COLOR)
    a = ap.parse_args()

    doc = docx.Document(a.letter)
    res = sp.parse(doc)
    errors, warns, notes = [], [], []

    # ------------------------------------------------------------- structure
    expected_roman = 1
    owner, last_c, comments_seen, pending = "E", 0, {}, None
    for k, d in res["events"]:
        if k == "reviewer":
            rn, num = d
            if rn != lf.roman(expected_roman):
                errors.append("Reviewer heading '%s. Reviewer # %d' — expected Roman numeral %s"
                              % (rn, num, lf.roman(expected_roman)))
            expected_roman += 1
            if pending is not None:
                errors.append("%s: Comment#%d has no 'Responses to Comment#%d'" % (owner, pending, pending))
            owner, last_c, pending = "R%d" % num, 0, None
        elif k == "comment":
            if pending is not None:
                errors.append("%s: Comment#%d has no 'Responses to Comment#%d'" % (owner, pending, pending))
            if d != last_c + 1:
                errors.append("%s: Comment#%d follows Comment#%d (numbering not continuous)" % (owner, d, last_c))
            last_c, pending = d, d
        elif k == "responses":
            if pending is None or d != pending:
                errors.append("%s: 'Responses to Comment#%d' does not match the comment above (Comment#%s)"
                              % (owner, d, pending))
            pending = None
    if pending is not None:
        errors.append("%s: Comment#%d has no 'Responses to Comment#%d'" % (owner, pending, pending))

    # ------------------------------------------------------------- slots
    rev = None
    sections, captions = set(), set()
    ms_text = None
    if a.revisions:
        with open(a.revisions, encoding="utf-8") as f:
            rev = json.load(f)
        sections = {s["label"] for s in rev["sections"]}
        captions = {c["label"] for c in rev["captions"]}
        ms_path = a.manuscript or rev.get("source")
        if ms_path and os.path.exists(ms_path):
            ms_text = manuscript_text(ms_path)
        else:
            warns.append("manuscript not found — excerpt verification skipped")
    sec_parts = {s.replace("Section ", "") for s in sections}
    tab_nums = {c.split(" ", 1)[1] for c in captions if c.startswith("Table")}
    fig_nums = {c.split(" ", 1)[1] for c in captions if not c.startswith("Table")}

    def check_refs(sid, text, where):
        if rev is None:
            return
        for m in RE_SEC_REF.finditer(text):
            for t in tokens(m.group(1), SEC_TOKEN):
                if t not in sec_parts:
                    warns.append("%s: %s mentions Section %s, not found in the revised manuscript" % (sid, where, t))
        for m in RE_TAB_REF.finditer(text):
            for t in tokens(m.group(1), r"[IVXLC]+|\d+"):
                if tab_nums and t not in tab_nums:
                    warns.append("%s: %s mentions Table %s, not found in the revised manuscript" % (sid, where, t))
        for m in RE_FIG_REF.finditer(text):
            for t in tokens(m.group(1), r"\d+"):
                if fig_nums and t not in fig_nums:
                    warns.append("%s: %s mentions Fig. %s, not found in the revised manuscript" % (sid, where, t))

    empty, n_check, n_excerpt, bad_excerpt = [], 0, 0, []
    ids = {}
    for s in res["slots"]:
        sid = s["id"]
        ids[sid] = ids.get(sid, 0) + 1
        if not s["filled"]:
            empty.append(sid)
            continue
        labels, body_before = [], False
        in_rev = False
        for el in s["content"]:
            if el.tag != W + "p":
                continue
            t = lf.para_text(el).strip()
            if not t:
                continue
            n_check += t.count("[[CHECK:")
            m = lf.RE_REVISION.match(t)
            if m and (is_blue(el, a.color) or t.startswith("Revision")):
                labels.append((m.group(1), m.group(2), t))
                in_rev = True
                loc = re.sub(r"^\((in\s+)?|\)$", "", m.group(2) or "").strip()
                if m.group(2) and not m.group(2).lower().startswith("(in "):
                    warns.append("%s: '%s' — write '(in %s)'" % (sid, t, loc))
                if not m.group(2):
                    warns.append("%s: '%s' has no location" % (sid, t))
                elif rev is not None and loc:
                    if loc.startswith("Section "):
                        for tk in tokens(loc[8:], SEC_TOKEN):
                            if tk not in sec_parts:
                                errors.append("%s: revision location '%s' does not exist in the manuscript" % (sid, loc))
                    elif re.match(r"^(Table|Fig\.|Figure)\s", loc):
                        if loc.replace("Figure ", "Fig. ") not in {c.replace("Figure ", "Fig. ") for c in captions}:
                            errors.append("%s: revision location '%s' does not exist in the manuscript" % (sid, loc))
                    elif not GENERIC_LOC.match(loc):
                        notes.append("%s: free-form revision location '%s'" % (sid, loc))
                continue
            if in_rev and is_blue(el, a.color):
                n_excerpt += 1
                if ms_text is not None and "[[CHECK:" not in t:
                    pieces = [norm(x) for x in re.split(r"\s*…\s*", t) if len(norm(x)) > 25]
                    missing = [x for x in pieces if x not in ms_text]
                    if missing:
                        bad_excerpt.append((sid, missing[0][:110]))
            elif not in_rev:
                body_before = True
                check_refs(sid, t, "response")
        if labels and not body_before:
            warns.append("%s: revision excerpt without any response text before it" % sid)
        nums = [x[0] for x in labels]
        if len(labels) == 1 and nums[0] is not None:
            notes.append("%s: single excerpt labelled 'Revision %s' — house style is 'Revision:'" % (sid, nums[0]))
        if len(labels) > 1:
            if any(n is None for n in nums):
                errors.append("%s: several excerpts but some are unnumbered ('Revision:')" % sid)
            else:
                seq = [int(n) for n in nums]
                if seq != list(range(1, len(seq) + 1)):
                    errors.append("%s: revision numbering %s is not 1..%d" % (sid, seq, len(seq)))
    for sid, c in ids.items():
        if c > 1:
            errors.append("slot id %s occurs %d times (duplicate comment number)" % (sid, c))
    for i in res["issues"]:
        if i not in " ".join(errors):
            errors.append(i)

    # ------------------------------------------------------------- report
    print("Letter: %s" % a.letter)
    print("Slots: %d · empty: %d · revision excerpts: %d · [[CHECK]] markers: %d"
          % (len(res["slots"]), len(empty), n_excerpt, n_check))
    if empty:
        warns.insert(0, "empty response slots: " + ", ".join(empty))
    if bad_excerpt:
        errors.append("%d revision excerpt(s) not found verbatim in the current manuscript "
                      "(letter quotes outdated or edited text):" % len(bad_excerpt))
        for sid, txt in bad_excerpt:
            errors.append("    %s: \"%s…\"" % (sid, txt))
    for e in errors:
        print("ERROR:", e)
    for w in warns:
        print("WARNING:", w)
    for n in notes:
        print("NOTE:", n)
    if not errors and not warns:
        print("All checks passed.")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
