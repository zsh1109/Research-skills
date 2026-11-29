"""Shared formatting helpers for the response-letter skills.

Every helper returns a ready-made <w:p> element that reproduces the paragraph
formats of the reference letter (assets/template.docx):

  Manuscript Number: XXX           bold label + plain value
  ********************             separator line
  Editor's Comments:               bold, outline level 0
  <comment text>                   italic, first-line indent
  Response to Editor's comments:   "heading 2" style (bold + underline)
  I. Reviewer # 1:                 bold, outline level 0
  Comment#1:                       "heading 2" style
  Responses to Comment#1:          bold + underline
  <response body>                  plain, first-line indent
  Revision 1: (in Section II)      bold-italic blue label, underlined location
  <revision excerpt>               blue

The same file is shipped in both skills so each skill stays self-contained.
"""
import re
from xml.sax.saxutils import escape

from docx.oxml import parse_xml
from docx.oxml.ns import nsdecls

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W = "{%s}" % W_NS
REV_COLOR = "0000FF"
SEPARATOR = "*" * 83

# ----------------------------------------------------------------- regexes
# Used by read_scaffold.py / fill_scaffold.py / check_letter.py to recognise
# the structural lines this skill writes.
RE_SEP = re.compile(r"^\s*\*{10,}\s*$")
RE_REVIEWERS_HEAD = re.compile(r"^\s*Reviewers?[’']?\s*Comments\s*:?\s*$", re.I)
RE_REVIEWER = re.compile(r"^\s*([IVXLC]+)\.\s*Reviewer\s*#\s*(\d+)\s*:?\s*$", re.I)
RE_COMMENT = re.compile(r"^\s*Comment\s*#\s*(\d+)\s*:?\s*$", re.I)
RE_RESPONSES = re.compile(r"^\s*Responses?\s+to\s+Comment\s*#\s*(\d+)\s*:?\s*$", re.I)
RE_EDITOR_HEAD = re.compile(r"^\s*(.*?(Editor|Chief|Board).*?)[’']?s?\s*Comments\s*:\s*$", re.I)
RE_EDITOR_RESP = re.compile(r"^\s*Response\s+to\s+(.*)\s+comments?\s*:\s*$", re.I)
RE_REVISION = re.compile(r"^\s*Revision(?:\s+(\d+))?\s*:\s*(\((?:in\s+)?[^)]*\))?\s*$", re.I)
RE_GROUP = re.compile(r"^\s*(Major|Minor|Specific|General|Other|Additional|Technical|Editorial)\b.*:\s*$", re.I)


