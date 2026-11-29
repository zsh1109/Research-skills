#!/usr/bin/env python3
"""Extract revision-marked text from a LaTeX manuscript.

Usage:
    python extract_revisions_tex.py main.tex -o revisions.json [--aux main.aux]
           [--macros textcolor:blue,hl,DIFadd,rev] [--scheme auto|ieee|decimal]

Produces the same revisions.json / revisions.md as extract_revisions.py, with
"format": "tex". Paragraph text is converted to plain text; citations and
cross-references are resolved through the .aux file when given (compile the
paper once first), otherwise left as [key] / ?? and flagged.

Recognised marks (auto-detected, most frequent wins unless --macros given):
  \\textcolor{<c>}{..}  {\\color{<c>} ..}  \\hl{..}  \\DIFadd{..}  \\added{..}
  \\replaced{new}{old}  and one-argument user macros such as \\rev{..}, \\blue{..},
  \\revise{..}, \\new{..} — plus any \\newcommand{\\x}[1]{...\\textcolor{..}{#1}...}.
"""
import argparse
import collections
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from letterfmt import roman  # noqa: E402
from extract_revisions import write_digest  # noqa: E402

COMMON_ONE_ARG = ["rev", "revise", "revised", "revision", "blue", "red", "new", "modify", "modified",
                  "change", "changed", "add", "added", "R", "hl", "DIFadd", "added", "rc", "re"]


# ======================================================================= input
def read_tex(path, seen=None):
    seen = seen or set()
    path = path if path.endswith(".tex") or os.path.exists(path) else path + ".tex"
    if path in seen or not os.path.exists(path):
        return ""
    seen.add(path)
    with open(path, encoding="utf-8", errors="replace") as f:
        s = f.read()
    s = strip_comments(s)
    base = os.path.dirname(path)

    def inc(m):
        return read_tex(os.path.join(base, m.group(2)), seen)
    return re.sub(r"\\(input|include)\{([^}]+)\}", inc, s)


def strip_comments(s):
    return re.sub(r"(?<!\\)%.*", "", s)


def read_aux(path):
    cites, labels = {}, {}
    if not path or not os.path.exists(path):
        return cites, labels
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = re.match(r"\\bibcite\{([^}]+)\}\{(?:\{)?([^}]+)", line)
            if m:
                cites[m.group(1)] = m.group(2)
            m = re.match(r"\\newlabel\{([^}]+)\}\{\{([^}]*)\}", line)
            if m:
                labels[m.group(1)] = m.group(2)
    return cites, labels


# ================================================================== brace utils
def match_brace(s, i):
    """s[i] == '{' -> index of matching '}'."""
    depth = 0
    j = i
    while j < len(s):
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return j
        j += 1
    return len(s) - 1


def arg_after(s, i):
    """Skip spaces/optional [..] after position i; return (content, end_index) of next {...}."""
    j = i
    while j < len(s) and s[j] in " \t\n":
        j += 1
    while j < len(s) and s[j] == "[":
        j = s.find("]", j) + 1
        while j < len(s) and s[j] in " \t\n":
            j += 1
    if j < len(s) and s[j] == "{":
        e = match_brace(s, j)
        return s[j + 1:e], e + 1
    return None, i


# ==================================================================== marks
def find_user_macros(src):
    out = []
    for m in re.finditer(r"\\(?:re)?newcommand\*?\{?\\(\w+)\}?\s*\[1\]\s*\{", src):
        body, _ = arg_after(src, m.end() - 1)
        if body and ("#1" in body) and re.search(r"\\(textcolor|color|hl|DIFadd|uline|underline|colorbox)", body):
            out.append(m.group(1))
    return out


def candidates(src):
    cnt = collections.Counter()
    for m in re.finditer(r"\\textcolor\{([^}]+)\}\{", src):
        cnt["textcolor:" + m.group(1)] += 1
    for m in re.finditer(r"\\color\{([^}]+)\}", src):
        if m.group(1) not in ("black",):
            cnt["color:" + m.group(1)] += 1
    for name in set(COMMON_ONE_ARG + find_user_macros(src) + ["replaced"]):
        n = len(re.findall(r"\\%s\s*\{" % re.escape(name), src))
        if n:
            cnt[name] += n
    return cnt


