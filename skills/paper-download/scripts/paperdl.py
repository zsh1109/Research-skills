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
  check                                   network / entitlement check
  resolve INPUT... -o manifest.json       DOIs, titles, .bib/.ris/.txt files -> manifest
  fetch manifest.json --dest DIR          download, log, queue what is left
  queue list | run | remove DOI | clear   the cross-session queue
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
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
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
PROBE_IEEE_ARNUMBER = "7725528"                  # IEEE Trans. Power Syst. 2017 article
PROBE_WILEY_DOI = "10.1002/2050-7038.12124"      # Int. Trans. Electr. Energy Syst. 2019 article
CONFIG_KEYS = ("elsevier_api_key", "elsevier_insttoken", "wiley_tdm_token", "openalex_mailto")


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


def parse_inputs(args: list[str]) -> list[str]:
    """Expand files into reference strings; keep other arguments as given."""
    refs: list[str] = []
    for a in args:
        p = Path(a)
        if p.is_file():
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
    http = Http(delay=1.0)
    items, unresolved = [], []
    for ref in parse_inputs(a.inputs):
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
        if best and similarity(ref, (best.get("title") or [""])[0]) >= a.min_sim:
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
    save_json(Path(a.output), {"created": now(), "items": uniq, "unresolved": unresolved})
    print(f"resolved {len(uniq)} item(s), {len(unresolved)} unresolved -> {a.output}")
    for it in uniq:
        print(f"  {it['doi']} | {it['first_author']} {it['year']} | {it['title'][:70]}")
    for u in unresolved:
        print(f"  UNRESOLVED: {u['input'][:80]}")
        for c in u["candidates"]:
            print(f"     candidate {c['doi']} (score {c['score']}): {c['title'][:70]}")


# ----------------------------------------------------------------------------- access check
def cmd_check(a) -> None:
    http = Http(delay=0)
    out = {"time": now()}
    try:
        st, _, _, body = http.get("https://ipinfo.io/json", polite=False)
        info = json.loads(body) if st == 200 else {}
    except Exception:
        info = {}
    org = info.get("org", "")
    out["ip_org"] = org
    hint = "unknown network"
    low = org.lower()
    if "leibniz-rechenzentrum" in low or "as12816" in low:
        hint = "Munich Scientific Network (LRZ) - likely TUM campus or TUM VPN"
    elif "cernet" in low or "as4538" in low or "southeast university" in low:
        hint = "CERNET - likely a Chinese university network (e.g., SEU)"
    out["network_hint"] = hint
    ent: dict[str, bool | None] = {}
    # IEEE: the PDF endpoint returns a PDF only to entitled IP ranges (read first bytes only)
    st, _, _, body = http.get(f"https://ieeexplore.ieee.org/stampPDF/getPDF.jsp?tp=&arnumber={PROBE_IEEE_ARNUMBER}",
                              {"Accept": "application/pdf"}, limit=8, polite=False)
    ent["ieee"] = body.startswith(b"%PDF") if st == 200 else None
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
        out["mode"] = "off-campus"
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
    if looks_like_challenge(body):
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


def ieee_arnumber(http: Http, doi: str) -> str | None:
    """doi.org redirects IEEE DOIs to ieeexplore.ieee.org/document/<arnumber>/."""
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