def roman(n: int) -> str:
    vals = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
            (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    out = ""
    for v, s in vals:
        while n >= v:
            out += s
            n -= v
    return out


# ----------------------------------------------------------------- runs
def _rpr(b=False, i=False, u=False, color=None, highlight=None, snap=False):
    parts = []
    if b:
        parts.append("<w:b/>")
    if i:
        parts.append("<w:i/>")
    if snap:
        parts.append('<w:snapToGrid w:val="0"/>')
    if color:
        parts.append('<w:color w:val="%s"/>' % color)
    if u:
        parts.append('<w:u w:val="single"/>')
    if highlight:
        parts.append('<w:highlight w:val="%s"/>' % highlight)
    return "<w:rPr>%s</w:rPr>" % "".join(parts) if parts else ""


def run_xml(text, **fmt):
    """One or more <w:r> for `text`; tabs and newlines become w:tab / w:br."""
    rpr = _rpr(**fmt)
    out = []
    for k, line in enumerate(text.split("\n")):
        if k:
            out.append("<w:r>%s<w:br/></w:r>" % rpr)
        for j, chunk in enumerate(line.split("\t")):
            if j:
                out.append("<w:r>%s<w:tab/></w:r>" % rpr)
            if chunk:
                out.append('<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % (rpr, escape(chunk)))
    return "".join(out)


CHECK_RE = re.compile(r"(\[\[CHECK:.*?\]\])", re.S)


def rich_runs(text, **fmt):
    """Runs for body text. `[[CHECK: ...]]` markers are yellow-highlighted so
    the author can find every spot that needs their verification."""
    out = []
    for piece in CHECK_RE.split(text):
        if not piece:
            continue
        if CHECK_RE.fullmatch(piece):
            out.append(run_xml(piece, highlight="yellow", b=True, **{k: v for k, v in fmt.items() if k != "b"}))
        else:
            out.append(run_xml(piece, **fmt))
    return "".join(out)


def _p(ppr, runs):
    return parse_xml("<w:p %s><w:pPr>%s</w:pPr>%s</w:p>" % (nsdecls("w"), ppr, runs))


# ----------------------------------------------------------------- paragraphs
def p_label_value(label, value):
    return _p("", run_xml(label + ": ", b=True) + run_xml(value))


def p_bold(text, outline=True, before=None):
    ppr = "<w:keepNext/>"
    if before:
        ppr += '<w:spacing w:before="%d"/>' % before
    if outline:
        ppr += '<w:outlineLvl w:val="0"/>'
    return _p(ppr, run_xml(text, b=True))


def p_separator():
    return _p('<w:spacing w:before="80" w:after="80"/>', run_xml(SEPARATOR))


def p_comment_text(text, first_line=300):
    """Reviewer / editor comment text: italic with first-line indent."""
    ppr = ('<w:spacing w:after="40"/><w:ind w:firstLine="%d"/><w:rPr><w:i/></w:rPr>' % first_line)
    return _p(ppr, run_xml(text, i=True))


def p_group_title(text):
    """A reviewer's own grouping line such as 'Minor comments:' (kept verbatim)."""
    return _p('<w:keepNext/><w:spacing w:before="120"/>', run_xml(text, b=True, i=True))


def p_heading2(text, style_id):
    return _p('<w:pStyle w:val="%s"/>' % style_id, run_xml(text))


def p_responses_head(n):
    ppr = '<w:textAlignment w:val="center"/>'
    return _p(ppr, run_xml("Responses to Comment#%s:" % n, b=True, u=True, snap=True))


def p_response_body(text=""):
    ppr = '<w:spacing w:after="40"/><w:ind w:firstLine="420"/><w:textAlignment w:val="center"/>'
    return _p(ppr, rich_runs(text) if text else "")


def p_revision_label(k, location, color=REV_COLOR):
    """`Revision k: (in <location>)`; k=None gives `Revision: (in ...)`."""
    ppr = '<w:keepNext/><w:textAlignment w:val="center"/><w:rPr><w:color w:val="%s"/></w:rPr>' % color
    label = "Revision" if k is None else "Revision %d" % k
    runs = (run_xml(label, b=True, i=True, color=color, snap=True)
            + run_xml(": (in ", color=color, snap=True)
            + run_xml(location, color=color, u=True, snap=True)
            + run_xml(")", color=color, snap=True))
    return _p(ppr, runs)


def p_revision_text(text, color=REV_COLOR):
    """Plain-text revision paragraph (used for LaTeX sources)."""
    ppr = '<w:spacing w:after="40"/><w:ind w:firstLine="420"/><w:rPr><w:color w:val="%s"/></w:rPr>' % color
    return _p(ppr, rich_runs(text, color=color))


# ----------------------------------------------------------------- reading
def para_text(p_el):
    """Visible text of a <w:p> (ignores deleted text and field codes)."""
    out = []
    for node in p_el.iter():
        tag = node.tag
        if tag == W + "t":
            if _inside(node, W + "del"):
                continue
            out.append(node.text or "")
        elif tag == W + "tab":
            out.append("\t")
        elif tag == W + "br":
            out.append("\n")
    return "".join(out)


def _inside(node, tag):
    a = node.getparent()
    while a is not None:
        if a.tag == tag:
            return True
        a = a.getparent()
    return False


def heading2_style_id(doc):
    for name in ("Heading 2", "heading 2"):
        try:
            return doc.styles[name].style_id
        except KeyError:
            pass
    return "Heading2"


def caption_style_id(doc):
    for name in ("Caption", "caption"):
        try:
            return doc.styles[name].style_id
        except KeyError:
            pass
    return None


def style_id_of(p_el):
    ppr = p_el.find(W + "pPr")
    if ppr is None:
        return None
    ps = ppr.find(W + "pStyle")
    return ps.get(W + "val") if ps is not None else None
