"""Parse a response letter written in the house format (by response-letter-scaffold
or by hand) into its slots.

A *slot* is the space after a "Response to <Editor>’s comments:" heading or a
"Responses to Comment#n:" heading, up to the next structural line. Slot ids:

  E1, E2 ...        general response to editor block k
  E1C3              response to numbered comment 3 of editor block 1
  R2C5              response to Comment#5 of Reviewer # 2  (journal's reviewer number)
"""
import re

from letterfmt import (W, RE_COMMENT, RE_EDITOR_HEAD, RE_EDITOR_RESP, RE_RESPONSES,
                       RE_REVIEWER, RE_REVIEWERS_HEAD, RE_SEP, para_text)


def _runs_all(p, tag):
    runs = [r for r in p.iter(W + "r") if "".join(t.text or "" for t in r.iter(W + "t")).strip()]
    if not runs:
        return False
    for r in runs:
        rpr = r.find(W + "rPr")
        if rpr is None or rpr.find(W + tag) is None:
            return False
        el = rpr.find(W + tag)
        if el.get(W + "val") in ("0", "false"):
            return False
    return True


def is_blue_or_colored(p):
    for r in p.iter(W + "r"):
        rpr = r.find(W + "rPr")
        if rpr is not None and rpr.find(W + "color") is not None:
            v = rpr.find(W + "color").get(W + "val", "").upper()
            if v not in ("", "AUTO", "000000"):
                return True
    return False


def classify(p):
    """Return (kind, data) for a body paragraph; kind None = ordinary content."""
    if p.tag != W + "p":
        return None, None
    t = para_text(p).strip()
    if not t:
        return None, None
    if RE_SEP.match(t):
        return "sep", None
    if RE_REVIEWERS_HEAD.match(t):
        return "reviewers_head", None
    m = RE_REVIEWER.match(t)
    if m:
        return "reviewer", (m.group(1).upper(), int(m.group(2)))
    m = RE_RESPONSES.match(t)
    if m:
        return "responses", int(m.group(1))
    m = RE_COMMENT.match(t)
    if m:
        return "comment", int(m.group(1))
    if not is_blue_or_colored(p):
        m = RE_EDITOR_RESP.match(t)
        if m:
            return "editor_resp", m.group(1)
        m = RE_EDITOR_HEAD.match(t)
        if m and _runs_all(p, "b") and len(t) < 80:
            return "editor_head", m.group(1)
        if t.endswith(":") and len(t) < 80 and _runs_all(p, "b") and _runs_all(p, "i"):
            return "group", t
    return None, None


STRUCT = {"sep", "reviewers_head", "reviewer", "responses", "comment", "editor_resp", "editor_head", "group"}


def parse(doc):
    """Return dict with 'slots' (ordered list) and 'events' (structure for checks)."""
    body = [el for el in doc.element.body if el.tag in (W + "p", W + "tbl")]
    events = []
    for i, el in enumerate(body):
        k, d = classify(el)
        events.append((k, d))

    slots, issues = [], []
    editor_k, reviewer = 0, None
    in_reviewers = False
    cur_comment = None
    comment_text = []
    leading = []
    for i, (k, d) in enumerate(events):
        if k == "editor_head" and not in_reviewers:
            editor_k += 1
            reviewer, cur_comment = None, None
            leading = []
        elif k == "reviewers_head":
            in_reviewers = True
        elif k == "reviewer":
            reviewer = d[1]
            cur_comment = None
            leading = []
        elif k == "comment":
            cur_comment = d
            comment_text = []
        elif k in ("editor_resp", "responses"):
            j = i + 1
            content = []
            while j < len(body) and events[j][0] not in STRUCT:
                content.append(body[j])
                j += 1
            if k == "editor_resp":
                sid = "E%d" % max(editor_k, 1)
                text = list(leading)
                n = None
            else:
                n = d
                owner = ("R%d" % reviewer) if reviewer is not None else "E%d" % max(editor_k, 1)
                sid = "%sC%d" % (owner, n)
                text = list(comment_text)
                if cur_comment is not None and cur_comment != n:
                    issues.append("%s: 'Responses to Comment#%d' follows 'Comment#%d'" % (owner, n, cur_comment))
            filled = any(para_text(c).strip() for c in content if c.tag == W + "p") or any(c.tag == W + "tbl" for c in content)
            slots.append({"id": sid, "n": n, "heading": body[i], "content": content,
                          "filled": filled, "comment": "\n".join(text), "reviewer": reviewer})
        elif k is None:
            t = para_text(body[i]).strip() if body[i].tag == W + "p" else ""
            if t and cur_comment is not None and not slots_after(slots, i, body):
                comment_text.append(t)
            elif t and cur_comment is None:
                leading.append(t)
    return {"body": body, "events": events, "slots": slots, "issues": issues}


def slots_after(slots, i, body):
    """True if paragraph i is already inside the content of the last slot."""
    if not slots:
        return False
    last = slots[-1]
    return any(c is body[i] for c in last["content"])
