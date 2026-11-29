#!/usr/bin/env python3
"""Build the response-letter scaffold (.docx) from a structured comments JSON.

Usage:
    python build_scaffold.py comments.json -o Response_to_Reviewers.docx
           [--template ../assets/template.docx] [--placeholder ""] [--force]

The JSON schema is documented in SKILL.md (and examples/comments.example.json).
The scaffold contains every comment verbatim plus an EMPTY slot after each
"Responses to Comment#n:" / "Response to Editor's comments:" heading — no
response text, no revision excerpts. Those are filled by response-letter-fill.
"""
import argparse
import json
import os
import re
import sys

import docx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import letterfmt as lf  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEMPLATE = os.path.join(HERE, "..", "assets", "template.docx")


def as_paras(x):
    """Accept a string or list of strings; return a list of non-empty paragraphs."""
    if x is None:
        return []
    if isinstance(x, str):
        x = re.split(r"\n\s*\n", x)
    return [p.strip("\n") for p in x if p and p.strip()]


def validate(data):
    errors, warnings = [], []
    if not data.get("manuscript_number"):
        errors.append("manuscript_number is missing")
    if not data.get("paper_title"):
        errors.append("paper_title is missing")
    expected = data.get("expected_counts", {}) or {}

    for k, ed in enumerate(data.get("editors", []) or [], 1):
        n = len(ed.get("comments", []) or [])
        key = "E%d" % k
        if key in expected and expected[key] != n:
            errors.append("%s: source has %s numbered comments but JSON has %d" % (key, expected[key], n))

    seen = set()
    for r in data.get("reviewers", []) or []:
        num = r.get("number")
        if num in seen:
            errors.append("reviewer number %s appears twice" % num)
        seen.add(num)
        comments = r.get("comments", []) or []
        key = "R%s" % num
        if key in expected and expected[key] != len(comments):
            errors.append("%s: source has %s numbered comments but JSON has %d — a comment was dropped "
                          "or merged/split. Re-check the parsing." % (key, expected[key], len(comments)))
        if not comments and not as_paras(r.get("leading")):
            errors.append("%s has neither leading text nor comments" % key)
        # source numbering continuity inside each group
        last_group, last = object(), None
        for c in comments:
            if not as_paras(c.get("text")):
                errors.append("%s: a comment has empty text" % key)
            g = c.get("group")
            lab = str(c.get("source_label", "")).strip()
            m = re.fullmatch(r"\(?(\d+)[.)]?", lab)
            if g != last_group:
                last_group, last = g, None
            if m:
                v = int(m.group(1))
                if last is not None and v != last + 1:
                    warnings.append("%s: source numbering jumps from %d to %d (group %r) — check nothing "
                                    "was skipped" % (key, last, v, g))
                last = v
    return errors, warnings


def build(data, template, placeholder=""):
    doc = docx.Document(template)
    body = doc.element.body
    sect = body.find(lf.W + "sectPr")
    h2 = lf.heading2_style_id(doc)

    def add(p):
        if sect is not None:
            sect.addprevious(p)
        else:
            body.append(p)

    def slot():
        add(lf.p_response_body(placeholder))

    summary = []
    label = data.get("manuscript_number_label") or "Manuscript Number"
    add(lf.p_label_value(label, data["manuscript_number"]))
    add(lf.p_label_value("Paper Title", data["paper_title"]))
    add(lf.p_bold(data.get("title_line") or "Response to the editor and reviewers", outline=False))

    # ---------------------------------------------------------------- editors
    editors = [e for e in (data.get("editors") or []) if as_paras(e.get("leading")) or e.get("comments")]
    for k, ed in enumerate(editors, 1):
        name = (ed.get("name") or "Editor").strip()
        poss = name + ("’" if name.endswith("s") else "’s")
        add(lf.p_separator())
        add(lf.p_bold("%s Comments:" % poss))
        for para in as_paras(ed.get("leading")):
            add(lf.p_comment_text(para, first_line=284))
        comments = ed.get("comments") or []
        if comments:
            if as_paras(ed.get("leading")):
                add(lf.p_heading2("Response to %s comments:" % poss, h2))
                slot()
            group = None
            for n, c in enumerate(comments, 1):
                if c.get("group") and c.get("group") != group:
                    group = c["group"]
                    add(lf.p_group_title(group))
                add(lf.p_heading2("Comment#%d:" % n, h2))
                for para in as_paras(c.get("text")):
                    add(lf.p_comment_text(para))
                add(lf.p_responses_head(n))
                slot()
        else:
            add(lf.p_heading2("Response to %s comments:" % poss, h2))
            slot()
        summary.append("E%d (%s): %d numbered comment(s)" % (k, name, len(comments)))

    # -------------------------------------------------------------- reviewers
    reviewers = data.get("reviewers") or []
    if reviewers:
        add(lf.p_separator())
        add(lf.p_bold("Reviewers’ Comments:", before=240))
    for idx, r in enumerate(reviewers, 1):
        if idx > 1:
            add(lf.p_separator())
        num = r.get("number", idx)
        add(lf.p_bold("%s. Reviewer # %s:" % (lf.roman(idx), num)))
        leading = as_paras(r.get("leading"))
        comments = list(r.get("comments") or [])
        note = ""
        if not comments and leading:
            # A reviewer who wrote only a paragraph: that paragraph is Comment#1.
            comments = [{"text": leading}]
            leading = []
            note = " (no numbered items in source: whole text used as Comment#1)"
        for para in leading:
            add(lf.p_comment_text(para))
        group = None
        for n, c in enumerate(comments, 1):
            if c.get("group") and c.get("group") != group:
                group = c["group"]
                add(lf.p_group_title(group))
            add(lf.p_heading2("Comment#%d:" % n, h2))
            for para in as_paras(c.get("text")):
                add(lf.p_comment_text(para))
            add(lf.p_responses_head(n))
            slot()
        summary.append("R%s: %d comment(s)%s" % (num, len(comments), note))
    return doc, summary


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("comments_json")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--template", default=DEFAULT_TEMPLATE)
    ap.add_argument("--placeholder", default="", help="text put in each empty response slot (default: empty)")
    ap.add_argument("--force", action="store_true", help="overwrite an existing output file")
    a = ap.parse_args()

    with open(a.comments_json, encoding="utf-8") as f:
        data = json.load(f)
    errors, warnings = validate(data)
    for w in warnings:
        print("WARNING:", w)
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(2)
    if os.path.exists(a.out) and not a.force:
        print("ERROR: %s already exists (use --force to overwrite)" % a.out)
        sys.exit(3)
    doc, summary = build(data, a.template, a.placeholder)
    doc.save(a.out)
    print("Saved", a.out)
    for s in summary:
        print("  ", s)


if __name__ == "__main__":
    main()
