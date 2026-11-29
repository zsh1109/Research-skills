#!/usr/bin/env python3
"""Extract the marked (revised) parts of a revised manuscript (.docx).

Usage:
    python extract_revisions.py revised.docx -o revisions.json
           [--mark auto|color:0000FF|highlight:yellow|shading:FFFF00|ins]
           [--scheme auto|ieee|decimal]

Writes
  revisions.json  machine-readable blocks (used by fill_scaffold.py / check_letter.py)
  revisions.md    a compact digest to read when mapping revisions to comments

Each block is one body element (paragraph, table, figure paragraph) that contains
revision-marked text, with the section it sits in computed the way Word displays it
("Section III.B" for IEEE Roman/letter numbering, "Section 3.2" for decimal schemes
such as Elsevier/IET), plus its caption label ("Table II", "Fig. 2") when relevant.

Mark detection (--mark auto) picks the dominant non-black font colour, highlight,
shading or tracked insertions in the document and reports the statistics, so blue
(IEEE habit), red (common for Elsevier/IET) and yellow highlight all work.
"""
import argparse
import collections
import json
import os
import re
import sys

import docx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from letterfmt import W  # noqa: E402

M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
V = "{urn:schemas-microsoft-com:vml}"
O = "{urn:schemas-microsoft-com:office:office}"

SKIP_ANCESTORS = {W + "del", W + "moveFrom"}


# ======================================================================= styles
class Styles:
    def __init__(self, doc):
        self.by_id = {}
        root = doc.styles.element
        for s in root.findall(W + "style"):
            sid = s.get(W + "styleId")
            name_el = s.find(W + "name")
            based = s.find(W + "basedOn")
            ppr = s.find(W + "pPr")
            rpr = s.find(W + "rPr")
            info = {
                "type": s.get(W + "type"),
                "name": (name_el.get(W + "val") if name_el is not None else sid) or "",
                "based": based.get(W + "val") if based is not None else None,
                "outline": None, "numId": None, "ilvl": None,
                "color": None, "highlight": None, "shd": None,
            }
            if ppr is not None:
                ol = ppr.find(W + "outlineLvl")
                if ol is not None:
                    info["outline"] = int(ol.get(W + "val"))
                np_ = ppr.find(W + "numPr")
                if np_ is not None:
                    n = np_.find(W + "numId")
                    lv = np_.find(W + "ilvl")
                    info["numId"] = n.get(W + "val") if n is not None else None
                    info["ilvl"] = int(lv.get(W + "val")) if lv is not None else 0
            if rpr is not None:
                info.update(_rpr_marks(rpr))
            self.by_id[sid] = info
        self.default_para = next((k for k, v in self.by_id.items()
                                  if v["type"] == "paragraph" and k and
                                  root.find('%sstyle[@%sstyleId="%s"]' % (W, W, k)).get(W + "default") == "1"), None)

    def chain(self, sid):
        seen = []
        while sid and sid in self.by_id and sid not in seen:
            seen.append(sid)
            sid = self.by_id[sid]["based"]
        return [self.by_id[s] for s in seen]

    def get(self, sid, key):
        for info in self.chain(sid):
            if info.get(key) is not None:
                return info[key]
        return None

    def name(self, sid):
        return self.by_id.get(sid, {}).get("name", "") if sid else ""


def _rpr_marks(rpr):
    out = {}
    c = rpr.find(W + "color")
    if c is not None and c.get(W + "val"):
        out["color"] = c.get(W + "val").upper()
    h = rpr.find(W + "highlight")
    if h is not None and h.get(W + "val"):
        out["highlight"] = h.get(W + "val")
    s = rpr.find(W + "shd")
    if s is not None and s.get(W + "fill"):
        out["shd"] = s.get(W + "fill").upper()
    return out


# ==================================================================== numbering
FMT = {}


def _fmt_num(v, fmt):
    if fmt in ("upperRoman", "lowerRoman"):
        from letterfmt import roman
        r = roman(v)
        return r if fmt == "upperRoman" else r.lower()
    if fmt in ("upperLetter", "lowerLetter"):
        s = ""
        while v > 0:
            v, rem = divmod(v - 1, 26)
            s = chr(65 + rem) + s
        return s if fmt == "upperLetter" else s.lower()
    return str(v)


