#!/usr/bin/env python3
"""paperdl - fetch the full text of papers through channels the user is entitled to.

Channels, in order:
  1. Open access copies (OpenAlex locations, publisher OA pages).
  2. Publisher PDFs over the current network (works for IP-based institutional access
     on campus or over a full-tunnel VPN, for publishers that serve PDFs to scripts).
  3. Official text-and-data-mining APIs (Elsevier, Wiley) when the user has a key/token.
  4. Anything else is marked "needs_browser" and kept in a queue: the user downloads it in
     their own browser (institutional login, CAPTCHAs) and `organize` files it.

It never tries to get around bot checks or paywalls and never uses shadow libraries.
Standard library only; PyMuPDF (fitz) is used when available to check PDFs.

Subcommands:
  get INPUT... --topic T                  one shot: new <date>-<topic> folder, download, report
  assist FOLDER                           open what is left in the user's own browser, file the PDFs
  skip FOLDER DOI... --reason R           papers the user does not want (e.g. not subscribed)
  check                                   network / entitlement check
  resolve INPUT... -o manifest.json       DOIs, titles, .bib/.ris/.txt/.xlsx/.csv files -> manifest
  fetch manifest.json --dest DIR          download, log, queue what is left
  queue list | run | remove DOI | clear | prune   the cross-session queue
  organize --dest DIR                     file PDFs downloaded in a browser
  bib manifest.json -o refs.bib           BibTeX for the manifest
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import html
import json
import os
import random
import re
import shutil
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar
from pathlib import Path

try:
    # line-buffered: progress and "please handle the verification page" lines must reach a log
    # file at once when an agent runs the tool in the background with output redirected
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass

try:  # PyMuPDF, optional
    import pymupdf as fitz
except Exception:  # pragma: no cover
    try:
        import fitz
    except Exception:
        fitz = None

UA = "Mozilla/5.0 (compatible; paper-download/1.0; personal academic use)"
HOME = Path(os.environ.get("PAPERDL_HOME", Path.home() / ".paper-download"))
QUEUE_FILE = HOME / "queue.json"
CONFIG_FILE = HOME / "config.json"
DOI_RE = re.compile(r"10\.\d{4,9}/[^\s\"<>{}]+", re.I)
CHALLENGE_MARKERS = (b"just a moment", b"cf-chl", b"challenge-platform", b"captcha",
                     b"are you a robot", b"verify you are human", b"access denied")
# subscription content used to test IP-based entitlement; entitlement differs per publisher
# and per journal, so several publishers are probed
PROBE_NATURE_DOI = "10.1038/s41560-019-0356-8"   # Nature Energy research article
# IEEE Trans. Power Syst. 2021 subscription article. (The earlier probe, 7725528, is free to read: it
# returned a PDF on a home network on 2026-12-14, so it reported "campus" everywhere.)
PROBE_IEEE_ARNUMBER = "9294070"
PROBE_WILEY_DOI = "10.1002/2050-7038.12124"      # Int. Trans. Electr. Energy Syst. 2019 article
SECRET_KEYS = ("elsevier_api_key", "elsevier_insttoken", "wiley_tdm_token")
PLAIN_KEYS = ("download_root", "browser_channel", "assist_browser", "watch_dirs", "openalex_mailto")
CONFIG_KEYS = SECRET_KEYS + PLAIN_KEYS


# ----------------------------------------------------------------------------- utils
def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def load_json(path: Path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return default


def save_json(path: Path, data) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(str(path) + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def config() -> dict:
    cfg = load_json(CONFIG_FILE, {})
    env = {
        "elsevier_api_key": os.environ.get("ELSEVIER_API_KEY"),
        "elsevier_insttoken": os.environ.get("ELSEVIER_INSTTOKEN"),
        "wiley_tdm_token": os.environ.get("WILEY_TDM_TOKEN"),
        "openalex_mailto": os.environ.get("OPENALEX_MAILTO"),
    }
    cfg.update({k: v for k, v in env.items() if v})
    return cfg


def norm_doi(s: str) -> str:
    s = urllib.parse.unquote(s.strip())
    s = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", s, flags=re.I)
    s = re.sub(r"^doi:\s*", "", s, flags=re.I)
    return s.rstrip(".,;)]}").lower()


def norm_text(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", " ", s.lower()).strip()


def similarity(a: str, b: str) -> float:
    ta, tb = set(norm_text(a).split()), set(norm_text(b).split())
    return len(ta & tb) / max(1, len(ta | tb))


class Http:
    """Polite HTTP client: per-host delay, cookie jar, circuit breaker per host."""

    def __init__(self, delay: float = 5.0):
        self.delay = delay
        self.last: dict[str, float] = {}
        self.blocked: dict[str, str] = {}
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(CookieJar()))

    def get(self, url: str, headers: dict | None = None, limit: int = 80 * 2**20, polite: bool = True):
        host = urllib.parse.urlparse(url).netloc.lower()
        if host in self.blocked:
            raise Blocked(host, self.blocked[host])
        if polite:
            wait = self.last.get(host, 0) + self.delay + random.uniform(0, 1.5) - time.time()
            if wait > 0:
                time.sleep(wait)
        req = urllib.request.Request(url, headers={"User-Agent": UA, **(headers or {})})
        self.last[host] = time.time()
        try:
            with self.opener.open(req, timeout=60) as r:
                return r.status, r.geturl(), r.headers.get("Content-Type", ""), r.read(limit)
        except urllib.error.HTTPError as e:
            body = b""
            try:
                body = e.read(4096)
            except Exception:
                pass
            if e.code == 429 or (e.code in (403, 503) and looks_like_challenge(body)):
                self.blocked[host] = f"HTTP {e.code}" + (" (bot check)" if looks_like_challenge(body) else "")
            return e.code, url, e.headers.get("Content-Type", "") if e.headers else "", body


class Blocked(Exception):
    def __init__(self, host, why):
        super().__init__(f"{host}: {why}")
        self.host, self.why = host, why


def looks_like_challenge(body: bytes) -> bool:
    low = (body or b"")[:20000].lower()
    return any(m in low for m in CHALLENGE_MARKERS)


def pdf_pages(data: bytes) -> int | None:
    if fitz is None:
        return None
    try:
        with fitz.open(stream=data, filetype="pdf") as d:
            return d.page_count
    except Exception:
        return 0


# ----------------------------------------------------------------------------- metadata
def crossref_work(http: Http, doi: str) -> dict | None:
    st, _, _, body = http.get("https://api.crossref.org/works/" + urllib.parse.quote(doi), polite=False)
    if st != 200:
        return None
    return json.loads(body)["message"]


def item_from_crossref(msg: dict, original: str) -> dict:
    authors = msg.get("author") or []
    first = (authors[0].get("family") or authors[0].get("name") or "") if authors else ""
    parts = (msg.get("issued") or {}).get("date-parts") or [[None]]
    year = parts[0][0] if parts and parts[0] else None
    return {
        "doi": msg["DOI"].lower(),
        "title": html.unescape(re.sub(r"<[^>]+>", "", (msg.get("title") or [""])[0])),
        "first_author": first,
        "year": year,
        "journal": (msg.get("container-title") or [""])[0],
        "publisher": msg.get("publisher", ""),
        "type": msg.get("type", ""),
        "input": original,
        "status": "pending",
    }


def crossref_search(http: Http, text: str, rows: int = 3) -> list[dict]:
    q = urllib.parse.urlencode({"query.bibliographic": text[:400], "rows": rows,
                                "select": "DOI,title,author,issued,container-title,publisher,type,score"})
    st, _, _, body = http.get("https://api.crossref.org/works?" + q, polite=False)
    if st != 200:
        return []
    return json.loads(body)["message"]["items"]


LIST_SUFFIXES = (".xlsx", ".xlsm", ".csv", ".tsv")
FILE_SUFFIXES = (".bib", ".ris", ".txt") + LIST_SUFFIXES
TITLE_HEADERS = ("title", "题名", "标题", "篇名", "题目", "论文名")
STATUS_HEADERS = ("status", "状态")
DONE_VALUES = ("已下载", "downloaded", "done", "yes", "y", "ok", "✓", "√")


def xlsx_sheets(path: Path) -> list[tuple[str, list[list[str]]]]:
    """(sheet name, non-empty rows) for every sheet of an .xlsx/.xlsm file (standard library only)."""
    import zipfile
    import xml.etree.ElementTree as ET
    ns = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
          "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
          "p": "http://schemas.openxmlformats.org/package/2006/relationships"}
    t_tag = f"{{{ns['m']}}}t"

    def col(ref: str) -> int:
        n = 0
        for ch in re.match(r"[A-Z]+", ref).group(0):
            n = n * 26 + ord(ch) - 64
        return n - 1

    sheets: list[tuple[str, list[list[str]]]] = []
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", ns):
                shared.append("".join(t.text or "" for t in si.iter(t_tag)))
        rels = {r.get("Id"): r.get("Target") for r in
                ET.fromstring(z.read("xl/_rels/workbook.xml.rels")).findall("p:Relationship", ns)}
        for sheet in ET.fromstring(z.read("xl/workbook.xml")).find("m:sheets", ns).findall("m:sheet", ns):
            target = rels[sheet.get(f"{{{ns['r']}}}id")].lstrip("/")
            target = target if target.startswith("xl/") else "xl/" + target
            rows: list[list[str]] = []
            sheets.append((sheet.get("name", ""), rows))
            for row in ET.fromstring(z.read(target)).iter(f"{{{ns['m']}}}row"):
                cells: dict[int, str] = {}
                for c in row.findall("m:c", ns):
                    v = c.find("m:v", ns)
                    if c.get("t") == "s" and v is not None:
                        val = shared[int(v.text)]
                    elif c.get("t") == "inlineStr":
                        val = "".join(t.text or "" for t in c.iter(t_tag))
                    else:
                        val = v.text if v is not None else ""
                    if val and val.strip():
                        cells[col(c.get("r"))] = val.strip()
                if cells:
                    rows.append([cells.get(i, "") for i in range(max(cells) + 1)])
    return sheets


def pick_sheets(path: Path, sheet: str | None) -> list[list[str]]:
    """The rows to read: the first sheet by default (a workbook often has an 'already have' sheet
    too, which must not be downloaded again: seen 2026-12-14), a named sheet, or 'all'."""
    sheets = xlsx_sheets(path)
    if sheet and sheet.lower() == "all":
        chosen = sheets
    elif sheet:
        chosen = [s for s in sheets if s[0] == sheet]
        if not chosen:
            sys.exit(f"{path.name} has no sheet '{sheet}'; sheets: {', '.join(n for n, _ in sheets)}")
    else:
        chosen = sheets[:1]
    others = [s for s in sheets if s not in chosen]
    if others:
        def ndoi(rows):
            return sum(1 for r in rows if any(DOI_RE.search(c) for c in r))
        print(f"{path.name}: reading sheet(s) {', '.join(repr(n) for n, _ in chosen)}; not read: "
              + ", ".join(f"'{n}' ({ndoi(r)} DOI rows)" for n, r in others)
              + " -- use --sheet NAME or --sheet all to read them")
    return [row for _, rows in chosen for row in rows]


def refs_from_table(rows: list[list[str]], source: str) -> list[str]:
    """A paper list as a table: take the DOI found in any cell of a row, else its title column.
    Rows whose status column says the paper is already downloaded are skipped."""
    title_col = status_col = None
    refs, skipped_done, skipped_blank = [], 0, 0
    for row in rows:
        low = [c.lower() for c in row]
        if title_col is None and any(h in c for c in low for h in TITLE_HEADERS):
            title_col = next(i for i, c in enumerate(low) if any(h in c for h in TITLE_HEADERS))
            status_col = next((i for i, c in enumerate(low) if any(h in c for h in STATUS_HEADERS)), None)
            continue  # the header row itself
        if status_col is not None and status_col < len(row) and row[status_col].strip().lower() in DONE_VALUES:
            skipped_done += 1
            continue
        doi = next((DOI_RE.search(c) for c in row if DOI_RE.search(c)), None)
        if doi:
            refs.append(doi.group(0))
        elif title_col is not None and title_col < len(row) and len(row[title_col]) > 15:
            refs.append(row[title_col])
        elif title_col is not None:
            skipped_blank += 1
    print(f"list {source}: {len(refs)} paper(s)"
          + (f", {skipped_done} already marked downloaded" if skipped_done else "")
          + (f", {skipped_blank} row(s) without DOI or title" if skipped_blank else "")
          + ("" if title_col is not None else " (no title column found: only DOIs were taken)"))
    return refs


def _decodes(raw: bytes, enc: str) -> bool:
    try:
        raw.decode(enc)
        return True
    except UnicodeDecodeError:
        return False


def looks_like_path(a: str) -> bool:
    if DOI_RE.search(a):
        return False
    return Path(a).suffix.lower() in FILE_SUFFIXES or bool(re.match(r"^([A-Za-z]:[\\/]|\\\\|~[\\/]|\.{1,2}[\\/])", a))


def parse_inputs(args: list[str], sheet: str | None = None) -> list[str]:
    """Expand files into reference strings; keep other arguments as given."""
    refs: list[str] = []
    for a in args:
        p = Path(a).expanduser()
        if not p.is_file() and looks_like_path(a):
            # never send a file path to Crossref as if it were a title
            sys.exit(f"input file not found: {a}\n(search for the file by name, or ask the user where it is)")
        if p.is_file() and p.suffix.lower() in (".xlsx", ".xlsm"):
            refs += refs_from_table(pick_sheets(p, sheet), p.name)
        elif p.is_file() and p.suffix.lower() in (".csv", ".tsv"):
            raw = p.read_bytes()
            text = next((raw.decode(enc) for enc in ("utf-8-sig", "gb18030", "latin-1") if _decodes(raw, enc)), "")
            delim = "\t" if p.suffix.lower() == ".tsv" else ","
            refs += refs_from_table([r for r in csv.reader(text.splitlines(), delimiter=delim) if any(r)], p.name)
        elif p.is_file():
            text = p.read_text(encoding="utf-8", errors="ignore")
            if p.suffix.lower() == ".bib":
                for entry in re.split(r"\n\s*@", text):
                    doi = re.search(r"\bdoi\s*=\s*[{\"]([^}\"]+)", entry, re.I)
                    title = re.search(r"\btitle\s*=\s*[{\"](.+?)[}\"]\s*,?\s*\n", entry, re.I | re.S)
                    if doi:
                        refs.append(doi.group(1))
                    elif title:
                        refs.append(re.sub(r"[{}]", "", title.group(1)))
            elif p.suffix.lower() == ".ris":
                for entry in text.split("ER  -"):
                    doi = re.search(r"^DO\s+-\s+(.+)$", entry, re.M)
                    title = re.search(r"^(?:TI|T1)\s+-\s+(.+)$", entry, re.M)
                    if doi:
                        refs.append(doi.group(1))
                    elif title:
                        refs.append(title.group(1))
            else:
                refs += [ln.strip() for ln in text.splitlines() if len(ln.strip()) > 8]
        else:
            refs.append(a)
    return refs


def cmd_resolve(a) -> None:
    uniq, unresolved = resolve_refs(parse_inputs(a.inputs, a.sheet), a.min_sim)
    save_json(Path(a.output), {"created": now(), "items": uniq, "unresolved": unresolved})
    print(f"resolved {len(uniq)} item(s), {len(unresolved)} unresolved -> {a.output}")
    print_resolved(uniq, unresolved)


def print_resolved(uniq: list[dict], unresolved: list[dict]) -> None:
    for it in uniq:
        print(f"  {it['doi']} | {it['first_author']} {it['year']} | {it['title'][:70]}")
    for u in unresolved:
        print(f"  UNRESOLVED: {u['input'][:80]}")
        for c in u["candidates"]:
            print(f"     candidate {c['doi']} (score {c['score']}): {c['title'][:70]}")


def resolve_refs(refs: list[str], min_sim: float = 0.6) -> tuple[list[dict], list[dict]]:
    http = Http(delay=1.0)
    items, unresolved = [], []
    for ref in refs:
        m = DOI_RE.search(ref)
        if m:
            doi = norm_doi(m.group(0))
            msg = crossref_work(http, doi)
            if msg:
                items.append(item_from_crossref(msg, ref))
            else:
                items.append({"doi": doi, "title": "", "first_author": "", "year": None, "journal": "",
                              "publisher": "", "type": "", "input": ref, "status": "pending",
                              "note": "DOI not found in Crossref; will still try"})
            continue
        cands = crossref_search(http, ref)
        best = cands[0] if cands else None
        if best and similarity(ref, (best.get("title") or [""])[0]) >= min_sim:
            items.append(item_from_crossref(best, ref))
        elif best and len(norm_text(ref).split()) > 15 and best.get("score", 0) >= 60:
            # a full reference string: titles are only part of it, rely on the Crossref score
            items.append(item_from_crossref(best, ref))
        else:
            unresolved.append({"input": ref, "candidates": [
                {"doi": c["DOI"], "title": (c.get("title") or [""])[0], "score": round(c.get("score", 0), 1)}
                for c in cands]})
    seen, uniq = set(), []
    for it in items:
        if it["doi"] not in seen:
            seen.add(it["doi"])
            uniq.append(it)
    return uniq, unresolved


# ----------------------------------------------------------------------------- access check
_NETWORK: tuple[str, str] | None = None


def network_hint() -> tuple[str, str]:
    """(IP owner, hint). The hint is "unknown network" unless the IP belongs to a known university
    network; the browser channel treats "unknown" as off campus and asks for one sign-in per publisher."""
    global _NETWORK
    if _NETWORK is None:
        try:
            st, _, _, body = Http(delay=0).get("https://ipinfo.io/json", polite=False)
            org = (json.loads(body) if st == 200 else {}).get("org", "")
        except Exception:
            org = ""
        low = org.lower()
        hint = "unknown network"
        if "leibniz-rechenzentrum" in low or "as12816" in low:
            hint = "Munich Scientific Network (LRZ) - likely TUM campus or TUM VPN"
        elif "cernet" in low or "as4538" in low or "southeast university" in low:
            hint = "CERNET - likely a Chinese university network (e.g., SEU)"
        _NETWORK = (org, hint)
    return _NETWORK


def cmd_check(a) -> None:
    http = Http(delay=0)
    out = {"time": now()}
    org, hint = network_hint()
    out["ip_org"] = org
    out["network_hint"] = hint
    ent: dict[str, bool | None] = {}
    # IEEE: the PDF endpoint returns a PDF only to entitled IP ranges (read first bytes only)
    st, _, _, body = http.get(f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={PROBE_IEEE_ARNUMBER}",
                              {"Accept": "application/pdf"}, limit=8, polite=False)
    # IEEE answers scripts with an empty HTTP 202 both on and off campus (2026-12-14), so only a PDF
    # proves entitlement; anything else is "unknown" (None), never "not entitled"
    ent["ieee"] = True if body.startswith(b"%PDF") else None
    if st == 202 and not body.strip():
        out["ieee_note"] = ("IEEE answered the script with an empty HTTP 202, which tells nothing about access; "
                            "the browser window still works")
    # Springer Nature: a Nature Energy research article page
    st, _, _, body = http.get("https://www.nature.com/articles/" + PROBE_NATURE_DOI.split("/", 1)[1], polite=False)
    page = body.decode("utf-8", "ignore")
    sn = None
    if st == 200:
        if 'data-test="download-pdf"' in page or "Access provided by" in page:
            sn = True
        elif "Access through your institution" in page or "Buy this article" in page:
            sn = False
    ent["springer_nature_nature_energy"] = sn
    cfg = config()
    if cfg.get("elsevier_api_key"):
        h = {"X-ELS-APIKey": cfg["elsevier_api_key"], "Accept": "application/json"}
        if cfg.get("elsevier_insttoken"):
            h["X-ELS-Insttoken"] = cfg["elsevier_insttoken"]
        st, _, _, body = http.get("https://api.elsevier.com/content/article/entitlement/doi/10.1016/j.apenergy.2020.115285", h, polite=False)
        try:
            ent_els = json.loads(body)["entitlement-response"]["document-entitlement"]["entitled"]
        except Exception:
            ent_els = None
        ent["elsevier_api"] = ent_els
    if cfg.get("wiley_tdm_token"):
        st, _, _, body = http.get("https://api.wiley.com/onlinelibrary/tdm/v1/articles/" + urllib.parse.quote(PROBE_WILEY_DOI, safe=""),
                                  {"Wiley-TDM-Client-Token": cfg["wiley_tdm_token"]}, limit=8, polite=False)
        ent["wiley_tdm"] = body.startswith(b"%PDF") if st == 200 else False
    out["entitled"] = ent
    if any(v for v in ent.values()):
        out["mode"] = "campus"
    elif hint != "unknown network":
        out["mode"] = "campus-network (no probe entitled: check the specific journals)"
    else:
        out["mode"] = ("off-campus: subscription papers need the institutional login in the browser window "
                       "(or a full-tunnel VPN)")
    print(json.dumps(out, ensure_ascii=False, indent=1))


# ----------------------------------------------------------------------------- download
def try_pdf(http: Http, url: str, headers: dict | None = None, min_pages: int = 2) -> tuple[bytes | None, str]:
    try:
        st, final, ctype, body = http.get(url, {"Accept": "application/pdf,*/*;q=0.5", **(headers or {})})
    except Blocked as b:
        return None, f"skipped: {b}"
    if body.startswith(b"%PDF"):
        if len(body) < 10_000:
            return None, "PDF too small"
        n = pdf_pages(body)
        if n is not None and n < min_pages:
            return None, f"PDF has {n} page(s): likely a preview"
        return body, f"ok ({len(body)//1024} KB{', %d pages' % n if n else ''})"
    if looks_like_challenge(body) or (st == 202 and not body.strip()):
        # IEEE answers a script it distrusts with an empty HTTP 202 (seen 2026-12-14)
        return None, f"bot check at {urllib.parse.urlparse(url).netloc} (HTTP {st})"
    return None, f"no PDF (HTTP {st}, {ctype.split(';')[0] or 'no type'})"


def openalex_pdf_urls(http: Http, doi: str, mailto: str | None) -> list[str]:
    url = "https://api.openalex.org/works/doi:" + doi + (f"?mailto={urllib.parse.quote(mailto)}" if mailto else "")
    st, _, _, body = http.get(url, polite=False)
    if st != 200:
        return []
    w = json.loads(body)
    locs = [w.get("best_oa_location") or {}] + (w.get("oa_locations") or [])
    urls = []
    for loc in locs:
        u = (loc or {}).get("pdf_url")
        if u and u not in urls:
            urls.append(u)
    return urls


def citation_pdf_url(http: Http, doi: str) -> tuple[str | None, str]:
    try:
        st, final, ctype, body = http.get("https://doi.org/" + doi, {"Accept": "text/html"})
    except Blocked as b:
        return None, f"skipped: {b}"
    if looks_like_challenge(body):
        return None, f"bot check at {urllib.parse.urlparse(final).netloc}"
    page = body.decode("utf-8", "ignore")
    m = (re.search(r'<meta[^>]+name=["\']citation_pdf_url["\'][^>]+content=["\']([^"\']+)', page)
         or re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']citation_pdf_url', page))
    if m:
        return urllib.parse.urljoin(final, html.unescape(m.group(1))), "found citation_pdf_url"
    return None, f"no citation_pdf_url (HTTP {st})"


def doi_target(http: Http, doi: str) -> str:
    """The URL a DOI is registered to, from the doi.org handle API: no request reaches the
    publisher, so its bot checks and rate limits do not matter (IEEE answered scripts with an
    empty HTTP 202 on 2026-12-14, which hid the arnumber)."""
    try:
        st, _, _, body = http.get("https://doi.org/api/handles/" + urllib.parse.quote(doi, safe="/:;()"), polite=False)
        if st == 200:
            for v in json.loads(body).get("values", []):
                if v.get("type") == "URL":
                    return str(v["data"]["value"])
    except Exception:
        pass
    return ""


def ieee_arnumber(http: Http, doi: str) -> str | None:
    """IEEE DOIs are registered to ieeexplore.ieee.org/document/<arnumber>/."""
    m = re.search(r"/document/(\d+)", doi_target(http, doi))
    if m:
        return m.group(1)
    try:
        st, final, ctype, body = http.get("https://doi.org/" + doi, {"Accept": "text/html"}, limit=200_000)
    except Blocked:
        return None
    m = re.search(r"/document/(\d+)", final) or re.search(rb'"arnumber"\s*:\s*"?(\d+)', body or b"")
    if not m:
        return None
    g = m.group(1)
    return g.decode() if isinstance(g, bytes) else g


def springer_paywalled(http: Http, doi: str) -> bool:
    """True when the Springer Nature landing page offers to sell the article (no entitlement)."""
    prefix, _, suffix = doi.partition("/")
    url = f"https://www.nature.com/articles/{suffix}" if prefix == "10.1038" else f"https://link.springer.com/article/{doi}"
    try:
        st, _, _, body = http.get(url, {"Accept": "text/html"}, limit=600_000)
    except Blocked:
        return False
    page = body.decode("utf-8", "ignore")
    return st == 200 and any(k in page for k in ("Buy this article", "Buy article", "Subscribe to this journal")) \
        and 'data-test="download-pdf"' not in page


def publisher_candidates(doi: str) -> list[str]:
    prefix, _, suffix = doi.partition("/")
    if prefix == "10.1038":
        return [f"https://www.nature.com/articles/{suffix}.pdf"]
    if prefix in ("10.1007", "10.1186"):
        return [f"https://link.springer.com/content/pdf/{doi}.pdf"]
    return []


def safe_name(it: dict) -> str:
    def clean(s, n):
        s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
        s = re.sub(r"[^A-Za-z0-9]+", " ", s).strip()
        return "_".join(s.split()[:n])
    stop = {"a", "an", "the", "of", "for", "and", "in", "on", "to", "with", "by", "via", "from"}
    raw = unicodedata.normalize("NFKD", it.get("title", "")).encode("ascii", "ignore").decode()
    words = [w for w in re.sub(r"[^A-Za-z0-9]+", " ", raw).split() if w.lower() not in stop]
    title = clean(" ".join(words), 6) or clean(it["doi"], 6)
    author = clean(it.get("first_author", ""), 1) or "Unknown"
    return f"{author}_{it.get('year') or 'n.d.'}_{title}"[:110] + ".pdf"


def write_pdf(dest: Path, it: dict, data: bytes) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / safe_name(it)
    k = 2
    while path.exists():
        path = dest / (path.stem.rsplit("__", 1)[0] + f"__{k}.pdf")
        k += 1
    path.write_bytes(data)
    return path


def log_row(dest: Path, it: dict) -> None:
    f = dest / "_download_log.csv"
    new = not f.exists()
    dest.mkdir(parents=True, exist_ok=True)
    with f.open("a", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        if new:
            w.writerow(["time", "doi", "status", "source", "file", "title", "note"])
        w.writerow([now(), it["doi"], it["status"], it.get("source", ""), it.get("file", ""),
                    it.get("title", ""), it.get("note", "")])


def local_file(folder: Path, recorded: str) -> Path:
    """Paths are recorded as absolute paths; when the user has moved the job folder (they move
    finished folders into their project folders), find the file by name in the folder as it is now."""
    p = Path(recorded)
    if p.exists():
        return p
    q = Path(folder) / p.name
    return q if q.exists() else p


def already_have(dest: Path, doi: str) -> str | None:
    f = dest / "_download_log.csv"
    if not f.exists():
        return None
    with f.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if row.get("doi") == doi and row.get("status") == "downloaded" and row.get("file") \
                    and local_file(dest, row["file"]).exists():
                return str(local_file(dest, row["file"]))
    return None


def fetch_one(http: Http, it: dict, dest: Path, cfg: dict) -> dict:
    doi = it["doi"]
    tried = []
    have = already_have(dest, doi)
    if have:
        it.update(status="downloaded", source="existing", file=have, note="already in folder")
        return it

    def done(data, source, note):
        p = write_pdf(dest, it, data)
        it.update(status="downloaded", source=source, file=str(p), note=note)
        return it

    # 1. open access copies
    for url in openalex_pdf_urls(http, doi, cfg.get("openalex_mailto")):
        data, note = try_pdf(http, url)
        tried.append(f"OA {urllib.parse.urlparse(url).netloc}: {note}")
        if data:
            return done(data, "open_access", url)
    # 2. publisher PDF over the current network
    for url in publisher_candidates(doi):
        data, note = try_pdf(http, url)
        tried.append(f"publisher: {note}")
        if data:
            return done(data, "publisher", url)
    if publisher_candidates(doi) and springer_paywalled(http, doi):
        it.update(status="not_subscribed", source="", file="", landing=f"https://doi.org/{doi}",
                  note="this network's institution does not subscribe to this journal (publisher page shows a paywall); "
                       "try the other institution's network/VPN or interlibrary loan | " + " | ".join(tried)[:400])
        return it
    prefix = doi.split("/", 1)[0]
    # 2b. IEEE Xplore: the PDF endpoint serves entitled (campus / VPN) IP ranges
    if prefix == "10.1109":
        arn = ieee_arnumber(http, doi)
        if arn:
            data, note = try_pdf(http, f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={arn}", min_pages=1)
            tried.append(f"IEEE getPDF: {note}")
            if data:
                return done(data, "ieee", f"IEEE Xplore arnumber {arn}")
        else:
            tried.append("IEEE: arnumber not found")
    # 3. official TDM APIs
    if prefix == "10.1016" and cfg.get("elsevier_api_key"):
        h = {"X-ELS-APIKey": cfg["elsevier_api_key"]}
        if cfg.get("elsevier_insttoken"):
            h["X-ELS-Insttoken"] = cfg["elsevier_insttoken"]
        data, note = try_pdf(http, f"https://api.elsevier.com/content/article/doi/{doi}?httpAccept=application/pdf", h)
        tried.append(f"Elsevier API: {note}")
        if data:
            return done(data, "elsevier_api", "Elsevier Article Retrieval API")
    if prefix in ("10.1002", "10.1111", "10.1049") and cfg.get("wiley_tdm_token"):
        data, note = try_pdf(http, "https://api.wiley.com/onlinelibrary/tdm/v1/articles/" + urllib.parse.quote(doi, safe=""),
                             {"Wiley-TDM-Client-Token": cfg["wiley_tdm_token"]})
        tried.append(f"Wiley TDM: {note}")
        if data:
            return done(data, "wiley_tdm", "Wiley TDM API")
    # 4. generic landing page (citation_pdf_url), skipped for hosts known to block scripts
    if prefix == "10.1016" and not cfg.get("elsevier_api_key"):
        tried.append("Elsevier website blocks scripts: set an Elsevier API key (paperdl.py config set elsevier_api_key) or use the browser")
    if prefix in ("10.1002", "10.1111", "10.1049") and not cfg.get("wiley_tdm_token"):
        tried.append("Wiley website shows a bot check to scripts: set a Wiley TDM token (paperdl.py config set wiley_tdm_token) or use the browser")
    if prefix not in ("10.1016", "10.1109", "10.1002", "10.1111", "10.1049"):
        url, note = citation_pdf_url(http, doi)
        tried.append(f"landing: {note}")
        if url:
            data, note = try_pdf(http, url)
            tried.append(f"citation_pdf_url: {note}")
            if data:
                return done(data, "publisher", url)
    it.update(status="needs_browser", source="", file="", landing=f"https://doi.org/{doi}", note=" | ".join(tried)[:600])
    return it


def queue_add(items: list[dict], dest: Path) -> int:
    q = load_json(QUEUE_FILE, [])
    have = {(x["doi"], x["dest"]) for x in q}
    n = 0
    for it in items:
        key = (it["doi"], str(dest))
        if key in have:
            continue
        q.append({**{k: it.get(k) for k in ("doi", "title", "first_author", "year", "journal", "publisher")},
                  "dest": str(dest), "landing": it.get("landing") or f"https://doi.org/{it['doi']}",
                  "added": now(), "last_note": it.get("note", "")})
        n += 1
    save_json(QUEUE_FILE, q)
    return n


def run_fetch(items: list[dict], dest: Path, a) -> list[dict]:
    http = Http(delay=a.delay)
    cfg = config()
    todo = [it for it in items if it.get("status") != "downloaded"][: a.max]
    print(f"fetching {len(todo)} item(s) into {dest} (delay {a.delay}s per host)")
    for i, it in enumerate(todo, 1):
        try:
            fetch_one(http, it, dest, cfg)
        except Exception as e:  # keep going
            it.update(status="failed", note=f"{type(e).__name__}: {e}"[:300])
        log_row(dest, it)
        mark = {"downloaded": "OK ", "needs_browser": "-> ", "not_subscribed": "NS ", "failed": "ERR"}.get(it["status"], "?  ")
        print(f"[{i}/{len(todo)}] {mark} {it['doi']} | {it['status']} | {it.get('source', '')} | {Path(it.get('file') or '').name}")
    if http.blocked:
        print("hosts paused for this run (bot check / rate limit):", ", ".join(f"{h} ({w})" for h, w in http.blocked.items()))
    return todo


def cmd_fetch(a) -> None:
    man = load_json(Path(a.manifest), None)
    if not man:
        sys.exit(f"manifest not found: {a.manifest}")
    dest = Path(a.dest).expanduser().resolve()
    done = run_fetch(man["items"], dest, a)
    save_json(Path(a.manifest), man)
    left = [it for it in done if it["status"] in ("needs_browser", "not_subscribed", "failed")]
    if left and not a.no_queue:
        n = queue_add(left, dest)
        print(f"queued {n} new item(s) -> {QUEUE_FILE}")
    summary(man["items"])


def summary(items: list[dict]) -> None:
    c: dict[str, int] = {}
    for it in items:
        c[it.get("status", "?")] = c.get(it.get("status", "?"), 0) + 1
    print("summary:", ", ".join(f"{k}={v}" for k, v in sorted(c.items())))
    for it in items:
        if it.get("status") == "needs_browser":
            print(f"  needs browser: {it.get('landing')} | {it.get('title', '')[:60]}")
        elif it.get("status") == "not_subscribed":
            print(f"  not subscribed here: {it.get('landing')} | {it.get('title', '')[:60]}")
        elif it.get("status") == "needs_manual":
            print(f"  needs a click in your browser (assist): https://doi.org/{it['doi']} | {it.get('title', '')[:60]}")


# ----------------------------------------------------------------------------- queue
def cmd_queue(a) -> None:
    q = load_json(QUEUE_FILE, [])
    if a.action == "list":
        print(f"{len(q)} item(s) in {QUEUE_FILE}")
        for x in q:
            print(f"  {x['doi']} | {x.get('first_author')} {x.get('year')} | -> {x['dest']} | added {x['added'][:10]} | {x.get('title', '')[:50]}")
    elif a.action == "remove":
        keep = [x for x in q if x["doi"] != norm_doi(a.doi or "")]
        save_json(QUEUE_FILE, keep)
        print(f"removed {len(q) - len(keep)}")
    elif a.action == "clear":
        save_json(QUEUE_FILE, [])
        print("queue cleared")
    elif a.action == "prune":
        keep = [x for x in q if not already_have(Path(x["dest"]), x["doi"])]
        save_json(QUEUE_FILE, keep)
        print(f"pruned {len(q) - len(keep)} already-downloaded item(s); {len(keep)} left")
    elif a.action == "run":
        q = [x for x in q if not already_have(Path(x["dest"]), x["doi"])]
        remaining = []
        by_dest: dict[str, list[dict]] = {}
        for x in q[: a.max]:
            by_dest.setdefault(x["dest"], []).append({**x, "status": "pending"})
        for d, items in by_dest.items():
            process(items, Path(d), a)
            for it in items:
                if it["status"] != "downloaded":
                    old = next(x for x in q if x["doi"] == it["doi"] and x["dest"] == d)
                    old["last_note"] = it.get("note", "")
                    old["last_try"] = now()
                    remaining.append(old)
        remaining += q[a.max:]
        save_json(QUEUE_FILE, remaining)
        print(f"queue: {len(q) - len(remaining)} downloaded, {len(remaining)} left")


# ----------------------------------------------------------------------------- organize
def pdf_text(path: Path, pages: int = 2) -> str:
    if fitz is None:
        return ""
    try:
        with fitz.open(path) as d:
            return " ".join(d[i].get_text() for i in range(min(pages, d.page_count)))
    except Exception:
        return ""


def match_pdf(p: Path, candidates: list[dict], skip: set, text: str | None = None) -> dict | None:
    """The candidate a PDF belongs to: DOI in its file name or text, else its title in the text."""
    text = pdf_text(p) if text is None else text
    name_l = p.name.lower()
    for x in candidates:
        if x["doi"] in skip:
            continue
        doi = x["doi"]
        suffix = doi.split("/", 1)[1]
        if doi in text.lower() or suffix.replace("/", "_") in name_l or suffix in name_l:
            return x
    if text:
        nt = norm_text(text)
        for x in candidates:
            if x["doi"] in skip or not x.get("title"):
                continue
            if norm_text(x["title"]) and norm_text(x["title"])[:80] in nt:
                return x
    return None


def is_complete_pdf(p: Path) -> bool:
    try:
        return p.read_bytes()[:5] == b"%PDF-"
    except OSError:
        return False  # still being written


def file_matching_pdf(p: Path, pending: list[dict], moved: set, man: dict | None, verbose: bool = False) -> dict | None:
    """Match a browser-downloaded PDF to a pending item (DOI in name/text, else title) and file it."""
    if not is_complete_pdf(p):
        if verbose:
            print(f"  skip (not a PDF): {p.name}")
        return None
    hit = match_pdf(p, pending, moved)
    if hit is None:
        if verbose:
            print(f"  no match: {p.name}")
        return None
    dest = Path(hit["dest"])
    dest.mkdir(parents=True, exist_ok=True)
    target = dest / safe_name(hit)
    if target.exists():
        target = dest / (target.stem + "__browser.pdf")
    shutil.move(str(p), target)
    moved.add(hit["doi"])
    it = {**hit, "status": "downloaded", "source": "browser_manual", "file": str(target), "note": f"from {p.name}"}
    log_row(dest, it)
    if man:
        for m in man["items"]:
            if m["doi"] == hit["doi"]:
                m.update(status="downloaded", source="browser_manual", file=str(target), note=f"from {p.name}")
    print(f"  {p.name} -> {target}")
    return hit


def cmd_organize(a) -> None:
    downloads = Path(a.downloads).expanduser() if a.downloads else Path.home() / "Downloads"
    cutoff = time.time() - a.since * 60
    pdfs = [p for p in downloads.glob("*.pdf") if p.stat().st_mtime >= cutoff]
    q = load_json(QUEUE_FILE, [])
    man = load_json(Path(a.manifest), None) if a.manifest else None
    pending = [x for x in q if (not a.dest or Path(x["dest"]).resolve() == Path(a.dest).expanduser().resolve())]
    if man:
        pending += [{**it, "dest": str(Path(a.dest).expanduser().resolve())} for it in man["items"] if it.get("status") != "downloaded"]
    if not pending:
        print("nothing pending to match (queue/manifest)")
    print(f"{len(pdfs)} recent PDF(s) in {downloads}; {len(pending)} pending item(s)")
    moved: set[str] = set()
    for p in pdfs:
        file_matching_pdf(p, pending, moved, man, verbose=True)
    if moved:
        save_json(QUEUE_FILE, [x for x in q if x["doi"] not in moved])
        if man:
            save_json(Path(a.manifest), man)
            if a.dest:
                write_report(Path(a.dest).expanduser().resolve(), man)
    print(f"filed {len(moved)} PDF(s)")


# ----------------------------------------------------------------------------- browser channel
# Publishers whose sites show a bot check to *automated* browsers: never try to get past it.
# These go to `assist` (the user's own browser) or to the official API when a key is set.
AUTOMATION_BLOCKED = ("10.1016",)  # Elsevier / ScienceDirect
PAGE_CHALLENGE = ("just a moment", "are you a robot", "verify you are human", "captcha", "checking your browser", "请稍候")
PAGE_LOGIN = ("access through your institution", "institutional login", "institutional sign in", "get access",
              "buy article", "buy this article", "purchase pdf", "log in to", "sign in to")


def browser_missing() -> str | None:
    try:
        import playwright.sync_api  # noqa: F401
        return None
    except Exception:
        return "Playwright is not installed: run `pip install playwright` (uses your installed Chrome)"


def prepare_profile(profile: Path) -> None:
    """Make the dedicated browser profile download PDFs instead of opening its viewer."""
    pref = profile / "Default" / "Preferences"
    pref.parent.mkdir(parents=True, exist_ok=True)
    try:
        p = json.loads(pref.read_text(encoding="utf-8"))
    except Exception:
        p = {}
    p.setdefault("plugins", {})["always_open_pdf_externally"] = True
    p.setdefault("download", {})["prompt_for_download"] = False
    pref.write_text(json.dumps(p), encoding="utf-8")


def page_text(page) -> str:
    try:
        return (page.title() + " " + page.inner_text("body", timeout=5000)[:6000]).lower()
    except Exception:
        return ""


def raise_window(page, beep: bool = True) -> str:
    """Put the tool's own browser window in front of the user and beep, so a verification or
    login page is not missed behind other windows (on 2026-12-14 the user could not find the
    window and a 180 s wait ran out). Touches only this tool's window; never clicks in it.
    Returns the window title, for the message to the user."""
    try:
        page.bring_to_front()
    except Exception:
        pass
    try:
        title = page.title() or ""
    except Exception:
        title = ""
    if sys.platform != "win32":
        if beep:
            print("\a", end="", flush=True)
        return title
    try:
        import ctypes
        from ctypes import wintypes
        user32 = ctypes.windll.user32
        found: list[int] = []

        @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
        def each(hwnd, _):
            n = user32.GetWindowTextLengthW(hwnd)
            if n and user32.IsWindowVisible(hwnd):
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                if title and buf.value.startswith(title[:60]):
                    found.append(hwnd)
            return True

        user32.EnumWindows(each, 0)
        for hwnd in found[:1]:
            if user32.IsIconic(hwnd):
                user32.ShowWindow(hwnd, 9)  # SW_RESTORE
            flags = 0x0001 | 0x0002 | 0x0040  # SWP_NOSIZE | SWP_NOMOVE | SWP_SHOWWINDOW
            user32.SetWindowPos(hwnd, -1, 0, 0, 0, 0, flags)  # HWND_TOPMOST: above the other windows
            user32.SetWindowPos(hwnd, -2, 0, 0, 0, 0, flags)  # HWND_NOTOPMOST: then behave normally again
            user32.SetForegroundWindow(hwnd)  # Windows may refuse this; the two calls above still raise it

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [("cbSize", wintypes.UINT), ("hwnd", wintypes.HWND), ("dwFlags", wintypes.DWORD),
                            ("uCount", wintypes.UINT), ("dwTimeout", wintypes.DWORD)]
            fi = FLASHWINFO(ctypes.sizeof(FLASHWINFO), hwnd, 0x3 | 0xC, 0, 0)  # flash until it is focused
            user32.FlashWindowEx(ctypes.byref(fi))
        if beep:
            import winsound
            winsound.MessageBeep(0x30)  # MB_ICONEXCLAMATION
    except Exception:
        pass
    return title


def wait_for_human(page, label: str, limit: float, markers=PAGE_CHALLENGE, message: str = "") -> bool:
    """Wait (polling) until the verification / login page is gone. The user does it; we never do."""
    if not any(m in page_text(page) for m in markers):
        return True
    title = raise_window(page)
    print(f"   [{label}] {message or 'the site shows a verification page'}: please handle it in the browser window "
          f"titled '{title[:70]}' (brought to the front; waiting up to {int(limit)} s)", flush=True)
    t0, last_nudge = time.time(), time.time()
    while time.time() - t0 < limit:
        time.sleep(3)
        if not any(m in page_text(page) for m in markers):
            return True
        if time.time() - last_nudge >= 60:  # remind once a minute
            raise_window(page)
            last_nudge = time.time()
            print(f"   [{label}] still waiting for you in the browser window ({int(limit - (time.time() - t0))} s left)",
                  flush=True)
    return False


def browser_pdf_url(page, it: dict) -> str | None:
    doi = it["doi"]
    prefix, _, suffix = doi.partition("/")
    if prefix in ("10.1002", "10.1111", "10.1049"):
        return f"https://onlinelibrary.wiley.com/doi/pdfdirect/{doi}?download=true"
    if prefix == "10.1109":
        m = re.search(r"/document/(\d+)", page.url)
        arn = m.group(1) if m else ieee_arnumber(Http(delay=0), doi)
        return f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={arn}" if arn else None
    if prefix == "10.1038":
        return f"https://www.nature.com/articles/{suffix}.pdf"
    if prefix in ("10.1007", "10.1186"):
        return f"https://link.springer.com/content/pdf/{doi}.pdf"
    try:
        meta = page.query_selector('meta[name="citation_pdf_url"]')
        if meta and meta.get_attribute("content"):
            return urllib.parse.urljoin(page.url, meta.get_attribute("content"))
    except Exception:
        pass
    return None


def browser_try_download(page, url: str, timeout_ms: int = 45000) -> bytes | None:
    try:
        with page.expect_download(timeout=timeout_ms) as d:
            try:
                page.goto(url, wait_until="commit", timeout=timeout_ms)
            except Exception as e:  # a navigation that turns into a download raises here
                if "Download is starting" not in str(e) and "ERR_ABORTED" not in str(e):
                    raise
        return Path(d.value.path()).read_bytes()
    except Exception:
        return None


def publisher_group(doi: str) -> str:
    """Papers of one group share one institutional sign-in (one publisher website)."""
    prefix = doi.split("/", 1)[0]
    return {"10.1109": "IEEE", "10.1002": "Wiley", "10.1111": "Wiley", "10.1049": "Wiley",
            "10.1007": "Springer Nature", "10.1186": "Springer Nature", "10.1038": "Springer Nature",
            "10.1016": "Elsevier"}.get(prefix, prefix)


LOGIN_HINTS = {"IEEE": "'Institutional Sign In' (top of the page)",
               "Wiley": "'Access through your institution' or 'Institutional Login'",
               "Elsevier": "'Access through your institution'",
               "Springer Nature": "'Log in via an institution' / 'Access through your institution'"}


def group_items(items: list[dict]) -> dict[str, list[dict]]:
    groups: dict[str, list[dict]] = {}
    for it in items:
        groups.setdefault(publisher_group(it["doi"]), []).append(it)
    return groups


def good_pdf(data: bytes | None) -> bool:
    return bool(data) and data.startswith(b"%PDF") and len(data) > 10_000 and (pdf_pages(data) or 2) >= 2


def browser_attempt(page, it: dict, wait_s: float) -> tuple[bytes | None, list[str], str | None, bool]:
    """One try in the tool's window: article page, PDF link, download.
    Returns (pdf bytes or None, notes, pdf url, whether the page asks for a sign-in)."""
    doi, notes, data, url, login = it["doi"], [], None, None, False
    try:
        page.goto("https://doi.org/" + doi, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_timeout(2500)
        if not wait_for_human(page, doi, wait_s):
            notes.append("verification page not cleared")
            return None, notes, None, False
        url = browser_pdf_url(page, it)
        if not url:
            notes.append("no PDF link found on the article page")
            return None, notes, None, any(m in page_text(page) for m in PAGE_LOGIN)
        data = browser_try_download(page, url)
        if data is None and any(m in page_text(page) for m in PAGE_CHALLENGE):
            if wait_for_human(page, doi, wait_s):
                data = browser_try_download(page, url)
        if data is None:
            login = any(m in page_text(page) for m in PAGE_LOGIN)
            notes.append("browser download did not start (no access or blocked)")
    except Exception as e:
        notes.append(f"browser error: {type(e).__name__}: {str(e)[:120]}")
    return data, notes, url, login


def sign_in_once(ctx, page, group: str, url: str, n_more: int, wait_s: float) -> bytes | None:
    """Off campus: the user signs in ONCE for this publisher in the tool's window. A background tab
    retries the PDF every 15 s, so the page the user is signing in on is never navigated away
    (the old loop reloaded it). Returns the PDF once access works, else None."""
    title = raise_window(page)
    print(f"   [{group}] please sign in ONCE in the browser window titled '{title[:60]}': click "
          f"{LOGIN_HINTS.get(group, chr(39) + 'Access through your institution' + chr(39))} and choose your "
          f"institution. After that I download this paper and the other {n_more} {group} paper(s) in the same "
          f"window without asking again (waiting up to {int(wait_s)} s).", flush=True)
    probe = ctx.new_page()
    try:
        page.bring_to_front()  # keep the sign-in page in front, the probe tab stays behind
    except Exception:
        pass
    data, t0, last = None, time.time(), time.time()
    try:
        while time.time() - t0 < wait_s:
            time.sleep(15)
            data = browser_try_download(probe, url, timeout_ms=20000)
            if good_pdf(data):
                print(f"   [{group}] signed in: access works, continuing in the same window", flush=True)
                return data
            data = None
            if time.time() - last >= 60:
                raise_window(page)
                last = time.time()
                print(f"   [{group}] still waiting for the sign-in ({int(wait_s - (time.time() - t0))} s left)", flush=True)
    finally:
        try:
            probe.close()
        except Exception:
            pass
    return None


def run_browser(items: list[dict], dest: Path, a) -> None:
    """Download in a visible, dedicated Chrome window, publisher by publisher. Off campus the user
    signs in once per publisher (the university's single sign-on usually remembers them, so later
    publishers need only a click); the remaining papers then download in that same signed-in window,
    and papers that failed before the sign-in are retried. Bot checks are left to the user."""
    from playwright.sync_api import sync_playwright
    cfg = config()
    profile = HOME / "browser-profile"
    prepare_profile(profile)
    wait_s = getattr(a, "human_wait", 300)
    on_campus = network_hint()[1] != "unknown network"
    groups = group_items(items)
    print(f"opening a separate Chrome window for {len(items)} item(s) (profile {profile}). It is the tool's own "
          f"window; it comes to the front by itself when a page needs you. Network: "
          f"{'campus' if on_campus else 'off campus: you will be asked to sign in once per publisher'}; "
          f"publishers: {', '.join(f'{g} ({len(v)})' for g, v in groups.items())}.")
    done, total = 0, len(items)

    def record(it: dict, data: bytes | None, notes: list[str], label: str) -> None:
        nonlocal done
        if good_pdf(data):
            p = write_pdf(dest, it, data)
            it.update(status="downloaded", source="browser_auto", file=str(p), note="automated browser window")
        else:
            if data:
                notes.append("downloaded file is not a full PDF")
            it.update(status="needs_manual", note=" | ".join(notes)[:400] + " | " + (it.get("note") or "")[:200])
        log_row(dest, it)
        if label != "retry":
            done += 1
        tag = f"browser {done}/{total}" if label != "retry" else "browser retry"
        print(f"[{tag}] {'OK ' if it['status'] == 'downloaded' else '-> '} {it['doi']} | {it['status']}")

    with sync_playwright() as pw:
        try:
            ctx = pw.chromium.launch_persistent_context(str(profile), channel=cfg.get("browser_channel") or "chrome",
                                                        headless=False, accept_downloads=True)
        except Exception:
            ctx = pw.chromium.launch_persistent_context(str(profile), headless=False, accept_downloads=True)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        first = True
        for group, its in groups.items():
            asked = False      # the sign-in is requested at most once per publisher
            signed_in = False  # some paper of this publisher came through after a failure
            failed_before: list[dict] = []
            for k, it in enumerate(its):
                if not first:
                    time.sleep(a.delay + random.uniform(0, 2))
                first = False
                data, notes, url, login = browser_attempt(page, it, wait_s)
                if data is None and not asked and url and (login or not on_campus):
                    asked = True
                    data = sign_in_once(ctx, page, group, url, len(its) - k - 1, wait_s)
                    if data is None:
                        notes.append("no access after the sign-in wait (not signed in, or not subscribed)")
                if good_pdf(data) and failed_before:
                    signed_in = True
                if not good_pdf(data):
                    failed_before.append(it)
                record(it, data, notes, "first")
            # papers that failed before access worked get one more try in the signed-in window
            if signed_in or (asked and any(x.get("status") == "downloaded" for x in its)):
                for it in [x for x in failed_before if x.get("status") != "downloaded"]:
                    time.sleep(a.delay)
                    print(f"   [{group}] retrying after the sign-in: {it['doi']}", flush=True)
                    data, notes, _, _ = browser_attempt(page, it, wait_s)
                    if good_pdf(data):
                        record(it, data, notes, "retry")
                    else:
                        print(f"[browser retry] -> {it['doi']} | still no access")
        ctx.close()


# ----------------------------------------------------------------------------- one-shot command
def slugify(topic: str) -> str:
    s = unicodedata.normalize("NFKD", topic or "").encode("ascii", "ignore").decode().lower()
    s = re.sub(r"[^a-z0-9]+", "-", s).strip("-")
    return s[:60].rstrip("-") or "papers"


def job_folder(root: Path, date: str, topic: str) -> Path:
    base = root / f"{date}-{slugify(topic)}"
    folder, k = base, 2
    while folder.exists() and any(folder.iterdir()):
        folder = Path(f"{base}-{k}")
        k += 1
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def process(items: list[dict], folder: Path, a) -> None:
    """Script channels, then the automated browser for what is left (except publishers that block it)."""
    run_fetch(items, folder, a)
    left = [it for it in items if it.get("status") == "needs_browser"]
    auto = [it for it in left if it["doi"].split("/", 1)[0] not in AUTOMATION_BLOCKED]
    for it in left:
        if it not in auto:
            it.update(status="needs_manual",
                      note="Elsevier blocks automated browsers: run `assist` (you click Download in your own browser) "
                           "or set an Elsevier API key | " + (it.get("note") or "")[:300])
    if auto and getattr(a, "browser", "auto") != "off":
        why = browser_missing()
        if why:
            print("browser channel skipped:", why)
            for it in auto:
                it.update(status="needs_manual", note=why + " | " + (it.get("note") or "")[:300])
        else:
            run_browser(auto, folder, a)
    elif auto:
        for it in auto:
            it["status"] = "needs_manual"


def write_report(folder: Path, man: dict) -> Path:
    items = man["items"]
    rows = []
    for i, it in enumerate(items, 1):
        loc = Path(it["file"]).name if it.get("file") else f"https://doi.org/{it['doi']}"
        rows.append(f"| {i} | {it.get('status')} | {it.get('source', '')} | {loc} | "
                    f"{(it.get('first_author') or '')} {it.get('year') or ''}: {(it.get('title') or '')[:80]} |")
    c: dict[str, int] = {}
    for it in items:
        c[it.get("status", "?")] = c.get(it.get("status", "?"), 0) + 1
    manual = [it for it in items if it.get("status") == "needs_manual"]
    notsub = [it for it in items if it.get("status") == "not_subscribed"]
    lines = [f"# Download report: {man.get('topic', '')}", "",
             f"- Folder: `{folder}`", f"- Created: {man.get('created', '')}",
             "- Summary: " + ", ".join(f"{k} = {v}" for k, v in sorted(c.items())), "",
             "| # | Status | Source | File / link | Paper |", "|---|---|---|---|---|", *rows, ""]
    if man.get("unresolved"):
        lines += ["## Inputs that could not be matched to a DOI (confirm before downloading)", ""]
        for u in man["unresolved"]:
            cands = "; ".join(f"{c['doi']} ({c['title'][:60]})" for c in u["candidates"][:3])
            lines.append(f"- {u['input'][:120]} -> candidates: {cands or 'none'}")
        lines.append("")
    if manual or notsub:
        lines += ["## Next steps", ""]
    if manual:
        lines.append(f"- {len(manual)} paper(s) need a click in your own browser: run "
                     f"`paperdl.py assist \"{folder}\"` (opens the pages, files the PDFs you download).")
    if notsub:
        lines.append(f"- {len(notsub)} paper(s) are not subscribed on this network: try the other institution's "
                     "network/VPN, interlibrary loan, or ask the authors.")
    skipped = [it for it in items if it.get("status") == "skipped"]
    if skipped:
        lines += ["", "## Skipped by the user", ""]
        lines += [f"- {it.get('first_author') or ''} {it.get('year') or ''} (https://doi.org/{it['doi']}): "
                  f"{it.get('note') or ''}" for it in skipped]
    dups = sorted((folder / "_duplicates").glob("*.pdf")) if (folder / "_duplicates").is_dir() else []
    if dups:
        lines += ["", f"Duplicate downloads were moved to `_duplicates/` ({len(dups)} file(s)); they can be deleted."]
    path = folder / "report.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def write_bib(items: list[dict], path: Path) -> int:
    http = Http(delay=1.0)
    out = []
    for it in items:
        st, _, _, body = http.get("https://doi.org/" + it["doi"], {"Accept": "application/x-bibtex"})
        if st == 200 and body.strip().startswith(b"@"):
            out.append(body.decode("utf-8", "ignore").strip())
    path.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    return len(out)


def cmd_get(a) -> None:
    cfg = config()
    root = Path(a.root or cfg.get("download_root") or Path.cwd()).expanduser()
    date = a.date or dt.date.today().isoformat()
    folder = job_folder(root, date, a.topic)
    print(f"job folder: {folder}")
    items, unresolved = resolve_refs(parse_inputs(a.inputs, a.sheet), a.min_sim)
    man = {"created": now(), "topic": a.topic, "folder": str(folder), "items": items, "unresolved": unresolved}
    mpath = folder / "manifest.json"
    save_json(mpath, man)
    print(f"resolved {len(items)} item(s), {len(unresolved)} unresolved")
    print_resolved(items, unresolved)
    if len(items) > a.max:
        print(f"note: only the first {a.max} item(s) are fetched in this run (use --max to change)")
    process(items, folder, a)
    save_json(mpath, man)
    left = [it for it in items if it.get("status") in ("needs_manual", "needs_browser", "not_subscribed", "failed")]
    if left and not a.no_queue:
        print(f"queued {queue_add(left, folder)} item(s) for later -> {QUEUE_FILE}")
    if not a.no_bib and items:
        print(f"references.bib: {write_bib(items, folder / 'references.bib')} entries")
    rep = write_report(folder, man)
    summary(items)
    print(f"report: {rep}")


# ----------------------------------------------------------------------------- assist (user's own browser)
def browser_prefs() -> list[tuple[str, dict]]:
    """Read (never write) the user's own Chrome / Edge default-profile preferences."""
    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    cands = [("Chrome", base / "Google" / "Chrome" / "User Data" / "Default" / "Preferences"),
             ("Edge", base / "Microsoft" / "Edge" / "User Data" / "Default" / "Preferences"),
             ("Chrome", Path.home() / "Library" / "Application Support" / "Google" / "Chrome" / "Default" / "Preferences"),
             ("Chrome", Path.home() / ".config" / "google-chrome" / "Default" / "Preferences")]
    out = []
    for name, p in cands:
        try:
            out.append((name, json.loads(p.read_text(encoding="utf-8"))))
        except Exception:
            pass
    return out