class Spans:
    """Locate marked spans in a string for a set of mark specs."""
    def __init__(self, specs):
        self.specs = specs

    def find(self, s):
        spans = []
        for spec in self.specs:
            if spec.startswith("textcolor:"):
                col = spec.split(":", 1)[1]
                for m in re.finditer(r"\\textcolor\{%s\}\{" % re.escape(col), s):
                    e = match_brace(s, m.end() - 1)
                    spans.append((m.start(), e + 1, m.end(), e))
            elif spec.startswith("color:"):
                col = spec.split(":", 1)[1]
                for m in re.finditer(r"\\color\{%s\}" % re.escape(col), s):
                    # extent: to end of enclosing group, or to \color{black}, or end of string
                    depth, j, end = 0, m.end(), len(s)
                    while j < len(s):
                        if s[j] == "\\":
                            if s.startswith("\\color{black}", j):
                                end = j
                                break
                            j += 2
                            continue
                        if s[j] == "{":
                            depth += 1
                        elif s[j] == "}":
                            if depth == 0:
                                end = j
                                break
                            depth -= 1
                        j += 1
                    spans.append((m.start(), end, m.end(), end))
            else:
                for m in re.finditer(r"\\%s\s*\{" % re.escape(spec), s):
                    e = match_brace(s, m.end() - 1)
                    spans.append((m.start(), e + 1, m.end(), e))
                    if spec == "replaced":  # \replaced{new}{old}: drop old
                        old, oe = arg_after(s, e + 1)
                        if old is not None:
                            spans[-1] = (m.start(), oe, m.end(), e)
        spans.sort()
        out, last = [], -1
        for sp in spans:      # drop nested spans
            if sp[0] >= last:
                out.append(sp)
                last = sp[1]
        return out


# ================================================================ to plain text
class Plain:
    def __init__(self, cites, labels):
        self.cites, self.labels = cites, labels
        self.unresolved = set()

    def __call__(self, s):
        s = re.sub(r"\\DIFdel\{", r"\\DIFDELX{", s)
        s = self._drop_cmd(s, "DIFDELX")
        s = self._drop_cmd(s, "deleted")
        s = re.sub(r"\\label\{[^}]*\}", "", s)

        def cite(m):
            keys = [k.strip() for k in m.group(2).split(",")]
            nums = []
            for k in keys:
                if k in self.cites:
                    nums.append(self.cites[k])
                else:
                    nums.append(k)
                    self.unresolved.add(k)
            return ", ".join("[%s]" % n for n in nums)
        s = re.sub(r"\\(cite[tp]?|citep\*|citet\*|parencite|autocite)\s*(?:\[[^\]]*\])?\{([^}]+)\}",
                   lambda m: cite(m), s)

        def ref(m):
            k = m.group(2)
            v = self.labels.get(k)
            if v is None:
                self.unresolved.add(k)
                v = "??"
            return "(%s)" % v if m.group(1) == "eqref" else v
        s = re.sub(r"\\(ref|eqref|autoref|cref|Cref)\{([^}]+)\}", ref, s)
        s = re.sub(r"\\(textbf|textit|emph|textrm|textsf|texttt|textsc|underline|uline|mbox|url|text)\s*\{", r"{", s)
        s = s.replace("~", " ").replace("\\\\", " ").replace("``", "“").replace("''", "”")
        s = s.replace("---", "—").replace("--", "–").replace("\\ldots", "…").replace("\\dots", "…")
        for a, b in (("\\%", "%"), ("\\&", "&"), ("\\_", "_"), ("\\#", "#"), ("\\$", "$")):
            s = s.replace(a, b)
        s = re.sub(r"\\(textcolor|colorbox)\{[^}]*\}", "", s)
        s = re.sub(r"\\color\{[^}]*\}", "", s)
        # keep math as-is; strip remaining text-mode commands outside math
        parts = re.split(r"(\$\$.*?\$\$|\$.*?\$|\\\[.*?\\\]|\\\(.*?\\\))", s, flags=re.S)
        for i in range(0, len(parts), 2):
            p = parts[i]
            p = re.sub(r"\\[a-zA-Z]+\*?\s*(\[[^\]]*\])?", "", p)
            p = p.replace("{", "").replace("}", "")
            parts[i] = p
        return re.sub(r"\s+", " ", "".join(parts)).strip()

    @staticmethod
    def _drop_cmd(s, name):
        while True:
            m = re.search(r"\\%s\s*\{" % name, s)
            if not m:
                return s
            e = match_brace(s, m.end() - 1)
            s = s[:m.start()] + s[e + 1:]