class Numbering:
    def __init__(self, doc):
        self.num_to_abs, self.overrides, self.levels = {}, {}, {}
        try:
            root = doc.part.numbering_part.element
        except Exception:  # no numbering part
            root = None
        if root is None:
            return
        for a in root.findall(W + "abstractNum"):
            aid = a.get(W + "abstractNumId")
            lv = {}
            for l in a.findall(W + "lvl"):
                il = int(l.get(W + "ilvl"))
                st = l.find(W + "start")
                nf = l.find(W + "numFmt")
                lt = l.find(W + "lvlText")
                lv[il] = {
                    "start": int(st.get(W + "val")) if st is not None else 1,
                    "fmt": nf.get(W + "val") if nf is not None else "decimal",
                    "text": lt.get(W + "val") if lt is not None else "",
                }
            self.levels[aid] = lv
        for n in root.findall(W + "num"):
            nid = n.get(W + "numId")
            a = n.find(W + "abstractNumId")
            self.num_to_abs[nid] = a.get(W + "val") if a is not None else None
            for ov in n.findall(W + "lvlOverride"):
                so = ov.find(W + "startOverride")
                if so is not None:
                    self.overrides[(nid, int(ov.get(W + "ilvl")))] = int(so.get(W + "val"))
        self.counters = collections.defaultdict(lambda: [None] * 9)

    def advance(self, nid, ilvl):
        """Advance the counter for (numId, ilvl); return (level_text, values, fmts)."""
        aid = self.num_to_abs.get(nid)
        if aid is None or aid not in self.levels:
            return None
        lv = self.levels[aid]
        cnt = self.counters[aid]
        info = lv.get(ilvl, {"start": 1, "fmt": "decimal", "text": "%%%d." % (ilvl + 1)})
        start = self.overrides.get((nid, ilvl), info["start"])
        cnt[ilvl] = start if cnt[ilvl] is None else cnt[ilvl] + 1
        for d in range(ilvl + 1, 9):
            cnt[d] = None
        if info["fmt"] in ("none", "bullet"):
            return None

        def rep(m):
            k = int(m.group(1)) - 1
            li = lv.get(k, {"start": 1, "fmt": "decimal"})
            val = cnt[k] if cnt[k] is not None else li["start"]
            return _fmt_num(val, li["fmt"])
        text = re.sub(r"%(\d)", rep, info["text"])
        parent_refs = any(int(x) - 1 < ilvl for x in re.findall(r"%(\d)", info["text"]))
        return text.strip().rstrip(".)").strip(), parent_refs


# ===================================================================== marking
def is_dark(c):
    if not c or c in ("AUTO", "000000"):
        return True
    try:
        r, g, b = int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)
    except ValueError:
        return True
    return max(r, g, b) < 0x50 or (r > 0xF0 and g > 0xF0 and b > 0xF0)


def _ancestor_tags(node, stop):
    tags = set()
    a = node.getparent()
    while a is not None and a is not stop:
        tags.add(a.tag)
        a = a.getparent()
    return tags


class Marker:
    def __init__(self, styles, mode):
        self.styles = styles
        self.mode = mode  # ("color","0000FF") / ("highlight","yellow") / ("shading","FFFF00") / ("ins",None)

    def run_props(self, r, para_style):
        rpr = r.find(W + "rPr")
        props = {"color": None, "highlight": None, "shd": None, "rstyle": None}
        if rpr is not None:
            props.update({k: v for k, v in _rpr_marks(rpr).items()})
            rs = rpr.find(W + "rStyle")
            if rs is not None:
                props["rstyle"] = rs.get(W + "val")
        for key in ("color", "highlight", "shd"):
            if props[key] is None and props["rstyle"]:
                props[key] = self.styles.get(props["rstyle"], key)
            if props[key] is None and para_style:
                props[key] = self.styles.get(para_style, key)
        return props

    def is_marked(self, r, para_style, anc):
        kind, val = self.mode
        if kind == "ins":
            return W + "ins" in anc or W + "moveTo" in anc
        p = self.run_props(r, para_style)
        if kind == "color":
            return (p["color"] or "").upper() == val
        if kind == "highlight":
            return (p["highlight"] or "") == val
        if kind == "shading":
            return (p["shd"] or "").upper() == val
        return False


