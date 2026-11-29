#!/usr/bin/env python3
"""List the response slots of a scaffold letter, with the comment each one answers.

Usage:
    python read_scaffold.py scaffold.docx -o slots.json

Writes slots.json and slots.md (digest to read while mapping revisions).
"""
import argparse
import json
import os
import sys

import docx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import scaffold_parse as sp  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("scaffold")
    ap.add_argument("-o", "--out", default="slots.json")
    a = ap.parse_args()
    res = sp.parse(docx.Document(a.scaffold))
    slots = [{"id": s["id"], "comment": s["comment"], "filled": s["filled"]} for s in res["slots"]]
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump({"source": os.path.abspath(a.scaffold), "slots": slots, "issues": res["issues"]},
                  f, ensure_ascii=False, indent=1)
    md = os.path.splitext(a.out)[0] + ".md"
    with open(md, "w", encoding="utf-8") as f:
        f.write("# Slots in %s\n\n" % os.path.basename(a.scaffold))
        for s in slots:
            f.write("## %s%s\n%s\n\n" % (s["id"], "  (ALREADY FILLED)" if s["filled"] else "", s["comment"]))
    by = {}
    for s in slots:
        key = s["id"].split("C")[0] if s["id"].startswith("R") else s["id"][:2]
        by[key] = by.get(key, 0) + 1
    print("Slots:", len(slots), "·", ", ".join("%s=%d" % kv for kv in by.items()))
    print("Already filled:", sum(s["filled"] for s in slots))
    for i in res["issues"]:
        print("ISSUE:", i)
    print("Wrote", a.out, "and", md)


if __name__ == "__main__":
    main()
