#!/usr/bin/env python3
"""Read-only wording and consistency screen for a manuscript (.docx, .tex, .md, .txt).

Lists candidates for a human to judge. It never edits the file and never uses the network.
Python 3.9+, standard library only.
"""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET
from zipfile import BadZipFile, ZipFile

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
MATH = "\ufffc"

# Wording the author has marked as unusual, colloquial or AI-like.
WATCH = [
    r"delve[sd]? into", r"seamless(?:ly)?", r"pivotal", r"notably", r"it is worth noting that",
    r"it should be noted that", r"in this regard", r"along this line", r"(?<!zero )elsewhere", r"in turn",
    r"more recently", r"natural choice", r"freshness", r"discriminatory", r"privileges?", r"assets?",
    r"operationally vital", r"pioneer(?:s|ing)?", r"grapples? with", r"pitfalls?", r"runs? over",
    r"independent draws", r"paradigm", r"underscor(?:e|es|ing)", r"showcas(?:e|es|ing)", r"plethora",
    r"myriad", r"holistic(?:ally)?", r"paramount", r"leverag(?:e|es|ing)", r"intricate",
]
UNITS = r"ms|s|min|h|V|kV|A|kA|kW|MW|GW|kWh|MWh|GWh|kVA|MVA|kvar|Mvar|Hz|kHz|MHz|km|GB|MB"
BRITISH = re.compile(r"\b(\w+(?:is(?:e|es|ed|ing|ation|ations))|\w*(?:modell|labell|travell|cancell)(?:ing|ed)|"
                     r"behaviours?|neighbour\w*|colour\w*|favour\w*|centres?|analys(?:e|es|ed|ing))\b", re.I)
AMERICAN = re.compile(r"\b(\w+(?:iz(?:e|es|ed|ing|ation|ations))|\w*(?:model|label|travel|cancel)(?:ing|ed)|"
                      r"behaviors?|neighbor\w*|colors?|favor\w*|centers?|analyz(?:e|es|ed|ing))\b", re.I)
# -ise words that are spelled the same way in American English.
SAME = set("""exercise exercised precise otherwise likewise rise rises raise raised raises raising arise arises arising
noise promise promised comprise comprises comprised comprising advise advised revise revised revises revising revision
supervise supervised supervising compromise compromised compromises premise premises enterprise enterprises wise
concise expertise devise devised devises surprise surprising surprised disguise franchise improvise televise
pairwise stepwise elementwise piecewise componentwise clockwise demise excise paradise praise size sizes sized sizing
resize resized prize seize seized advertise advertising rising""".split())


def docx_paragraphs(path):
    with ZipFile(path) as archive:
        item = archive.getinfo("word/document.xml")
        if item.file_size > 64 * 1024 * 1024:
            raise ValueError("Oversize document.xml")
        data = archive.read(item)
    if b"<!DOCTYPE" in data.upper().replace(b"\x00", b""):
        raise ValueError("Unexpected DTD in document.xml")
    out = []

    def collect(node, buf):
        for child in node:
            if child.tag in (W + "del", W + "moveFrom", W + "p"):
                continue
            if child.tag == M + "oMath":
                buf.append(MATH)
            elif child.tag == W + "t":
                buf.append(child.text or "")
            elif child.tag in (W + "tab", W + "br"):
                buf.append(" ")
            else:
                collect(child, buf)

    for para in ET.fromstring(data).iter(W + "p"):
        buf = []
        collect(para, buf)
        out.append("".join(buf))
    return out


def tex_paragraphs(text):
    body = re.search(r"\\begin\{document\}(.*?)(?:\\begin\{thebibliography\}|\\bibliography\{|\\end\{document\})", text, re.S)
    text = body[1] if body else text
    text = re.sub(r"(?<!\\)%.*", "", text)
    text = re.sub(r"\\begin\{(equation|align|gather|multline|tabular|algorithmic)\*?\}.*?\\end\{\1\*?\}", f" {MATH} ", text, flags=re.S)
    text = re.sub(r"(?<!\\)\$[^$]*\$|\\\(.*?\\\)", MATH, text, flags=re.S)
    text = re.sub(r"~?\\(?:cite\w*)(?:\[[^\]]*\])*\{[^}]*\}", " [0]", text)
    text = re.sub(r"\\(?:label|ref|eqref|includegraphics|vspace|hspace)\*?(?:\[[^\]]*\])?\{[^}]*\}", " ", text)
    text = re.sub(r"\\[a-zA-Z]+\*?(?:\[[^\]]*\])?", " ", text).replace("{", "").replace("}", "").replace("~", " ")
    return re.split(r"\n\s*\n", text)