def run_text(r):
    out = []
    for c in r:
        t = c.tag
        if t in (W + "t", M + "t"):
            out.append(c.text or "")
        elif t == W + "tab":
            out.append("\t")
        elif t in (W + "br", W + "cr"):
            out.append("\n")
        elif t == W + "noBreakHyphen":
            out.append("-")
        elif t == W + "sym":
            out.append("□")
    return "".join(out)


def iter_runs(container):
    """Yield (run, ancestor_tags) for visible runs (w:r and m:r) in document order."""
    for r in container.iter(W + "r", M + "r"):
        anc = _ancestor_tags(r, container)
        if anc & SKIP_ANCESTORS:
            continue
        if r.tag == W + "r" and M + "r" in anc:
            continue
        yield r, anc


def para_style_id(p):
    ppr = p.find(W + "pPr")
    if ppr is not None:
        ps = ppr.find(W + "pStyle")
        if ps is not None:
            return ps.get(W + "val")
    return None


def scan_runs(container, marker, para_style):
    """Return (full_text, marked_text_pieces(list of (text, marked)))."""
    pieces = []
    for r, anc in iter_runs(container):
        t = run_text(r)
        if not t:
            continue
        pieces.append((t, marker.is_marked(r, para_style, anc) if marker else False))
    return pieces


def detect_mark(body_elems, styles):
    stats = collections.Counter()
    total = 0
    probe = Marker(styles, ("none", None))
    for el in body_elems:
        for p in el.iter(W + "p"):
            sname = styles.name(para_style_id(p) or "").lower()
            if sname.startswith("heading") or "title" in sname or styles.get(para_style_id(p), "outline") is not None:
                continue   # heading colours come from the style, not from revision marking
            for r, anc in iter_runs(p):
                t = run_text(r).strip()
                if not t:
                    continue
                n = len(t)
                total += n
                if W + "ins" in anc:
                    stats[("ins", None)] += n
                pr = probe.run_props(r, None)   # direct or character-style formatting only
                if W + "hyperlink" in anc or (pr["rstyle"] and "hyperlink" in styles.name(pr["rstyle"]).lower()):
                    continue
                if pr["color"] and not is_dark(pr["color"].upper()):
                    stats[("color", pr["color"].upper())] += n
                if pr["highlight"] and pr["highlight"] != "none":
                    stats[("highlight", pr["highlight"])] += n
                if pr["shd"] and pr["shd"] not in ("AUTO", "FFFFFF"):
                    stats[("shading", pr["shd"])] += n
    return stats, total


def parse_mark_arg(s):
    if s == "auto":
        return None
    if s == "ins":
        return ("ins", None)
    k, _, v = s.partition(":")
    k = {"colour": "color"}.get(k, k)
    if k not in ("color", "highlight", "shading") or not v:
        raise SystemExit("bad --mark %r" % s)
    return (k, v.upper() if k != "highlight" else v)


# ================================================================== body walk
def body_elements(doc):
    """Top-level block elements (paragraphs / tables), with content controls unwrapped."""
    out = []

    def walk(parent):
        for el in parent:
            if el.tag in (W + "p", W + "tbl"):
                out.append(el)
            elif el.tag == W + "sdt":
                c = el.find(W + "sdtContent")
                if c is not None:
                    walk(c)
            elif el.tag in (W + "customXml",):
                walk(el)
    walk(doc.element.body)
    return out


CAP_TABLE = re.compile(r"^\s*(TABLE|Table)\s+([IVXLC]+|\d+|[A-Z]\d*)\b")
CAP_FIG = re.compile(r"^\s*(Fig\.|Figure|FIGURE|Fig)\s*(\d+|[IVXLC]+)\b")


def caption_label(text, style_name):
    m = CAP_TABLE.match(text)
    if m:
        return "Table %s" % m.group(2)
    m = CAP_FIG.match(text)
    if m:
        word = "Fig." if m.group(1).lower().startswith("fig") and m.group(1) != "Figure" else "Figure"
        if m.group(1) == "FIGURE":
            word = "Figure"
        return "%s %s" % (word, m.group(2))
    return None


