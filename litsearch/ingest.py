"""Ingest human exports from exports/: IEEE Xplore CSV, Scopus CSV, any RIS (WoS, ACM, Zotero...).

File name -> query label: `ieee_Q1a.csv` gives source "IEEE Xplore", query "Q1" if Q1a isn't a configured
query but Q1 is. Anything else uses the stem as-is.
"""
import csv
import datetime
import glob
import os
import re

from . import sources as src

PREFIX = {"ieee": "IEEE Xplore", "scopus": "Scopus", "wos": "Web of Science", "acm": "ACM DL"}


def _label(pj, path):
    stem = os.path.splitext(os.path.basename(path))[0]
    db, _, rest = stem.partition("_")
    source = PREFIX.get(db.lower())
    q = rest if source else stem
    if q not in pj.queries and re.sub(r"[a-z]$", "", q) in pj.queries:
        q = re.sub(r"[a-z]$", "", q)
    return source, q


def _year(s):
    m = re.search(r"(19|20)\d\d", s or "")
    return int(m.group(0)) if m else None


def read_csv(path, source, q):
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    if not rows:
        return [], source or "CSV"
    cols = rows[0].keys()
    out = []
    if "Document Title" in cols:  # IEEE
        source = source or "IEEE Xplore"
        for r in rows:
            out.append(src.rec(source, q, r["Document Title"], _year(r.get("Publication Year")), r.get("DOI"), None,
                               [a.strip() for a in r.get("Authors", "").split(";") if a.strip()],
                               r.get("Publication Title"), r.get("Abstract"), r.get("Document Identifier"),
                               url=r.get("PDF Link")))
    elif "Title" in cols and ("Source title" in cols or "EID" in cols):  # Scopus
        source = source or "Scopus"
        for r in rows:
            au = r.get("Author full names") or r.get("Authors") or ""
            out.append(src.rec(source, q, r["Title"], _year(r.get("Year")), r.get("DOI"), None,
                               [re.sub(r"\s*\(\d+\)$", "", a).strip() for a in au.split(";") if a.strip()],
                               r.get("Source title"), r.get("Abstract"), r.get("Document Type"), url=r.get("Link")))
    else:
        raise SystemExit(f"{path}: unknown CSV layout (columns: {list(cols)[:8]}...). Export RIS instead.")
    return out, source


RIS_MAP = {"TI": "title", "T1": "title", "AU": "authors", "A1": "authors", "PY": "year", "Y1": "year",
           "DA": "year", "DO": "doi", "AB": "abstract", "N2": "abstract", "T2": "venue", "JO": "venue",
           "JF": "venue", "BT": "venue", "TY": "type", "UR": "url"}


def read_ris(path, source, q):
    out, cur = [], {}
    for line in open(path, encoding="utf-8-sig", errors="replace"):
        m = re.match(r"^([A-Z][A-Z0-9])  - ?(.*)$", line.rstrip("\n"))
        if not m:
            continue
        tag, val = m.groups()
        if tag == "ER":
            if cur.get("title"):
                arx = re.search(r"arxiv\.org/abs/([\w.\-/]+?)(v\d+)?$", cur.get("url", ""))
                out.append(src.rec(source or "RIS", q, cur["title"], _year(cur.get("year")), cur.get("doi"),
                                   arx.group(1) if arx else None, cur.get("authors", []), cur.get("venue"),
                                   cur.get("abstract"), cur.get("type"), url=cur.get("url")))
            cur = {}
            continue
        k = RIS_MAP.get(tag)
        if k == "authors":
            cur.setdefault("authors", []).append(val.strip())
        elif k and not cur.get(k):
            cur[k] = val.strip()
    return out, source or "RIS"


def run(pj, paths=None):
    paths = paths or sorted(glob.glob(pj.p("exports", "*.csv")) + glob.glob(pj.p("exports", "*.ris")))
    if not paths:
        print("nothing in exports/"); return
    with pj.raw_writer("ingest") as w:
        for path in paths:
            source, q = _label(pj, path)
            recs, source = (read_ris if path.lower().endswith(".ris") else read_csv)(path, source, q)
            w.add(recs)
            mt = datetime.datetime.fromtimestamp(os.path.getmtime(path)).date().isoformat()
            qtext = ""
            if q in pj.queries:
                from .search import boolean
                qtext = boolean(pj.queries[q]["blocks"])
            w.log(f"{source} (human export)", f"{q}: {qtext}".strip(": "), len(recs),
                  f"{os.path.basename(path)} exported {mt}; records exported (database total not recorded)")
            print(f"  {os.path.basename(path)}: {source} {q}, {len(recs)} records")
