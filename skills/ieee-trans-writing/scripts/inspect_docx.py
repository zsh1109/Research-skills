#!/usr/bin/env python3
"""Read-only WordprocessingML checks for a locally supplied DOCX. Python 3.9+."""
import argparse
from collections import Counter
import difflib
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
FIELD = re.compile(r'^\s*(REF|PAGEREF|SEQ)\s+(?:"([^"]+)"|([^\s\\]+))', re.I)
ERROR = re.compile(r"Error!\s*(?:Reference source not found|Bookmark not defined)|错误[!！]\s*(?:未找到引用源|未定义书签)", re.I)


def part(archive, name):
    """Read only the two expected XML parts. No extraction to disk."""
    item = archive.getinfo(name)
    if item.file_size > 64 * 1024 * 1024:
        raise ValueError(f"Oversize XML part: {name}")
    data = archive.read(item)
    if b'<!DOCTYPE' in data.upper().replace(b'\x00', b''):
        raise ValueError(f"Unexpected DTD in {name}")
    return ET.fromstring(data)


def field_codes(root):
    stack = []
    for node in root.iter():
        if node.tag == W + "fldSimple":
            yield node.get(W + "instr", "")
        elif node.tag == W + "fldChar":
            state = node.get(W + "fldCharType")
            if state == "begin":
                stack.append([])
            elif state == "end" and stack:
                yield "".join(stack.pop())
        elif node.tag == W + "instrText" and stack:
            stack[-1].append(node.text or "")


def comments_with_context(root, comments):
    anchors, active = {}, set()
    for node in root.iter():
        ident = node.get(W + "id")
        if node.tag == W + "commentRangeStart":
            active.add(ident)
            anchors[ident] = ""
        elif node.tag == W + "commentRangeEnd":
            active.discard(ident)
        elif active and node.tag in (W + "t", M + "t", W + "delText", W + "p"):
            for key in active:
                anchors[key] = (anchors[key] + (" " if node.tag == W + "p" else node.text or ""))[:241]
    for node in comments:
        ident = node.get(W + "id")
        context = anchors.get(ident, "")
        yield {
            "id": ident,
            "author": node.get(W + "author", ""),
            "comment": "\n".join("".join(t.text or "" for t in p.iter(W + "t"))
                                 for p in node.iter(W + "p")),
            "anchor_excerpt": context[:240] + ("…" if len(context) > 240 else ""),
        }


def paragraph_texts(root, rejected=False):
    """Paragraph texts with tracked changes accepted, or rejected when asked."""
    added, removed = (W + "ins", W + "moveTo"), (W + "del", W + "moveFrom")
    skip = added if rejected else removed
    texts, carry = [], ""

    def collect(node, buf):
        for child in node:
            if child.tag in skip or child.tag in (W + "p", W + "pPr", W + "instrText"):
                continue
            if child.tag in (W + "t", W + "delText", M + "t"):
                buf.append(child.text or "")
            elif child.tag in (W + "tab", W + "br"):
                buf.append(" ")
            else:
                collect(child, buf)

    for para in root.iter(W + "p"):
        buf = []
        collect(para, buf)
        carry += "".join(buf)
        mark = para.find(f"{W}pPr/{W}rPr")
        if mark is not None and any(mark.find(tag) is not None for tag in skip):
            continue  # this paragraph mark goes away, so the text joins the next paragraph
        texts.append(re.sub(r"\s+", " ", carry).strip())
        carry = ""
    if carry.strip():
        texts.append(re.sub(r"\s+", " ", carry).strip())
    return [t for t in texts if t]


def compare_with_original(root, original):
    with ZipFile(original) as archive:
        base = part(archive, "word/document.xml")
    before, after = paragraph_texts(base), paragraph_texts(root, rejected=True)
    differences = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, before, after, autojunk=False).get_opcodes():
        if op != "equal":
            differences.append({"original": [t[:200] for t in before[i1:i2]],
                                "new_with_changes_rejected": [t[:200] for t in after[j1:j2]]})
    return {
        "all_text_edits_are_tracked": not differences,
        "original_has_its_own_tracked_changes": any(True for tag in ("ins", "del") for _ in base.iter(W + tag)),
        "untracked_differences": differences[:30],
        "untracked_difference_count": len(differences),
    }


def inspect(path, include_comments=False, original=None):
    with ZipFile(path) as archive:
        root = part(archive, "word/document.xml")
        if root.tag != W + "document":
            raise ValueError("This tool expects a Word Transitional DOCX")
        comments = (list(part(archive, "word/comments.xml").iter(W + "comment"))
                    if "word/comments.xml" in archive.namelist() else [])
    marks = Counter(n.get(W + "name", "") for n in root.iter(W + "bookmarkStart"))
    names = {name.casefold() for name in marks}
    fields, seq, missing = Counter(), Counter(), Counter()
    for code in field_codes(root):
        found = FIELD.match(code)
        if not found:
            continue
        kind = found[1].upper()
        name = found[2] or found[3]
        fields[kind] += 1
        if kind == "SEQ":
            seq[name] += 1
        elif name.casefold() not in names:
            missing[name] += 1
    gaps, field_errors = [], []
    for i, para in enumerate(root.iter(W + "p"), 1):
        # Flatten just enough to see spaces between the end of math and punctuation.
        tokens = []
        def visit(el):
            if el.tag in (W + 'del', W + 'moveFrom', W + 'p'):
                return
            if el.tag == M + 'oMath':
                tokens.append('\ufffc')
            elif el.tag == W + 't':
                tokens.append(el.text or "")
            else:
                for sub in el:
                    visit(sub)
        for child in para:
            visit(child)
        line = "".join(tokens)
        if re.search(r"\ufffc[ \u00a0\u2000-\u200b\u202f]+[.,;:!?，。；：]", line):
            gaps.append(i)
        if ERROR.search(line):
            field_errors.append(i)
    report = {
        "scope": "Stored DOCX body. Paragraph numbers include tables. No layout or field updates.",
        "math_objects": sum(1 for _ in root.iter(M + "oMath")),
        "change_elements": {kind: sum(1 for _ in root.iter(W + kind))
                            for kind in ("ins", "del", "moveFrom", "moveTo")},
        "comment_count": len(comments),
        "bookmark_count": sum(marks.values()),
        "repeated_bookmark_names": sorted(n for n, count in marks.items() if count > 1),
        "field_counts": dict(fields),
        "sequences": dict(seq),
        "missing_body_targets_to_check": dict(missing),
        "field_error_paragraphs": field_errors,
        "possible_math_punctuation_gaps": gaps,
    }
    if original:
        report["original_check"] = compare_with_original(root, original)
    if include_comments:
        report["comments"] = list(comments_with_context(root, comments))
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("docx", type=Path)
    parser.add_argument("--comments", action="store_true", help="Include local comments, authors and anchor excerpts")
    parser.add_argument("--original", type=Path, help="Earlier DOCX without tracked changes. Checks that rejecting all changes restores its text")
    args = parser.parse_args()
    try:
        report = inspect(args.docx, args.comments, args.original)
    except (OSError, KeyError, ValueError, BadZipFile, RuntimeError, ET.ParseError) as exc:
        parser.error(str(exc))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