# ===================================================================== analyse
SEC_RE = re.compile(r"\\(section|subsection|subsubsection|paragraph)(\*?)\s*(?:\[[^\]]*\])?\s*\{")
ENV_RE = re.compile(r"\\begin\{(figure\*?|table\*?|abstract|IEEEkeywords|keyword|keywords)\}")


def analyse(path, aux=None, macros=None, scheme="auto"):
    src = read_tex(path)
    if aux is None:
        guess = os.path.splitext(path)[0] + ".aux"
        aux = guess if os.path.exists(guess) else None
    cites, labels = read_aux(aux)
    plain = Plain(cites, labels)
    m = re.search(r"\\documentclass(?:\[[^\]]*\])?\{([^}]+)\}", src)
    cls = m.group(1) if m else ""
    if scheme == "auto":
        scheme = "ieee" if "IEEEtran" in cls else "decimal"
    b0 = src.find("\\begin{document}")
    b1 = src.find("\\end{document}")
    body = src[b0 + len("\\begin{document}"): b1 if b1 > 0 else len(src)]

    cand = candidates(body)
    if macros:
        specs = [x.strip() for x in macros.split(",") if x.strip()]
    else:
        if not cand:
            raise SystemExit("No revision macros found; pass --macros")
        top = cand.most_common(1)[0][0]
        specs = [top]
        # \color{blue} and \textcolor{blue} usually go together
        col = top.split(":", 1)[1] if ":" in top else None
        if col:
            for k in cand:
                if k.endswith(":" + col) and k not in specs:
                    specs.append(k)
    spanner = Spans(specs)

    # --------------------------------------------- walk: split into units
    counters = [0, 0, 0, 0]
    appendix = False
    section, heading = "Front matter", ""
    sections, captions, units = [], [], []
    tab_n = fig_n = 0
    pos = 0
    events = []
    for mm in SEC_RE.finditer(body):
        events.append(("sec", mm.start(), mm))
    for mm in ENV_RE.finditer(body):
        events.append(("env", mm.start(), mm))
    for mm in re.finditer(r"\\appendix\b", body):
        events.append(("app", mm.start(), mm))
    events.sort(key=lambda x: x[1])

    def flush_text(chunk, sec, head):
        for para in re.split(r"\n\s*\n", chunk):
            if para.strip():
                units.append({"kind": "para", "raw": para, "section": sec, "heading": head})

    for kind, start, mm in events:
        if start < pos:
            continue
        flush_text(body[pos:start], section, heading)
        if kind == "app":
            appendix = True
            counters = [0, 0, 0, 0]
            pos = mm.end()
            continue
        if kind == "sec":
            title, end = arg_after(body, mm.end() - 1)
            level = ["section", "subsection", "subsubsection", "paragraph"].index(mm.group(1))
            star = mm.group(2) == "*"
            ttl = plain(title or "")
            if star or level == 3:
                section = ttl
            else:
                counters[level] += 1
                for d in range(level + 1, 4):
                    counters[d] = 0
                if scheme == "ieee":
                    parts = [(chr(64 + counters[0]) if appendix else roman(counters[0]))]
                    if level >= 1:
                        parts.append(chr(64 + counters[1]))
                    if level >= 2:
                        parts.append(str(counters[2]))
                    lab = ".".join(parts)
                else:
                    first = chr(64 + counters[0]) if appendix else str(counters[0])
                    lab = ".".join([first] + [str(c) for c in counters[1:level + 1]])
                section = ("Appendix " + lab) if appendix and level == 0 else "Section " + lab
            heading = ttl
            sections.append({"label": section, "title": ttl, "idx": len(units)})
            pos = end
            continue
        env = mm.group(1)
        endtag = "\\end{%s}" % env
        e = body.find(endtag, mm.end())
        e = len(body) if e < 0 else e
        content = body[mm.end():e]
        pos = e + len(endtag)
        if env.startswith("abstract") or "keyword" in env.lower():
            sec = "Abstract" if env == "abstract" else ("Index Terms" if env == "IEEEkeywords" else "Keywords")
            flush_text(content, sec, sec)
            continue
        cap, _ = arg_after(content, content.find("\\caption") + len("\\caption")) if "\\caption" in content else (None, 0)
        lab_m = re.search(r"\\label\{([^}]+)\}", content)
        if env.startswith("table"):
            tab_n += 1
            num = labels.get(lab_m.group(1)) if lab_m and lab_m.group(1) in labels else (roman(tab_n) if scheme == "ieee" else str(tab_n))
            label = "Table %s" % num
        else:
            fig_n += 1
            num = labels.get(lab_m.group(1)) if lab_m and lab_m.group(1) in labels else str(fig_n)
            label = "Fig. %s" % num
        captions.append({"label": label, "text": plain(cap or ""), "idx": len(units), "section": section})
        units.append({"kind": "table" if env.startswith("table") else "figure", "raw": content,
                      "caption": cap or "", "label": label, "section": section, "heading": heading})
    flush_text(body[pos:], section, heading)

    # --------------------------------------------- marked units -> blocks
    blocks = []
    for i, u in enumerate(units):
        raw = u["raw"]
        spans = spanner.find(raw)
        if not spans:
            continue
        pieces, last_end = [], None
        for (s0, s1, c0, c1) in spans:
            txt = plain(raw[c0:c1])
            if not txt:
                continue
            if last_end is not None and plain(raw[last_end:s0]).strip():
                pieces.append(" … ")
            pieces.append(txt)
            last_end = s1
        marked = re.sub(r"\s+", " ", " ".join(pieces).replace("  … ", " … ")).strip()
        unmarked_view = raw
        for (s0, s1, c0, c1) in reversed(spans):
            unmarked_view = unmarked_view[:s0] + raw[c0:c1] + unmarked_view[s1:]
        full = plain(unmarked_view) if u["kind"] == "para" else plain(u.get("caption", ""))
        ratio = min(1.0, len(marked) / max(1, len(full)))
        blocks.append({"idx": i, "kind": u["kind"], "section": u["section"], "heading": u["heading"],
                       "label": u.get("label"), "marked_ratio": round(ratio, 3), "marked_text": marked,
                       "text": full})
    for k, b in enumerate(blocks, 1):
        b["id"] = "B%03d" % k
    res = {"source": os.path.abspath(path), "format": "tex", "class": cls,
           "mark": {"kind": "macros", "value": ",".join(specs)},
           "mark_stats": [{"kind": "macro", "value": k, "chars": n} for k, n in cand.most_common(8)],
           "total_chars": len(body), "scheme": scheme, "aux": aux,
           "sections": sections, "captions": captions,
           "blocks": [{k: b[k] for k in ("id", "idx", "kind", "section", "heading", "label",
                                         "marked_ratio", "marked_text", "text")} for b in blocks],
           "unresolved_refs": sorted(plain.unresolved)}
    return res


