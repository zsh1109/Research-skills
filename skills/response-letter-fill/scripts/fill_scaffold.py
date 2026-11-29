#!/usr/bin/env python3
"""Fill a response-letter scaffold with responses and revision excerpts.

Usage:
    python fill_scaffold.py --scaffold scaffold.docx --revisions revisions.json \
        --fill fill.json -o Response_filled.docx [--manuscript revised.docx]
        [--overwrite] [--color 0000FF]

fill.json:
{
  "slots": {
    "E1":   {"response": ["paragraph", "..."]},
    "R1C1": {"response": ["paragraph", "..."],
             "revisions": [
                {"location": "Section II", "blocks": ["B005", "B006"]},
                {"blocks": [{"id": "B020", "mode": "marked"}]}
             ]}
  }
}

* response paragraphs are plain text; "[[CHECK: ...]]" is rendered highlighted.
* each revision group becomes "Revision k: (in <location>)" ("Revision:" when the
  slot has only one) followed by the blocks, copied from the manuscript XML
  (formatting, equations, images and tables preserved) and recoloured blue.
* location defaults to the first block's caption label (tables/figures) or section.
* block mode: "auto" (default: whole paragraph if >=50% marked, else only the
  marked sentences joined by " … "), "paragraph", or "marked".
* slots already containing text are left untouched unless --overwrite.
"""
import argparse
import copy
import io
import json
import os
import re
import sys

import docx
from docx.opc.constants import RELATIONSHIP_TYPE as RT
from docx.opc.part import Part
from docx.oxml.ns import qn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import letterfmt as lf  # noqa: E402
import scaffold_parse as sp  # noqa: E402

W = lf.W
M = "{http://schemas.openxmlformats.org/officeDocument/2006/math}"
R_NS = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
WP = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
MK = "_mk"   # temporary attribute marking revision-marked runs

REMOVE_TAGS = {W + t for t in ("del", "moveFrom", "bookmarkStart", "bookmarkEnd", "commentRangeStart",
                               "commentRangeEnd", "proofErr", "permStart", "permEnd", "rPrChange", "pPrChange",
                               "sectPr", "lastRenderedPageBreak", "tblPrChange", "trPrChange", "tcPrChange",
                               "numberingChange", "moveFromRangeStart", "moveFromRangeEnd", "moveToRangeStart",
                               "moveToRangeEnd", "customXmlInsRangeStart", "customXmlInsRangeEnd")}
UNWRAP_TAGS = {W + t for t in ("ins", "moveTo", "hyperlink", "smartTag", "customXml", "fldSimple", "dir", "bdo")}
REF_TAGS = {W + t for t in ("footnoteReference", "endnoteReference", "commentReference", "annotationRef")}


# ===================================================================== helpers
def unwrap(el):
    parent = el.getparent()
    if parent is None:
        return
    idx = parent.index(el)
    kids = [c for c in el if c.tag not in (W + "sdtPr", W + "sdtEndPr", W + "fldData")]
    if el.tag == W + "sdt":
        content = el.find(W + "sdtContent")
        kids = list(content) if content is not None else []
    for k, c in enumerate(kids):
        parent.insert(idx + k, c)
    parent.remove(el)


def clean(el):
    for t in list(el.iter()):
        if t.tag in REMOVE_TAGS and t.getparent() is not None:
            t.getparent().remove(t)
    for t in list(el.iter(*REF_TAGS)):
        r = t.getparent()
        if r is not None and r.getparent() is not None:
            r.getparent().remove(r)
    changed = True
    while changed:
        changed = False
        for t in list(el.iter()):
            if (t.tag in UNWRAP_TAGS or (t.tag == W + "sdt" and t is not el)) and t.getparent() is not None:
                unwrap(t)
                changed = True
                break
    for p in ([el] if el.tag == W + "p" else list(el.iter(W + "p"))):
        flatten_fields(p)


def flatten_fields(p):
    """Keep only the displayed result of complex fields (citations, cross-refs, SEQ)."""
    stack = []
    for r in list(p.iter(W + "r")):
        if r.getparent() is None:
            continue
        fc = r.find(W + "fldChar")
        kill = False
        if fc is not None:
            typ = fc.get(W + "fldCharType")
            if typ == "begin":
                stack.append("instr")
            elif typ == "separate" and stack:
                stack[-1] = "result"
            elif typ == "end" and stack:
                stack.pop()
            kill = True
        elif r.find(W + "instrText") is not None or "instr" in stack:
            kill = True
        if kill:
            r.getparent().remove(r)


