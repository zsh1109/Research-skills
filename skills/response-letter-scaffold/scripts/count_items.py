#!/usr/bin/env python3
"""Independent, heuristic count of numbered comments per editor/reviewer section
in a raw decision letter. Use it as a cross-check against your parsed JSON
(put the agreed numbers in "expected_counts").

Usage:
    python count_items.py decision_letter.txt|.md|.docx

It recognises the common section headers of IEEE/IET (ScholarOne), Elsevier
(Editorial Manager) and similar systems, e.g. "Reviewer: 1", "Reviewer #2",
"Referee 3", "Associate Editor", "Editor-in-Chief", and numbered items such as
"1.", "1)", "(1)", "Comment 1:", "Q1:", "R1.2". It is deliberately simple —
when it disagrees with your parse, read the source again and decide; do not
blindly trust either side.
"""
import re
import sys

SECTION = re.compile(
    r"^\s*(?:\*\*)?(?:"
    r"(?P<rev>(?:Reviewer|Referee)\s*[:#]?\s*(?P<num>\d+)\b)"
    r"|(?P<ed>(?:Associate\s+Editor|Editor[- ]in[- ]Chief|Handling\s+Editor|Guest\s+Editor|Subject\s+Editor|"
    r"Area\s+Editor|Editor)\b(?:[’']s)?(?:\s*(?:Comments?|Decision|Remarks)\b[^:\n]{0,30}:?|\s*:))"
    r")\s*(?:\*\*)?\s*(?(rev)[:.\-]?)\s*(?:Comments?\s+to\s+(?:the\s+)?Authors?:?)?\s*$",
    re.I,
)
ITEM = re.compile(
    r"^\s*(?:[-*•]\s*)?(?:"
    r"\(?\d{1,2}[.)](?!\d)"              # 1.  1)  (1)
    r"|\d{1,2}\s*[-–:]\s"                # 1 - text   1: text
    r"|(?:Comment|Point|Issue|Question|Q|C|R\d*[.-]?)\s*#?\s*\d{1,2}\b"  # Comment 1, Q1, R1.2
    r")",
    re.I,
)
BULLET = re.compile(r"^\s*[-*•–]\s+\S")


def read(path):
    if path.lower().endswith(".docx"):
        import docx
        return "\n".join(p.text for p in docx.Document(path).paragraphs)
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def main():
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(1)
    text = re.sub(r"<[^>]+>", "", read(sys.argv[1]))  # strip ScholarOne HTML tags
    sections, cur = [], None
    ed_count = 0
    for line in text.splitlines():
        m = SECTION.match(line)
        if m:
            if m.group("rev"):
                cur = {"key": "R%s" % m.group("num"), "items": 0, "bullets": 0, "header": line.strip()}
            else:
                ed_count += 1
                cur = {"key": "E%d" % ed_count, "items": 0, "bullets": 0, "header": line.strip()}
            sections.append(cur)
            continue
        if cur is None:
            continue
        if ITEM.match(line):
            cur["items"] += 1
        elif BULLET.match(line):
            cur["bullets"] += 1
    if not sections:
        print("No editor/reviewer section headers recognised — count manually.")
        return
    merged = {}
    for s in sections:  # a reviewer may appear twice (e.g. header repeated); add up
        m = merged.setdefault(s["key"], {"items": 0, "bullets": 0, "headers": []})
        m["items"] += s["items"]
        m["bullets"] += s["bullets"]
        m["headers"].append(s["header"])
    print("Heuristic counts (numbered items / bullet items):")
    for k, v in merged.items():
        print("  %-4s %3d numbered  %3d bullets   <- %s" % (k, v["items"], v["bullets"], " | ".join(v["headers"])))
    print("Note: sub-items such as (a)/(b) or 1.1 inside a comment, and numbered lists quoted from the "
          "manuscript, inflate these numbers. Reconcile with the source before setting expected_counts.")


if __name__ == "__main__":
    main()