def load(path):
    if path.suffix.lower() == ".docx":
        paras = docx_paragraphs(path)
    else:
        text = path.read_text(encoding="utf-8-sig", errors="replace")
        paras = tex_paragraphs(text) if path.suffix.lower() == ".tex" else re.split(r"\n\s*\n", text)
    kept = []
    for number, para in enumerate(paras, 1):
        line = re.sub(r"\s+", " ", para).strip()
        if re.fullmatch(r"(?:[IVX\d]+\.?\s*)?references", line, re.I):
            break
        if line:
            kept.append((number, line))
    return kept


def excerpt(text, start, end, pad=45):
    left, right = max(0, start - pad), min(len(text), end + pad)
    return ("…" if left else "") + text[left:right] + ("…" if right < len(text) else "")


def sentences(text):
    guarded = re.sub(r"\b(Fig|Figs|Eq|Eqs|Ref|Refs|Sec|al|vs|etc|no|vol|cf|approx|i\.e|e\.g)\.", lambda m: m[0][:-1] + "\u0001", text)
    return [s.replace("\u0001", ".").strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z\[(\ufffc])", guarded) if s.strip()]


def is_prose(text):
    return len(re.findall(r"[A-Za-z]{2,}", text)) >= 12


def initials_match(phrase, abbr):
    """Return the shortest trailing part of phrase whose initials can spell abbr, or None."""
    letters = [c.lower() for c in abbr if c.isalpha()]
    if letters and abbr[-1] == "s" and abbr[:-1].isupper():
        letters.pop()
    words = re.findall(r"[A-Za-z]+", phrase)
    for size in range(max(2, len(letters) - 2), min(len(words), len(letters) + 4) + 1):
        tail = words[-size:]
        chars = [w[0].lower() for w in tail]
        if chars[0] != letters[0]:
            continue
        pos = 0
        for word in tail:
            if pos < len(letters) and word[0].lower() == letters[pos]:
                pos += 1
        if pos >= max(2, len(letters) - 1):
            return " ".join(tail)
    return None


def check(paras):
    prose = [(n, t) for n, t in paras if is_prose(t)]
    found = defaultdict(list)

    def add(kind, number, text):
        found[kind].append({"paragraph": number, "text": text})

    watch = re.compile(r"\b(?:" + "|".join(WATCH) + r")\b", re.I)
    for number, text in prose:
        for m in re.finditer(r"\bhow\b", text, re.I):
            add("how_clause", number, excerpt(text, *m.span()))
        for m in watch.finditer(text):
            add("wording_to_check", number, excerpt(text, *m.span()))
        for m in re.finditer(rf"(?<![\w.])\d+(?:\.\d+)?(?:{UNITS})\b", text):
            if not re.fullmatch(r"(?:1[89]|20)\d0s", m[0]):
                add("no_space_before_unit", number, excerpt(text, *m.span(), pad=25))
        for m in re.finditer(r"\b(?:the|this) (?:table|figure|equation)\b(?! of)", text):
            add("unnumbered_table_or_figure", number, excerpt(text, *m.span()))
        run = []
        for sent in sentences(text) + [""]:
            if re.match(r"We\b", sent):
                run.append(sent)
                continue
            if len(run) >= 2:
                add("consecutive_We_sentences", number, f"{len(run)} in a row: " + run[0][:90])
            run = []
        for sent in sentences(text):
            words = len(re.findall(r"[A-Za-z][\w'’-]*", sent))
            if words > 40:
                add("long_sentence", number, f"{words} words: " + sent[:110] + "…")
    full = "\n".join(t for _, t in paras)

    # Abbreviations. The abstract and the body may each define a term once.
    defs = defaultdict(list)
    for number, text in prose:
        for m in re.finditer(r"((?:[A-Za-z][\w’'–-]*[ ]+){1,8}[A-Za-z][\w’'–-]*)\s*\(([A-Z][A-Za-z&-]*[A-Z][A-Za-z]*s?)\)", text):
            phrase = initials_match(m[1], m[2])
            if phrase:
                where = "abstract" if re.match(r"\s*abstract\b", text, re.I) else "body"
                defs[m[2].rstrip("s") if m[2][:-1].isupper() else m[2]].append((where, number, phrase))
    for abbr, items in sorted(defs.items()):
        body = [i for i in items if i[0] == "body"]
        uses = len(re.findall(rf"\b{re.escape(abbr)}s?\b", full))
        if len(body) > 1:
            add("abbreviation_defined_twice", body[1][1], f"{abbr}: paragraphs {', '.join(str(i[1]) for i in body)}")
        if uses <= len(items) + 1:
            add("abbreviation_rarely_used", items[0][1], f"{abbr}: {uses} occurrence(s) including the definition")
        if body:
            first = body[0][1]
            pattern = re.compile(r"\b" + r"[ -]+".join(map(re.escape, body[0][2].split())) + r"s?\b", re.I)
            later = [n for n, t in prose if n > first and n not in {i[1] for i in body} and pattern.search(re.sub(r"[–-]", " ", t))]
            if later:
                add("full_name_after_definition", later[0], f"{body[0][2]} ({abbr}): paragraphs {', '.join(map(str, later[:12]))}")
            early = [n for n, t in prose if n < first and not re.match(r"\s*(?:abstract|index terms)\b", t, re.I)
                     and re.search(rf"\b{re.escape(abbr)}s?\b", t)]
            if early:
                add("abbreviation_before_definition", early[0], f"{abbr}: defined in paragraph {first}")

    # Consistency across the whole text.
    plain = re.sub(r"[\ufffc\[\]()]", " ", full)
    british = Counter(w.lower() for w in BRITISH.findall(plain) if w.lower() not in SAME)
    american = Counter(w.lower() for w in AMERICAN.findall(plain) if w.lower() not in SAME)
    report = {"spelling": {"british": sum(british.values()), "american": sum(american.values())}}
    if british and american:
        small = british if sum(british.values()) <= sum(american.values()) else american
        report["spelling"]["minority_forms"] = dict(small.most_common(15))
    cites = {"Ref. [n]": r"\bRefs?\. \[\d", "Reference [n]": r"\bReferences? \[\d", "reference [n]": r"\breferences? \[\d",
             "Author et al. [n]": r"et al\.,? \[\d", "[n] as a noun": r"(?:^|(?<!Ref)(?<!Refs)[.;,] |\bin )\[\d+\](?= \w+(?:ed|s)\b)"}
    report["citation_forms"] = {k: c for k, p in cites.items() if (c := len(re.findall(p, full, re.M)))}
    low = full.lower()
    pairs = {}
    for term, count in Counter(re.findall(r"\b[a-z]{3,}-[a-z]{3,}\b", low)).items():
        opened = len(re.findall(r"\b" + term.replace("-", " ") + r"\b", low))
        if opened:
            pairs[term] = {"hyphenated": count, "open": opened}
    report["hyphen_variants"] = dict(sorted(pairs.items(), key=lambda kv: -min(kv[1].values()))[:20])
    report["paragraphs_read"] = len(paras)
    report["findings"] = dict(found)
    return report


LABELS = {
    "how_clause": "含 how 的从句，改成陈述句或名词结构",
    "consecutive_We_sentences": "连续以 We 开头的句子",
    "wording_to_check": "作者标过的生僻或 AI 味用词",
    "long_sentence": "超过 40 词的长句",
    "no_space_before_unit": "数值与单位之间缺空格",
    "unnumbered_table_or_figure": "图表未写编号",
    "abbreviation_defined_twice": "缩写重复定义",
    "abbreviation_before_definition": "缩写先使用后定义",
    "full_name_after_definition": "定义缩写后仍写全称",
    "abbreviation_rarely_used": "缩写很少使用，可以不设",
}


def render(report, limit):
    lines = [f"已读 {report['paragraphs_read']} 段（参考文献之前）。以下为待核对线索，不是错误清单。"]
    s = report["spelling"]
    lines.append(f"\n[拼写] 英式 {s['british']} 处，美式 {s['american']} 处")
    if "minority_forms" in s:
        lines.append("  少数派写法: " + ", ".join(f"{k}×{v}" for k, v in s["minority_forms"].items()))
    if report["citation_forms"]:
        lines.append("[引文写法] " + "，".join(f"{k} {v} 处" for k, v in report["citation_forms"].items()))
    if report["hyphen_variants"]:
        lines.append("[连字符有无并存] " + "；".join(f"{k} {v['hyphenated']}/{v['open']}" for k, v in report["hyphen_variants"].items())
                     + "\n  （有连字符/无连字符。作定语加、作名词不加属正常）")
    for kind, label in LABELS.items():
        items = report["findings"].get(kind, [])
        if items:
            lines.append(f"\n[{label}] {len(items)} 处")
            lines += [f"  段 {i['paragraph']}: {i['text']}" for i in items[:limit]]
            if len(items) > limit:
                lines.append(f"  … 另有 {len(items) - limit} 处，用 --limit 调整")
    return "\n".join(lines).replace(MATH, "⟨math⟩")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("file", type=Path)
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    parser.add_argument("--limit", type=int, default=12, help="items shown per group (default 12)")
    args = parser.parse_args()
    if args.file.suffix.lower() not in (".docx", ".tex", ".md", ".txt"):
        parser.error("Supported types: .docx, .tex, .md, .txt")
    try:
        report = check(load(args.file))
    except (OSError, KeyError, ValueError, BadZipFile, RuntimeError, ET.ParseError) as exc:
        parser.error(str(exc))
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2) if args.json else render(report, args.limit))


if __name__ == "__main__":
    main()