def watch_dirs(folder: Path, extra: str | None) -> list[Path]:
    dirs = [folder, Path.home() / "Downloads", Path.home() / "Desktop", Path.home() / "OneDrive" / "Desktop"]
    for _, pr in browser_prefs():
        d = (pr.get("download") or {}).get("default_directory") or (pr.get("savefile") or {}).get("default_directory")
        if d:
            dirs.append(Path(d))
    for d in filter(None, (extra or "").split(";") + (config().get("watch_dirs") or "").split(";")):
        dirs.append(Path(d).expanduser())
    seen, out = set(), []
    for d in dirs:
        try:
            r = d.resolve()
        except Exception:
            continue
        if r.is_dir() and str(r).lower() not in seen:
            seen.add(str(r).lower())
            out.append(r)
    return out


def one_click_tips() -> list[str]:
    tips = []
    for name, pr in browser_prefs():
        if not (pr.get("plugins") or {}).get("always_open_pdf_externally"):
            fix = ("open chrome://settings/content/pdfDocuments and choose 'Download PDFs'" if name == "Chrome"
                   else "open edge://settings/content/pdfDocuments and turn on 'Always download PDF files'")
            tips.append(f"{name} opens PDFs in a viewer, so saving needs a second click. One-time fix: {fix}.")
        if (pr.get("download") or {}).get("prompt_for_download"):
            tips.append(f"{name} asks where to save each file. One-time fix: in its download settings turn off "
                        "'Ask where to save each file before downloading'.")
    return tips