def recolor_run(r, color, keep_size):
    rpr = r.find(W + "rPr")
    if rpr is None:
        rpr = r.makeelement(W + "rPr", {})
        r.insert(0, rpr)
    for tag in ("color", "highlight", "shd", "rStyle", "szCs") + (() if keep_size else ("sz",)):
        for c in rpr.findall(W + tag):
            rpr.remove(c)
    rf = rpr.find(W + "rFonts")
    if rf is not None and not keep_size and not any("symbol" in (v or "").lower() or "math" in (v or "").lower()
                                  for v in rf.attrib.values()):
        rpr.remove(rf)
    if hasattr(rpr, "get_or_add_color"):
        rpr.get_or_add_color().set(qn("w:val"), color)
    else:  # plain lxml element (math run properties): append respecting order loosely
        c = rpr.makeelement(W + "color", {W + "val": color})
        rpr.append(c)


def text_of(r):
    return "".join((t.text or "") for t in r.iter(W + "t", M + "t"))


# ===================================================================== copier
class Copier:
    def __init__(self, src_doc, tgt_doc, color, marker, styles):
        self.src_part, self.tgt_part = src_doc.part, tgt_doc.part
        self.tgt_doc = tgt_doc
        self.color = color
        self.marker, self.styles = marker, styles
        self.cap_style = lf.caption_style_id(tgt_doc)
        sect = tgt_doc.sections[0]
        self.text_w = int((sect.page_width - sect.left_margin - sect.right_margin) / 635)  # twips
        self.rel_map = {}
        self.warnings = []
        self.next_docpr = 5000
        self.tgt_styles = {s.style_id for s in tgt_doc.styles}

    # ------------------------------------------------------ relationships
    def copy_rels(self, el):
        for node in el.iter():
            for attr, val in list(node.attrib.items()):
                if not attr.startswith("{%s}" % R_NS):
                    continue
                node.set(attr, self._map_rel(val))
            if node.tag == WP + "docPr":
                self.next_docpr += 1
                node.set("id", str(self.next_docpr))

    def _map_rel(self, rId):
        if rId in self.rel_map:
            return self.rel_map[rId]
        rel = self.src_part.rels.get(rId)
        if rel is None:
            self.warnings.append("dangling relationship %s dropped" % rId)
            return rId
        if rel.is_external:
            new = self.tgt_part.relate_to(rel.target_ref, rel.reltype, is_external=True)
        else:
            tp = rel.target_part
            new = None
            if rel.reltype == RT.IMAGE:
                try:
                    new, _ = self.tgt_part.get_or_add_image(io.BytesIO(tp.blob))
                except Exception:
                    new = None
            if new is None:
                tmpl = re.sub(r"\d*(\.\w+)$", r"%d\1", str(tp.partname))
                pn = self.tgt_part.package.next_partname(tmpl)
                part = Part(pn, tp.content_type, tp.blob, self.tgt_part.package)
                new = self.tgt_part.relate_to(part, rel.reltype)
                if len(getattr(tp, "rels", {}) or {}) > 0:
                    self.warnings.append("%s has nested relationships that were not copied" % tp.partname)
        self.rel_map[rId] = new
        return new

    # ------------------------------------------------------ marking
    def tag_marks(self, el):
        from extract_revisions import iter_runs, para_style_id
        ps_default = self.styles.default_para
        for p in ([el] if el.tag == W + "p" else list(el.iter(W + "p"))):
            ps = para_style_id(p) or ps_default
            for r, anc in iter_runs(p):
                if self.marker.is_marked(r, ps, anc):
                    r.set(MK, "1")

    @staticmethod
    def strip_marks(el):
        for n in el.iter():
            if MK in n.attrib:
                del n.attrib[MK]

    def keep_marked_only(self, p):
        from extract_revisions import bridge
        kids = [c for c in p if c.tag != W + "pPr"]
        flags = []
        for c in kids:
            if c.tag == W + "r":
                flags.append(c.get(MK) == "1")
            elif c.tag in (M + "oMath", M + "oMathPara"):
                flags.append(any(x.get(MK) == "1" for x in c.iter(M + "r")))
            else:
                flags.append(False)
        texts = [text_of(c) if c.tag in (W + "r", M + "oMath", M + "oMathPara") else "" for c in kids]
        for c, f in zip(kids, bridge(flags, texts)):
            if f and c.tag == W + "r":
                c.set(MK, "1")
            elif f:
                for x in c.iter(M + "r"):
                    x.set(MK, "1")
        kept_any, gap = False, False
        for c in kids:
            if c.tag == W + "r":
                marked = c.get(MK) == "1"
            elif c.tag in (M + "oMath", M + "oMathPara"):
                marked = any(x.get(MK) == "1" for x in c.iter(M + "r"))
            else:
                marked = False
            if marked:
                if gap and kept_any:
                    ell = p.makeelement(W + "r", {})
                    t = ell.makeelement(W + "t", {"{http://www.w3.org/XML/1998/namespace}space": "preserve"})
                    t.text = " … "
                    ell.append(t)
                    c.addprevious(ell)
                kept_any, gap = True, False
            else:
                txt = text_of(c) if c.tag in (W + "r", M + "oMath", M + "oMathPara") else ""
                if txt.strip():
                    gap = True
                    p.remove(c)
                elif c.tag == W + "r" and kept_any and not gap:
                    pass  # whitespace between marked runs
                else:
                    p.remove(c)
        # trim leading whitespace
        for r in p.findall(W + "r"):
            t = r.find(W + "t")
            if t is not None and t.text:
                t.text = t.text.lstrip()
                if t.text:
                    break

    # ------------------------------------------------------ paragraphs
    def fix_para(self, p, kind):
        ppr = p.find(W + "pPr")
        if ppr is None:
            ppr = p.makeelement(W + "pPr", {})
            p.insert(0, ppr)
        ppr = p.pPr if hasattr(p, "pPr") and p.pPr is not None else ppr
        if hasattr(ppr, "_remove_numPr"):
            ppr._remove_numPr()
            ppr._remove_sectPr()
            ppr._remove_pStyle()
            ppr._remove_ind()
            ppr._remove_spacing()
            ppr._remove_jc()
            ppr._remove_outlineLvl()
            ppr._remove_pageBreakBefore()
            for t in ("framePr", "pBdr", "shd"):
                for c in ppr.findall(W + t):
                    ppr.remove(c)
            if kind == "caption" and self.cap_style:
                ppr.get_or_add_pStyle().set(qn("w:val"), self.cap_style)
            sp_ = ppr.get_or_add_spacing()
            sp_.set(qn("w:after"), "40")
            if kind in ("caption", "figure", "equation"):
                ppr.get_or_add_jc().set(qn("w:val"), "center")
                if kind == "caption":
                    sp_.set(qn("w:line"), "240")
                    sp_.set(qn("w:lineRule"), "auto")
            else:
                ppr.get_or_add_ind().set(qn("w:firstLine"), "420")
                ppr.get_or_add_jc().set(qn("w:val"), "both")
        # paragraph-mark run properties
        mrpr = ppr.find(W + "rPr")
        if mrpr is not None:
            ppr.remove(mrpr)
        keep_size = kind in ("caption",)
        for r in p.iter(W + "r"):
            recolor_run(r, self.color, keep_size)
            if kind == "caption" and r.find(W + "rPr") is not None and r.find(W + "rPr").find(W + "rFonts") is None:
                r.find(W + "rPr").get_or_add_rFonts().set(qn("w:ascii"), "Times New Roman")
                r.find(W + "rPr").find(W + "rFonts").set(qn("w:hAnsi"), "Times New Roman")
        for r in p.iter(M + "r"):
            if r.find(W + "rPr") is None:
                r.insert(0, r.makeelement(W + "rPr", {}))
            recolor_run(r, self.color, True)
        if kind == "figure":
            self.fit_drawings(p)

    def fit_drawings(self, p):
        max_emu = self.text_w * 635
        for ext in p.iter(WP + "extent"):
            cx, cy = int(ext.get("cx", 0)), int(ext.get("cy", 0))
            if cx > max_emu > 0:
                f = max_emu / cx
                ext.set("cx", str(int(cx * f)))
                ext.set("cy", str(int(cy * f)))
                drawing = ext.getparent()
                for aext in drawing.iter(A + "ext"):
                    if aext.get("cx"):
                        aext.set("cx", str(int(int(aext.get("cx")) * f)))
                        aext.set("cy", str(int(int(aext.get("cy")) * f)))
        for anchor in list(p.iter(WP + "anchor")):
            self.warnings.append("floating image converted to inline position may need manual adjustment")
            break

    # ------------------------------------------------------ tables
    def fix_table(self, tbl):
        tblPr = tbl.find(W + "tblPr")
        if tblPr is not None:
            st = tblPr.find(W + "tblStyle")
            if st is not None and st.get(W + "val") not in self.tgt_styles:
                tblPr.remove(st)
                if tblPr.find(W + "tblBorders") is None:
                    b = tblPr.makeelement(W + "tblBorders", {})
                    for side in ("top", "left", "bottom", "right", "insideH", "insideV"):
                        b.append(b.makeelement(W + side, {W + "val": "single", W + "sz": "4", W + "space": "0",
                                                          W + "color": "auto"}))
                    # schema order: ... tblW, jc, tblCellSpacing, tblInd, tblBorders, shd, tblLayout, tblCellMar, tblLook ...
                    after = [tblPr.find(W + t) for t in ("shd", "tblLayout", "tblCellMar", "tblLook", "tblCaption", "tblDescription")]
                    after = [x for x in after if x is not None]
                    if after:
                        after[0].addprevious(b)
                    else:
                        tblPr.append(b)
            for t in ("tblInd", "tblpPr"):
                for c in tblPr.findall(W + t):
                    tblPr.remove(c)
            w = tblPr.find(W + "tblW")
            if w is not None:
                w.set(W + "type", "pct")
                w.set(W + "w", "5000")
        grid = tbl.find(W + "tblGrid")
        if grid is not None:
            cols = grid.findall(W + "gridCol")
            total = sum(int(c.get(W + "w", "0")) for c in cols) or 1
            f = self.text_w / total
            if f < 1:
                for c in cols:
                    c.set(W + "w", str(int(int(c.get(W + "w", "0")) * f)))
                for tcw in tbl.iter(W + "tcW"):
                    if tcw.get(W + "type") == "dxa":
                        tcw.set(W + "w", str(int(int(tcw.get(W + "w", "0")) * f)))
        for p in tbl.iter(W + "p"):
            ppr = p.find(W + "pPr")
            if ppr is not None:
                for t in ("pStyle", "numPr", "rPr"):
                    for c in ppr.findall(W + t):
                        ppr.remove(c)
            for r in p.iter(W + "r"):
                recolor_run(r, self.color, True)
            for r in p.iter(M + "r"):
                if r.find(W + "rPr") is None:
                    r.insert(0, r.makeelement(W + "rPr", {}))
                recolor_run(r, self.color, True)

    # ------------------------------------------------------ entry
    def copy_block(self, el, block, mode):
        new = copy.deepcopy(el)
        kind = block["kind"]
        if kind == "para" and mode == "auto":
            mode = "paragraph" if block.get("marked_ratio", 1) >= 0.5 else "marked"
        if kind == "para" and mode == "marked":
            self.tag_marks(new)
        clean(new)
        if new.tag == W + "tbl":
            self.fix_table(new)
        else:
            if kind == "para" and mode == "marked":
                self.keep_marked_only(new)
            self.fix_para(new, kind)
        self.copy_rels(new)
        self.strip_marks(new)
        return [new]