def plain_fulltext(path):
    src = read_tex(path)
    aux = os.path.splitext(path)[0] + ".aux"
    cites, labels = read_aux(aux if os.path.exists(aux) else None)
    p = Plain(cites, labels)
    b0 = src.find("\\begin{document}")
    body = src[b0 + 16:] if b0 >= 0 else src
    # unwrap marks of every kind so excerpts match
    for name in set(COMMON_ONE_ARG + find_user_macros(src)):
        body = re.sub(r"\\%s\s*\{" % re.escape(name), "{", body)
    body = re.sub(r"\\textcolor\{[^}]*\}\{", "{", body)
    return " ".join(p(x) for x in re.split(r"\n\s*\n", body))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("tex")
    ap.add_argument("-o", "--out", default="revisions.json")
    ap.add_argument("--aux")
    ap.add_argument("--macros")
    ap.add_argument("--scheme", default="auto", choices=["auto", "ieee", "decimal"])
    a = ap.parse_args()
    res = analyse(a.tex, a.aux, a.macros, a.scheme)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    write_digest(res, os.path.splitext(a.out)[0] + ".md")
    print("Class: %s · scheme: %s · marks: %s" % (res["class"], res["scheme"], res["mark"]["value"]))
    print("Candidates:", ", ".join("%s=%d" % (s["value"], s["chars"]) for s in res["mark_stats"]))
    print("Sections: %d · captions: %d · revision blocks: %d" % (len(res["sections"]), len(res["captions"]), len(res["blocks"])))
    if res["unresolved_refs"]:
        print("WARNING: %d citation/reference keys unresolved (%s) — pass --aux after compiling"
              % (len(res["unresolved_refs"]), ", ".join(res["unresolved_refs"][:8])))
    print("Wrote", a.out)


if __name__ == "__main__":
    main()