def assist_url(it: dict, http: Http) -> str:
    """Open the PDF itself when the publisher allows it in a normal browser; else the article page."""
    doi = it["doi"]
    prefix, _, suffix = doi.partition("/")
    if prefix in ("10.1002", "10.1111", "10.1049"):
        return f"https://onlinelibrary.wiley.com/doi/pdfdirect/{doi}?download=true"
    if prefix == "10.1109":
        arn = ieee_arnumber(http, doi)
        if arn:
            return f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={arn}"
    if prefix == "10.1038":
        return f"https://www.nature.com/articles/{suffix}.pdf"
    if prefix in ("10.1007", "10.1186"):
        return f"https://link.springer.com/content/pdf/{doi}.pdf"
    # Elsevier: a PDF link without the per-session token from the article page is refused
    # ("There was a problem providing the content", tested 2026-12-14), so open the article
    # page and let the user click 'View PDF' once.
    return f"https://doi.org/{doi}"


def open_in_browser(url: str) -> str:
    """Open a URL in the browser named by config assist_browser (chrome/edge/firefox), else the default one."""
    import subprocess
    import webbrowser
    want = (config().get("assist_browser") or "").lower()
    pf, pf86 = os.environ.get("ProgramFiles", r"C:\Program Files"), os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")
    local = os.environ.get("LOCALAPPDATA", "")
    paths = {
        "chrome": [rf"{pf}\Google\Chrome\Application\chrome.exe", rf"{pf86}\Google\Chrome\Application\chrome.exe",
                   rf"{local}\Google\Chrome\Application\chrome.exe", "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                   "/usr/bin/google-chrome"],
        "edge": [rf"{pf86}\Microsoft\Edge\Application\msedge.exe", rf"{pf}\Microsoft\Edge\Application\msedge.exe"],
        "firefox": [rf"{pf}\Mozilla Firefox\firefox.exe", rf"{pf86}\Mozilla Firefox\firefox.exe",
                    "/Applications/Firefox.app/Contents/MacOS/firefox", "/usr/bin/firefox"],
    }
    for exe in paths.get(want, []):
        if Path(exe).exists():
            subprocess.Popen([exe, url])
            return want
    webbrowser.open(url)
    return "default browser"


def elsevier_pii(http: Http, doi: str) -> str | None:
    """Elsevier DOIs are registered to linkinghub.elsevier.com/retrieve/pii/<PII>."""
    m = re.search(r"/pii/([A-Z0-9]{10,})", doi_target(http, doi), re.I)
    if m:
        return m.group(1).upper()
    try:
        st, final, ctype, body = http.get("https://doi.org/" + doi, {"Accept": "text/html"}, limit=100_000)
    except Blocked:
        return None
    m = re.search(r"/pii/([A-Z0-9]{10,})", final, re.I) or re.search(rb"/pii/([A-Z0-9]{10,})", body or b"", re.I)
    if not m:
        return None
    g = m.group(1)
    return (g.decode() if isinstance(g, bytes) else g).upper()


def cmd_assist(a) -> None:
    """Open the pending papers in the user's normal browser and file the PDFs they download."""
    import webbrowser
    folder = Path(a.folder).expanduser().resolve()
    mpath = folder / "manifest.json"
    man = load_json(mpath, None)
    if not man:
        sys.exit(f"no manifest.json in {folder}")
    reconcile_with_log(folder, man)  # a run stopped part-way may have left the manifest behind the log
    pending = [{**it, "dest": str(folder)} for it in man["items"] if it.get("status") in ("needs_manual", "needs_browser")]
    if not pending:
        save_json(mpath, man)
        write_report(folder, man)
        print("nothing waiting for a manual download")
        return
    dirs = watch_dirs(folder, a.downloads)
    chosen = (config().get("assist_browser") or "").lower()
    for tip in one_click_tips():
        if not chosen or tip.lower().startswith(chosen):
            print("TIP:", tip)
    if not chosen:
        print("TIP: pages open in your default browser; to use a specific one run "
              "`config set assist_browser chrome` (or edge / firefox).")
    http = Http(delay=1.0)
    start = time.time() - 5
    on_campus = network_hint()[1] != "unknown network"

    def open_items(its: list[dict]) -> None:
        for it in its:
            url = assist_url(it, http)
            used = open_in_browser(url)
            print(f"  opened in {used}: {url}  ({it.get('first_author') or ''} {it.get('year') or ''})", flush=True)
            time.sleep(1.5)

    # Off campus: per publisher, open only the first paper; the user signs in there once, and the
    # other papers of that publisher open after its PDF arrives (already signed in), or after
    # --login-wait seconds. On campus everything opens at once.
    later: dict[str, list[dict]] = {}
    opened_at: dict[str, float] = {}
    for group, its in group_items(pending).items():
        if on_campus or len(its) == 1:
            open_items(its)
            continue
        open_items(its[:1])
        later[group], opened_at[group] = its[1:], time.time()
        print(f"  [{group}] off campus: sign in ONCE in this first {group} tab "
              f"({LOGIN_HINTS.get(group, 'Access through your institution')}), then download it. The other "
              f"{len(its) - 1} {group} paper(s) open after its PDF arrives (or in {int(a.login_wait // 60)} min), "
              f"already signed in.", flush=True)
    print(f"In each tab click 'View PDF' / 'Download PDF' once (PDF links usually download by themselves). "
          f"I file each PDF wherever you save it ({', '.join(str(d) for d in dirs)}); waiting up to {a.minutes} min.")
    if any(it["doi"].startswith("10.1016/") for it in pending):
        # 2026-12-14: three of five ScienceDirect PDF tabs stayed on this page until the user switched to them
        print("TIP (ScienceDirect): after 'View PDF', stay on the new tab until the download starts. A tab showing "
              "'Security verification' / 'Request Verification: In Progress' only passes while it is the tab in "
              "front: switch to it and wait; if it stays stuck, click 'try accessing the content again'.")
    moved: set[str] = set()
    dup_dir = folder / "_duplicates"

    def persist() -> None:
        # after every filed PDF, so that stopping the tool never leaves the queue or report stale
        save_json(mpath, man)
        q = load_json(QUEUE_FILE, [])
        save_json(QUEUE_FILE, [x for x in q if not (x["doi"] in moved and Path(x["dest"]).resolve() == folder)])
        write_report(folder, man)

    deadline = time.time() + a.minutes * 60
    next_reminder = time.time() + 180
    while time.time() < deadline and len(moved) < len(pending):
        known = {local_file(folder, it["file"]).resolve() for it in man["items"] if it.get("file")}
        done_items = [{**it, "dest": str(folder)} for it in man["items"] if it.get("status") == "downloaded"]
        for d in dirs:
            for p in d.glob("*.pdf"):
                try:
                    if p.stat().st_mtime < start or p.resolve() in known or not is_complete_pdf(p):
                        continue
                    if file_matching_pdf(p, pending, moved, man):
                        persist()
                        continue
                    dup = match_pdf(p, done_items, set())
                    if dup:  # the same paper downloaded again (e.g. a verification tab finished late)
                        dup_dir.mkdir(exist_ok=True)
                        target = dup_dir / p.name
                        k = 2
                        while target.exists():
                            target = dup_dir / f"{p.stem}__{k}.pdf"
                            k += 1
                        shutil.move(str(p), target)
                        print(f"  duplicate of {Path(dup['file']).name}: moved {p.name} -> {target}")
                except (FileNotFoundError, PermissionError):
                    pass
        for group in list(later):
            got_first = any(it["doi"] in moved for it in group_items(pending)[group][:1])
            if got_first or time.time() - opened_at[group] > a.login_wait:
                print(f"  [{group}] {'signed in' if got_first else 'sign-in wait over'}: opening the other "
                      f"{len(later[group])} {group} paper(s)", flush=True)
                open_items(later.pop(group))
        if time.time() >= next_reminder and len(moved) < len(pending):
            left = [it for it in pending if it["doi"] not in moved]
            print(f"  still waiting for {len(left)} paper(s): "
                  + "; ".join(f"{it.get('first_author') or ''} {it.get('year') or ''} ({it['doi']})" for it in left))
            next_reminder = time.time() + 180
        time.sleep(3)
    persist()
    left = [it for it in pending if it["doi"] not in moved]
    print(f"filed {len(moved)} of {len(pending)}; report updated: {folder / 'report.md'}")
    for it in left:
        print(f"  not received: {it.get('first_author') or ''} {it.get('year') or ''} | https://doi.org/{it['doi']}"
              " | if it cannot be had here: `skip` it, or try another institution's network")


def reconcile_with_log(folder: Path, man: dict) -> int:
    """Bring manifest.json in line with _download_log.csv (the log is written first, so it is the
    truth when a run was stopped part-way). Returns how many items changed."""
    f = folder / "_download_log.csv"
    if not f.exists():
        return 0
    last: dict[str, dict] = {}
    with f.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            last[row.get("doi", "")] = row
    n = 0
    for it in man["items"]:
        row = last.get(it["doi"])
        # only final outcomes are taken from the log: an older "needs_browser" row must not undo the
        # "needs_manual" that the browser step set later without a log row
        if it.get("file") and not Path(it["file"]).exists() and local_file(folder, it["file"]).exists():
            it["file"] = str(local_file(folder, it["file"]))  # the folder was moved
            n += 1
        if not row or row.get("status") == it.get("status") or row.get("status") not in ("downloaded", "skipped"):
            continue
        if row.get("status") == "downloaded" and not (row.get("file") and local_file(folder, row["file"]).exists()):
            continue
        it.update(status=row["status"], source=row.get("source", ""),
                  file=str(local_file(folder, row["file"])) if row.get("file") else "",
                  note=row.get("note", "") or it.get("note", ""))
        n += 1
    return n


def cmd_report(a) -> None:
    """Re-read a job folder (log + manifest), fix stale entries, prune the queue, rewrite report.md."""
    folder = Path(a.folder).expanduser().resolve()
    mpath = folder / "manifest.json"
    man = load_json(mpath, None)
    if not man:
        sys.exit(f"no manifest.json in {folder}")
    n = reconcile_with_log(folder, man)
    man["folder"] = str(folder)
    save_json(mpath, man)
    q = load_json(QUEUE_FILE, [])
    mine = {it["doi"] for it in man["items"]}
    for x in q:  # the folder was moved: send this folder's queued papers to where it is now
        if x["doi"] in mine and not Path(x["dest"]).exists():
            x["dest"] = str(folder)
    save_json(QUEUE_FILE, [x for x in q if not already_have(Path(x["dest"]), x["doi"])])
    print(f"updated {n} stale item(s); report: {write_report(folder, man)}")
    summary(man["items"])


def cmd_skip(a) -> None:
    """The user does not want these papers (e.g. not subscribed anywhere they can reach):
    mark them 'skipped' in the job folder, drop them from the queue, update the report."""
    folder = Path(a.folder).expanduser().resolve()
    mpath = folder / "manifest.json"
    man = load_json(mpath, None)
    if not man:
        sys.exit(f"no manifest.json in {folder}")
    reconcile_with_log(folder, man)
    dois = {norm_doi(d) for d in a.dois}
    hit = [it for it in man["items"] if it["doi"] in dois and it.get("status") != "downloaded"]
    for it in hit:
        it.update(status="skipped", source="", note=a.reason or "skipped by the user")
        log_row(folder, it)
    save_json(mpath, man)
    q = load_json(QUEUE_FILE, [])
    save_json(QUEUE_FILE, [x for x in q if not (x["doi"] in dois and Path(x["dest"]).resolve() == folder)])
    write_report(folder, man)
    missing = dois - {it["doi"] for it in hit}
    print(f"skipped {len(hit)}" + (f"; not pending in this folder: {', '.join(sorted(missing))}" if missing else ""))


# ----------------------------------------------------------------------------- bibtex
def cmd_bib(a) -> None:
    man = load_json(Path(a.manifest), None)
    n = write_bib(man["items"], Path(a.output))
    print(f"wrote {n} entries -> {a.output}")


# ----------------------------------------------------------------------------- config
def cmd_config(a) -> None:
    """Store API keys locally. Values are typed with hidden input and never printed."""
    cfg = load_json(CONFIG_FILE, {})
    if a.action == "show":
        print(f"config file: {CONFIG_FILE}")
        for k in CONFIG_KEYS:
            src = "env" if os.environ.get(k.upper()) else ("file" if cfg.get(k) else "")
            if k in PLAIN_KEYS and cfg.get(k):
                print(f"  {k}: {cfg[k]}")
            else:
                print(f"  {k}: {'set (' + src + ')' if src else 'not set'}")
        return
    if a.key not in CONFIG_KEYS:
        sys.exit(f"unknown key {a.key}; choose one of {', '.join(CONFIG_KEYS)}")
    if a.action == "unset":
        cfg.pop(a.key, None)
        save_json(CONFIG_FILE, cfg)
        print(f"{a.key} removed")
        return
    if a.key in PLAIN_KEYS:
        if not a.value:
            sys.exit(f"usage: config set {a.key} <value>")
        cfg[a.key] = a.value
        save_json(CONFIG_FILE, cfg)
        print(f"{a.key} = {a.value}")
        return
    if a.value:
        sys.exit("secrets are not taken on the command line; run without a value and paste it at the hidden prompt")
    import getpass
    val = getpass.getpass(f"Paste {a.key} and press Enter (input is hidden): ").strip()
    if not val:
        sys.exit("nothing entered; unchanged")
    cfg[a.key] = val
    save_json(CONFIG_FILE, cfg)
    try:
        os.chmod(CONFIG_FILE, 0o600)
    except Exception:
        pass
    print(f"{a.key} saved to {CONFIG_FILE} ({len(val)} characters)")


# ----------------------------------------------------------------------------- cli
def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("check", help="network and entitlement check")
    p = sub.add_parser("resolve", help="DOIs/titles/files -> manifest")
    p.add_argument("inputs", nargs="+")
    p.add_argument("-o", "--output", default="manifest.json")
    p.add_argument("--min-sim", type=float, default=0.6, help="title similarity needed to accept a Crossref match")
    p.add_argument("--sheet", help="for .xlsx inputs: sheet name, or 'all' (default: the first sheet)")
    for name in ("fetch",):
        p = sub.add_parser(name, help="download a manifest")
        p.add_argument("manifest")
        p.add_argument("--dest", required=True)
        p.add_argument("--max", type=int, default=30)
        p.add_argument("--delay", type=float, default=5.0)
        p.add_argument("--no-queue", action="store_true")
    p = sub.add_parser("queue", help="cross-session queue")
    p.add_argument("action", choices=["list", "run", "remove", "clear", "prune"],
                   help="prune: drop items whose PDF is already in their folder")
    p.add_argument("doi", nargs="?")
    p.add_argument("--max", type=int, default=30)
    p.add_argument("--delay", type=float, default=5.0)
    p.add_argument("--browser", choices=["auto", "off"], default="auto")
    p.add_argument("--human-wait", type=float, default=300)
    p = sub.add_parser("organize", help="file PDFs downloaded in a browser")
    p.add_argument("--dest", help="target folder (also filters queue items)")
    p.add_argument("--downloads", help="browser download folder (default ~/Downloads)")
    p.add_argument("--since", type=float, default=180, help="only PDFs modified in the last N minutes")
    p.add_argument("--manifest")
    p = sub.add_parser("bib", help="BibTeX for a manifest")
    p.add_argument("manifest")
    p.add_argument("-o", "--output", default="references.bib")
    p = sub.add_parser("config", help="settings and API keys (secrets use hidden input)")
    p.add_argument("action", choices=["show", "set", "unset"])
    p.add_argument("key", nargs="?", default="")
    p.add_argument("value", nargs="?", default="", help="only for non-secret keys such as download_root")
    p = sub.add_parser("get", help="ONE-SHOT: new <date>-<topic> folder, resolve, download (script + browser), report")
    p.add_argument("inputs", nargs="+", help="DOIs, titles, reference strings, or .bib/.ris/.txt/.xlsx/.csv files "
                                             "(a table: DOI from any cell, else the title column; rows marked "
                                             "已下载/downloaded in a status column are skipped)")
    p.add_argument("--topic", required=True, help="short English topic, used in the folder name")
    p.add_argument("--root", help="parent folder (default: config download_root, else the current folder)")
    p.add_argument("--date", help="YYYY-MM-DD for the folder name (default: today)")
    p.add_argument("--max", type=int, default=30)
    p.add_argument("--delay", type=float, default=5.0)
    p.add_argument("--browser", choices=["auto", "off"], default="auto")
    p.add_argument("--human-wait", type=float, default=300, help="seconds to wait for you on a login/verification page")
    p.add_argument("--min-sim", type=float, default=0.6)
    p.add_argument("--no-queue", action="store_true")
    p.add_argument("--no-bib", action="store_true")
    p.add_argument("--sheet", help="for .xlsx inputs: sheet name, or 'all' (default: the first sheet)")
    p = sub.add_parser("assist", help="open pending papers in YOUR browser and file the PDFs you download")
    p.add_argument("folder", help="a job folder created by `get`")
    p.add_argument("--downloads", help="extra folders to watch, separated by ';' (Downloads, Desktop, the job "
                                       "folder and the browser's download folder are always watched)")
    p.add_argument("--minutes", type=float, default=15)
    p.add_argument("--login-wait", type=float, default=300,
                   help="off campus: seconds to wait for the first paper of a publisher (the sign-in) before "
                        "opening the rest of that publisher's papers anyway")
    p = sub.add_parser("report", help="re-read a job folder: fix stale manifest entries from the log, prune "
                                      "the queue, rewrite report.md")
    p.add_argument("folder")
    p = sub.add_parser("skip", help="mark papers the user does not want (e.g. not subscribed) as skipped")
    p.add_argument("folder", help="a job folder created by `get`")
    p.add_argument("dois", nargs="+")
    p.add_argument("--reason", default="", help="shown in the report, e.g. 'not subscribed'")
    a = ap.parse_args()
    {"check": cmd_check, "resolve": cmd_resolve, "fetch": cmd_fetch, "queue": cmd_queue,
     "organize": cmd_organize, "bib": cmd_bib, "config": cmd_config, "get": cmd_get,
     "assist": cmd_assist, "skip": cmd_skip, "report": cmd_report}[a.cmd](a)


if __name__ == "__main__":
    main()