def has_figure(p):
    if p.find(".//" + W + "drawing") is not None:
        return True
    for pict in p.iter(W + "pict"):
        if pict.find(".//" + V + "imagedata") is not None:
            return True
    return False


def has_math(p):
    if p.find(".//" + M + "oMath") is not None:
        return True
    for ob in p.iter(W + "object"):
        ole = ob.find(".//" + O + "OLEObject")
        if ole is not None and "equation" in (ole.get("ProgID") or "").lower():
            return True
    return False


MANUAL_DEC = re.compile(r"^\s*(\d+(?:\.\d+)*)\.?\s+(\S.*)$")
MANUAL_ROMAN = re.compile(r"^\s*([IVXLC]+)\.\s+(\S.*)$")
MANUAL_LETTER = re.compile(r"^\s*([A-Z])\.\s+(\S.*)$")


def analyse(path, mark_arg="auto", scheme="auto"):
    doc = docx.Document(path)
    styles = Styles(doc)
    numbering = Numbering(doc)
    elems = body_elements(doc)

    mode = parse_mark_arg(mark_arg)
    stats, total = detect_mark(elems, styles)
    if mode is None:
        if not stats:
            raise SystemExit("No revision marks found (no coloured/highlighted text, no tracked insertions). "
                             "Pass --mark explicitly or check the manuscript.")
        mode = stats.most_common(1)[0][0]
    marker = Marker(styles, mode)

    stack = {}          # heading level -> label part
    complete = {}       # heading level -> True if label already includes parents
    section, heading = "Front matter", ""
    seen_heading = False
    sections, captions, paras = [], [], []

    for idx, el in enumerate(elems):
        if el.tag == W + "tbl":
            pieces = []
            for p in el.iter(W + "p"):
                pieces += scan_runs(p, marker, para_style_id(p))
            rows = []
            for tr in el.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    cells.append(" ".join("".join(t for t, _ in scan_runs(p, None, None)) for p in tc.iter(W + "p")).strip())
                rows.append(" | ".join(cells))
            paras.append({"idx": idx, "kind": "table", "section": section, "heading": heading,
                          "text": "\n".join(rows), "pieces": pieces, "style": ""})
            continue

        sid = para_style_id(el) or styles.default_para
        sname = styles.name(sid)
        pieces = scan_runs(el, marker, sid)
        text = "".join(t for t, _ in pieces).strip()

        # ---------------------------------------------------------- headings
        level = None
        m = re.match(r"^heading\s*(\d)$", sname.strip(), re.I)
        if m:
            level = int(m.group(1)) - 1
        else:
            ppr = el.find(W + "pPr")
            ol = ppr.find(W + "outlineLvl") if ppr is not None else None
            lvl = int(ol.get(W + "val")) if ol is not None else styles.get(sid, "outline")
            if lvl is not None and lvl < 9 and "title" not in sname.lower():
                level = lvl
        # direct or style numbering
        numId = ilvl = None
        ppr = el.find(W + "pPr")
        npr = ppr.find(W + "numPr") if ppr is not None else None
        if npr is not None:
            n_ = npr.find(W + "numId")
            l_ = npr.find(W + "ilvl")
            numId = n_.get(W + "val") if n_ is not None else None
            ilvl = int(l_.get(W + "val")) if l_ is not None else None
        if numId is None:
            numId = styles.get(sid, "numId")
        if ilvl is None:
            ilvl = styles.get(sid, "ilvl") or 0

        if level is not None and text:
            seen_heading = True
            label, full = None, False
            if numId and numId != "0":
                res = numbering.advance(numId, ilvl)
                if res:
                    label, full = res
            if label is None:
                mm = MANUAL_DEC.match(text)
                if mm and len(mm.group(1)) < 12:
                    label, full = mm.group(1), True
                else:
                    mm = MANUAL_ROMAN.match(text) if level == 0 else MANUAL_LETTER.match(text)
                    if mm:
                        label, full = mm.group(1), False
            for d in list(stack):
                if d >= level:
                    del stack[d]
                    complete.pop(d, None)
            if label:
                stack[level] = label
                complete[level] = full
                if full:
                    lab = label
                else:
                    parts = []
                    for d in sorted(stack):
                        if d > level:
                            continue
                        if complete.get(d):
                            parts = [stack[d]]
                        else:
                            parts.append(stack[d])
                    lab = ".".join(parts)
                section = "Section " + lab
            else:
                section = re.sub(r"\s+", " ", text).strip().rstrip(":")
            heading = re.sub(r"^\s*(\d+(\.\d+)*\.?|[IVXLC]+\.|[A-Z]\.)\s+", "", text).strip()
            sections.append({"label": section, "title": heading, "idx": idx})
            continue
        elif level is None and numId and numId != "0" and text:
            numbering.advance(numId, ilvl)   # keep list counters in sync

        if not seen_heading:
            low = sname.lower()
            if "title" in low and not text.lower().startswith("abstract"):
                section = "Title"
            elif "abstract" in low or re.match(r"^\s*abstract\b", text, re.I):
                section = "Abstract"
            elif "keyword" in low or re.match(r"^\s*(index terms|keywords?)\b", text, re.I):
                section = "Index Terms" if text.lower().startswith("index") else "Keywords"
            elif section == "Front matter" and "author" in low:
                section = "Author information"

        cap = caption_label(text, sname) if ("caption" in sname.lower() or CAP_TABLE.match(text) or CAP_FIG.match(text)) and len(text) < 400 else None
        kind = "caption" if cap else ("figure" if has_figure(el) else ("equation" if has_math(el) and len(text) < 120 else "para"))
        if cap:
            captions.append({"label": cap, "text": text, "idx": idx, "section": section})
        paras.append({"idx": idx, "kind": kind, "section": section, "heading": heading, "text": text,
                      "pieces": pieces, "style": sname, "label": cap})

    # ------------------------------------------------------- choose blocks
    by_idx = {p["idx"]: p for p in paras}
    blocks = []

    def marked_info(p):
        flags = bridge([m for _, m in p["pieces"]], [t for t, _ in p["pieces"]])
        mk = "".join(t for (t, _), f in zip(p["pieces"], flags) if f)
        tot = len("".join(t for t, _ in p["pieces"]).strip()) or 1
        return mk, min(1.0, len(mk.strip()) / tot)

    for p in paras:
        mk, ratio = marked_info(p)
        if len(re.sub(r"\W", "", mk)) < 10 and ratio < 0.5 and p["kind"] != "table":
            mk = ""   # only punctuation / a cross-reference number is coloured: not a revision
        if p["kind"] == "table":
            p["label"] = None
            for d in (-1, -2, 1):
                q = by_idx.get(p["idx"] + d)
                if q and q.get("kind") == "caption" and q["label"].startswith("Table"):
                    p["label"] = q["label"]
                    break
        if mk.strip():
            p["marked_text"], p["marked_ratio"] = segments_text(p["pieces"]), round(ratio, 3)
            blocks.append(p)
    marked_idx = {b["idx"] for b in blocks}
    for p in paras:
        if p["idx"] in marked_idx:
            continue
        if p["kind"] == "figure":
            for d in (1, 2, -1):
                q = by_idx.get(p["idx"] + d)
                if q and q["idx"] in marked_idx and q["kind"] == "caption" and not q["label"].startswith("Table"):
                    p.update(label=q["label"], marked_text="", marked_ratio=0.0,
                             note="image itself carries no mark; its caption is marked")
                    blocks.append(p)
                    break
        elif p["kind"] == "equation":
            if p["idx"] - 1 in marked_idx and p["idx"] + 1 in marked_idx:
                p.update(marked_text="", marked_ratio=0.0,
                         note="unmarked equation between two marked paragraphs — include only if it is new")
                blocks.append(p)
    blocks.sort(key=lambda b: b["idx"])
    out_blocks = []
    for k, b in enumerate(blocks, 1):
        out_blocks.append({
            "id": "B%03d" % k, "idx": b["idx"], "kind": b["kind"], "section": b["section"],
            "heading": b["heading"], "label": b.get("label"), "marked_ratio": b["marked_ratio"],
            "marked_text": b["marked_text"], "text": b["text"],
            **({"note": b["note"]} if b.get("note") else {}),
        })

    if scheme == "auto":
        roman = sum(1 for s in sections if re.match(r"Section [IVXLC]+(\.|$)", s["label"]))
        dec = sum(1 for s in sections if re.match(r"Section \d", s["label"]))
        scheme = "ieee" if roman >= dec else "decimal"
    return {
        "source": os.path.abspath(path), "format": "docx",
        "mark": {"kind": mode[0], "value": mode[1]},
        "mark_stats": [{"kind": k[0], "value": k[1], "chars": n} for k, n in stats.most_common(8)],
        "total_chars": total, "scheme": scheme,
        "sections": sections, "captions": captions, "blocks": out_blocks,
    }