# ===================================================================== main
def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scaffold", required=True)
    ap.add_argument("--revisions", required=True)
    ap.add_argument("--fill", required=True)
    ap.add_argument("--manuscript", help="defaults to the 'source' recorded in revisions.json")
    ap.add_argument("-o", "--out", required=True)
    ap.add_argument("--overwrite", action="store_true")
    ap.add_argument("--color", default=lf.REV_COLOR)
    a = ap.parse_args()

    if os.path.abspath(a.out) == os.path.abspath(a.scaffold):
        sys.exit("ERROR: write to a new file, not over the scaffold")
    with open(a.revisions, encoding="utf-8") as f:
        rev = json.load(f)
    with open(a.fill, encoding="utf-8") as f:
        fill = json.load(f)
    blocks = {b["id"]: b for b in rev["blocks"]}
    ms_path = a.manuscript or rev["source"]

    tgt = docx.Document(a.scaffold)
    parsed = sp.parse(tgt)
    slot_by_id = {}
    for s in parsed["slots"]:
        if s["id"] in slot_by_id:
            print("WARNING: duplicate slot id %s in scaffold (numbering error); only the first is filled" % s["id"])
            continue
        slot_by_id[s["id"]] = s

    copier, src_elems = None, None
    if rev.get("format", "docx") == "docx":
        import extract_revisions as er
        src = docx.Document(ms_path)
        styles = er.Styles(src)
        marker = er.Marker(styles, (rev["mark"]["kind"], rev["mark"]["value"]))
        copier = Copier(src, tgt, a.color, marker, styles)
        src_elems = er.body_elements(src)

    filled, skipped, used = [], [], set()
    errors = []
    slots_in = fill.get("slots", fill)
    for sid, spec in slots_in.items():
        slot = slot_by_id.get(sid)
        if slot is None:
            errors.append("fill.json has slot %s which is not in the scaffold" % sid)
            continue
        if slot["filled"] and not a.overwrite:
            skipped.append(sid)
            continue
        for c in slot["content"]:
            if c.getparent() is not None:
                c.getparent().remove(c)
        new_elems = [lf.p_response_body(t) for t in (spec.get("response") or []) if t.strip()]
        revs = spec.get("revisions") or []
        for k, group in enumerate(revs, 1):
            items = [b if isinstance(b, dict) else {"id": b} for b in group.get("blocks", [])]
            items = [it for it in items if it["id"] in blocks or errors.append("%s: unknown block %s" % (sid, it["id"]))]
            if not items:
                continue
            first = blocks[items[0]["id"]]
            loc = group.get("location") or (first["label"] if first["kind"] in ("table", "figure", "caption")
                                            and first.get("label") else first["section"])
            new_elems.append(lf.p_revision_label(None if len(revs) == 1 else k, loc, a.color))
            for it in items:
                b = blocks[it["id"]]
                used.add(b["id"])
                if copier is not None:
                    new_elems += copier.copy_block(src_elems[b["idx"]], b, it.get("mode", group.get("mode", "auto")))
                else:  # LaTeX source: plain text
                    if b["kind"] in ("table", "figure"):
                        new_elems.append(lf.p_revision_text("[[CHECK: insert %s from the revised manuscript]]"
                                                            % (b.get("label") or b["kind"]), a.color))
                    else:
                        mode = it.get("mode", group.get("mode", "auto"))
                        use_marked = mode == "marked" or (mode == "auto" and b.get("marked_ratio", 1) < 0.5)
                        new_elems.append(lf.p_revision_text(b["marked_text"] if use_marked else b["text"], a.color))
        if not new_elems:
            new_elems = [lf.p_response_body("")]
        anchor = slot["heading"]
        for el in new_elems:
            anchor.addnext(el)
            anchor = el
        filled.append(sid)

    tgt.save(a.out)
    print("Saved", a.out)
    print("Filled %d slot(s); skipped %d already-filled slot(s)%s" % (
        len(filled), len(skipped), (": " + ", ".join(skipped)) if skipped else ""))
    empty = [s for s in slot_by_id if s not in slots_in and not slot_by_id[s]["filled"]]
    if empty:
        print("Slots left EMPTY (not in fill.json):", ", ".join(empty))
    unused = [b for b in rev["blocks"] if b["id"] not in used]
    print("Revision blocks used: %d / %d" % (len(used), len(rev["blocks"])))
    is_ref = lambda b: re.match(r"^(References|Bibliography|Reference)$", b["section"], re.I)
    refs = [b for b in unused if is_ref(b)]
    unused = [b for b in unused if not is_ref(b)]
    if refs:
        print("New/changed reference-list entries (not quoted, normal): %d" % len(refs))
    if unused:
        print("Revision blocks NOT quoted in any response (check they are covered or intentional):")
        for b in unused:
            print("   %s  %-14s %s" % (b["id"], b.get("label") or b["section"], (b["marked_text"] or b["text"])[:90]))
    checks = sum(json.dumps(v, ensure_ascii=False).count("[[CHECK:") for v in slots_in.values())
    if checks:
        print("[[CHECK: ...]] markers for the author: %d" % checks)
    if copier is not None:
        for w in sorted(set(copier.warnings)):
            print("WARNING:", w)
    for e in errors:
        print("ERROR:", e)
    if errors:
        sys.exit(2)


if __name__ == "__main__":
    main()