def already_have(dest: Path, doi: str) -> str | None:
    f = dest / "_download_log.csv"
    if not f.exists():
        return None
    with f.open(encoding="utf-8-sig") as fh:
        for row in csv.DictReader(fh):
            if row.get("doi") == doi and row.get("status") == "downloaded" and row.get("file") and Path(row["file"]).exists():
                return row["file"]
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
    elif a.action == "run":
        remaining = []
        by_dest: dict[str, list[dict]] = {}
        for x in q[: a.max]:
            by_dest.setdefault(x["dest"], []).append({**x, "status": "pending"})
        for d, items in by_dest.items():
            for it in run_fetch(items, Path(d), a):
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
    moved = set()
    for p in pdfs:
        head = p.read_bytes()[:5]
        if head != b"%PDF-":
            print(f"  skip (not a PDF): {p.name}")
            continue
        text = pdf_text(p)
        name_l = p.name.lower()
        hit = None
        for x in pending:
            if x["doi"] in moved:
                continue
            doi = x["doi"]
            suffix = doi.split("/", 1)[1]
            if doi in text.lower() or suffix.replace("/", "_") in name_l or suffix in name_l:
                hit = x
                break
        if hit is None and text:
            nt = norm_text(text)
            for x in pending:
                if x["doi"] in moved or not x.get("title"):
                    continue
                if norm_text(x["title"]) and norm_text(x["title"])[:80] in nt:
                    hit = x
                    break
        if hit is None:
            print(f"  no match: {p.name}")
            continue
        dest = Path(hit["dest"])
        dest.mkdir(parents=True, exist_ok=True)
        target = dest / safe_name(hit)
        if target.exists():
            target = dest / (target.stem + "__browser.pdf")
        shutil.move(str(p), target)
        moved.add(hit["doi"])
        it = {**hit, "status": "downloaded", "source": "browser", "file": str(target), "note": f"from {p.name}"}
        log_row(dest, it)
        if man:
            for m in man["items"]:
                if m["doi"] == hit["doi"]:
                    m.update(status="downloaded", source="browser", file=str(target))
        print(f"  {p.name} -> {target}")
    if moved:
        save_json(QUEUE_FILE, [x for x in q if x["doi"] not in moved])
        if man:
            save_json(Path(a.manifest), man)
    print(f"filed {len(moved)} PDF(s)")


# ----------------------------------------------------------------------------- bibtex
def cmd_bib(a) -> None:
    man = load_json(Path(a.manifest), None)
    http = Http(delay=1.0)
    out = []
    for it in man["items"]:
        st, _, _, body = http.get("https://doi.org/" + it["doi"], {"Accept": "application/x-bibtex"})
        if st == 200 and body.strip().startswith(b"@"):
            out.append(body.decode("utf-8", "ignore").strip())
        else:
            print(f"  no BibTeX for {it['doi']} (HTTP {st})")
    Path(a.output).write_text("\n\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {len(out)} entries -> {a.output}")


# ----------------------------------------------------------------------------- config
def cmd_config(a) -> None:
    """Store API keys locally. Values are typed with hidden input and never printed."""
    cfg = load_json(CONFIG_FILE, {})
    if a.action == "show":
        print(f"config file: {CONFIG_FILE}")
        for k in CONFIG_KEYS:
            src = "env" if os.environ.get(k.upper()) else ("file" if cfg.get(k) else "")
            print(f"  {k}: {'set (' + src + ')' if src else 'not set'}")
        return
    if a.key not in CONFIG_KEYS:
        sys.exit(f"unknown key {a.key}; choose one of {', '.join(CONFIG_KEYS)}")
    if a.action == "unset":
        cfg.pop(a.key, None)
        save_json(CONFIG_FILE, cfg)
        print(f"{a.key} removed")
        return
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
    for name in ("fetch",):
        p = sub.add_parser(name, help="download a manifest")
        p.add_argument("manifest")
        p.add_argument("--dest", required=True)
        p.add_argument("--max", type=int, default=30)
        p.add_argument("--delay", type=float, default=5.0)
        p.add_argument("--no-queue", action="store_true")
    p = sub.add_parser("queue", help="cross-session queue")
    p.add_argument("action", choices=["list", "run", "remove", "clear"])
    p.add_argument("doi", nargs="?")
    p.add_argument("--max", type=int, default=30)
    p.add_argument("--delay", type=float, default=5.0)
    p = sub.add_parser("organize", help="file PDFs downloaded in a browser")
    p.add_argument("--dest", help="target folder (also filters queue items)")
    p.add_argument("--downloads", help="browser download folder (default ~/Downloads)")
    p.add_argument("--since", type=float, default=180, help="only PDFs modified in the last N minutes")
    p.add_argument("--manifest")
    p = sub.add_parser("bib", help="BibTeX for a manifest")
    p.add_argument("manifest")
    p.add_argument("-o", "--output", default="references.bib")
    p = sub.add_parser("config", help="store API keys locally (hidden input)")
    p.add_argument("action", choices=["show", "set", "unset"])
    p.add_argument("key", nargs="?", default="")
    a = ap.parse_args()
    {"check": cmd_check, "resolve": cmd_resolve, "fetch": cmd_fetch, "queue": cmd_queue,
     "organize": cmd_organize, "bib": cmd_bib, "config": cmd_config}[a.cmd](a)


if __name__ == "__main__":
    main()