BRIDGE_MAX = 25


def bridge(flags, texts):
    """Treat a short unmarked gap between two marked pieces as marked when it does not
    cross a sentence boundary — typically a black citation number or cross-reference
    inside a revised sentence ("Reference [126] introduced …")."""
    flags = list(flags)
    n = len(flags)
    i = 0
    while i < n:
        if flags[i]:
            i += 1
            continue
        j = i
        while j < n and not flags[j]:
            j += 1
        gap = "".join(texts[i:j])
        if 0 < i and j < n and len(gap.strip()) <= BRIDGE_MAX and not re.search(r"[.!?]\s+[A-Z]", gap):
            for k in range(i, j):
                flags[k] = True
        i = j
    return flags


def segments_text(pieces):
    """Marked text with ' … ' where unmarked text was skipped."""
    flags = bridge([m for _, m in pieces], [t for t, _ in pieces])
    pieces = [(t, f) for (t, _), f in zip(pieces, flags)]
    out, gap = [], False
    for t, m in pieces:
        if m:
            if gap and out:
                out.append(" … ")
            out.append(t)
            gap = False
        elif t.strip():
            gap = True
        elif out and not gap:
            out.append(t)   # whitespace between two marked runs
    return re.sub(r"\s+", " ", "".join(out)).strip().lstrip(".,;:) ").strip()


def write_digest(res, path):
    lines = ["# Revision blocks — %s" % os.path.basename(res["source"]), "",
             "Mark: %s %s · scheme: %s · %d blocks" % (res["mark"]["kind"], res["mark"]["value"] or "",
                                                        res["scheme"], len(res["blocks"])), ""]
    lines.append("## Section map")
    for s in res["sections"]:
        lines.append("- %s — %s" % (s["label"], s["title"]))
    lines.append("")
    cur = None
    for b in res["blocks"]:
        if b["section"] != cur:
            cur = b["section"]
            lines += ["", "## %s" % cur]
        lab = (" [%s]" % b["label"]) if b.get("label") else ""
        lines.append("")
        lines.append("### %s · %s%s · marked %.0f%%" % (b["id"], b["kind"], lab, 100 * b["marked_ratio"]))
        if b.get("note"):
            lines.append("_note: %s_" % b["note"])
        if b["kind"] == "table":
            lines.append("TABLE CONTENT: " + b["text"][:1500].replace("\n", " // "))
        elif b["marked_ratio"] >= 0.95 or not b["marked_text"]:
            lines.append(b["text"] or "(image)")
        else:
            lines.append("MARKED: " + b["marked_text"])
            lines.append("FULL PARAGRAPH: " + b["text"])
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("manuscript")
    ap.add_argument("-o", "--out", default="revisions.json")
    ap.add_argument("--mark", default="auto")
    ap.add_argument("--scheme", default="auto", choices=["auto", "ieee", "decimal"])
    a = ap.parse_args()
    res = analyse(a.manuscript, a.mark, a.scheme)
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(res, f, ensure_ascii=False, indent=1)
    md = os.path.splitext(a.out)[0] + ".md"
    write_digest(res, md)
    print("Mark used: %s %s" % (res["mark"]["kind"], res["mark"]["value"] or ""))
    print("Mark candidates (chars):", ", ".join("%s:%s=%d" % (s["kind"], s["value"], s["chars"]) for s in res["mark_stats"]))
    print("Sections: %d · captions: %d · revision blocks: %d" % (len(res["sections"]), len(res["captions"]), len(res["blocks"])))
    kinds = collections.Counter(b["kind"] for b in res["blocks"])
    print("Block kinds:", dict(kinds))
    print("Wrote", a.out, "and", md)


if __name__ == "__main__":
    main()
