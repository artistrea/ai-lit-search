"""Clients for Crossref, OpenAlex, arXiv, Semantic Scholar, OpenCitations, Unpaywall, CORE.

Every client returns plain dicts; `rec()` normalises them to one record shape.
"""
import html
import re
import xml.etree.ElementTree as ET

from . import http
from .http import get


FAILED = []  # (source, what, error) for sources that gave up; reported by the CLI


def safe(fn, *args, default=None, label=""):
    """Call a client; if the source keeps failing (rate limit, outage), record it and return `default`."""
    try:
        return fn(*args)
    except Exception as e:  # noqa: BLE001
        FAILED.append((fn.__name__, label or repr(args)[:80], str(e)[:160]))
        print(f"    FAILED {fn.__name__} {label or args[:1]}: {str(e)[:120]}", flush=True)
        return default


def norm_doi(d):
    if not d:
        return None
    d = d.strip().lower()
    d = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", d)
    d = re.sub(r"^doi:", "", d)
    return d or None


def clean(t):
    if not t:
        return ""
    t = re.sub(r"<[^>]+>", " ", html.unescape(t))
    return re.sub(r"\s+", " ", t).strip()


def rec(source, query, title, year=None, doi=None, arxiv=None, authors=None, venue=None, abstract=None,
        typ=None, s2id=None, openalex=None, url=None, extra=None):
    return {"source": source, "query": query, "title": clean(title), "year": year, "doi": norm_doi(doi),
            "arxiv": arxiv, "authors": authors or [], "venue": clean(venue), "abstract": clean(abstract),
            "type": typ, "s2id": s2id, "openalex": openalex, "url": url, **(extra or {})}


# ---------------- Crossref ----------------
def crossref_item(it, source, query):
    yr = None
    for k in ("published-print", "published-online", "issued", "created"):
        dp = (it.get(k) or {}).get("date-parts")
        if dp and dp[0] and dp[0][0]:
            yr = dp[0][0]; break
    au = [" ".join(x for x in (a.get("given"), a.get("family")) if x) for a in it.get("author", [])]
    return rec(source, query, (it.get("title") or [""])[0], yr, it.get("DOI"), None, au,
               (it.get("container-title") or [""])[0], it.get("abstract"), it.get("type"), url=it.get("URL"))


def crossref_search(q, rows=200, prefix=None, from_year=2000):
    params = {"query.bibliographic": q, "rows": rows, "filter": f"from-pub-date:{from_year}",
              "select": "DOI,title,author,container-title,abstract,type,issued,published-print,"
                        "published-online,created,URL"}
    if http.MAILTO:
        params["mailto"] = http.MAILTO
    if prefix:
        params["filter"] += f",prefix:{prefix}"
    j = get("https://api.crossref.org/works", "crossref", params)
    return j["message"]["items"], j["message"]["total-results"]


# ---------------- OpenAlex ----------------
def _oa_params(p):
    if http.MAILTO:
        p["mailto"] = http.MAILTO
    return p


def oa_abstract(inv):
    if not inv:
        return None
    pos = [(i, w) for w, idx in inv.items() for i in idx]
    return " ".join(w for _, w in sorted(pos))


def openalex_item(w, source, query):
    ids = w.get("ids", {})
    arx = None
    for loc in w.get("locations") or []:
        m = re.search(r"arxiv\.org/abs/([\w.\-/]+?)(v\d+)?$", loc.get("landing_page_url") or "")
        if m:
            arx = m.group(1)
    return rec(source, query, w.get("title") or w.get("display_name"), w.get("publication_year"), ids.get("doi"),
               arx, [a["author"]["display_name"] for a in w.get("authorships", [])],
               ((w.get("primary_location") or {}).get("source") or {}).get("display_name"),
               oa_abstract(w.get("abstract_inverted_index")), w.get("type"), openalex=w.get("id"),
               extra={"oa_url": (w.get("open_access") or {}).get("oa_url"),
                      "cited_by": w.get("cited_by_count"),
                      "refs": [r.rsplit("/", 1)[-1] for r in w.get("referenced_works") or []]})


# Only the fields openalex_item reads: smaller responses, less work for OpenAlex on heavy searches.
OA_SELECT = ("id,title,display_name,publication_year,ids,locations,authorships,primary_location,"
             "abstract_inverted_index,type,open_access,cited_by_count,referenced_works")


def openalex_search(q, per_page=200, from_year=2000, page_size=50):
    """Top `per_page` relevance-ranked hits, fetched in pages of `page_size`: one 200-record page of a long
    boolean query often times out (HTTP 504) on OpenAlex's side, while 50-record pages go through."""
    out, total, page = [], 0, 1
    while len(out) < per_page:
        n = min(page_size, per_page)
        j = get("https://api.openalex.org/works", "openalex",
                _oa_params({"search": q, "per-page": n, "page": page, "select": OA_SELECT,
                            "filter": f"from_publication_date:{from_year}-01-01"}))
        out += j["results"]; total = j["meta"]["count"]
        if len(j["results"]) < n:
            break
        page += 1
    return out[:per_page], total


def openalex_filter(flt, per_page=200, max_pages=10):
    out, cursor = [], "*"
    for _ in range(max_pages):
        j = get("https://api.openalex.org/works", "openalex",
                _oa_params({"filter": flt, "per-page": per_page, "cursor": cursor}))
        out += j["results"]
        cursor = j["meta"].get("next_cursor")
        if not cursor or not j["results"]:
            break
    return out


def openalex_work(id_or_doi):
    k = id_or_doi.replace("https://openalex.org/", "")
    if not re.match(r"^W\d+$", k):
        k = f"doi:{norm_doi(k)}"
    return get(f"https://api.openalex.org/works/{k}", "openalex", _oa_params({}))


def openalex_by_dois(dois):
    dois = [d for d in dois if d]
    res = []
    for i in range(0, len(dois), 50):
        res += openalex_filter("doi:" + "|".join(dois[i:i + 50]), per_page=50, max_pages=1)
    return res


def openalex_by_ids(ids):
    ids = [i.replace("https://openalex.org/", "") for i in ids if i]
    res = []
    for i in range(0, len(ids), 50):
        res += openalex_filter("openalex:" + "|".join(ids[i:i + 50]), per_page=50, max_pages=1)
    return res


# ---------------- arXiv ----------------
NS = {"a": "http://www.w3.org/2005/Atom"}


def arxiv_search(q, max_results=200):
    txt = get("https://export.arxiv.org/api/query", "arxiv",
              {"search_query": q, "max_results": max_results, "start": 0}, as_json=False)
    root = ET.fromstring(txt)
    total = int(root.find("{http://a9.com/-/spec/opensearch/1.1/}totalResults").text)
    items = []
    for e in root.findall("a:entry", NS):
        aid = re.sub(r"v\d+$", "", e.find("a:id", NS).text.rsplit("/abs/", 1)[-1])
        doi_el = e.find("{http://arxiv.org/schemas/atom}doi")
        items.append({"arxiv": aid, "title": e.find("a:title", NS).text,
                      "year": int(e.find("a:published", NS).text[:4]),
                      "abstract": e.find("a:summary", NS).text,
                      "authors": [a.find("a:name", NS).text for a in e.findall("a:author", NS)],
                      "doi": doi_el.text if doi_el is not None else None})
    return items, total


def arxiv_item(i, source, query):
    return rec(source, query, i["title"], i["year"], i["doi"], i["arxiv"], i["authors"], "arXiv",
               i["abstract"], "preprint")


# ---------------- Semantic Scholar ----------------
S2F = "paperId,title,year,externalIds,authors,venue,abstract,publicationTypes,openAccessPdf,citationCount"
S2 = "https://api.semanticscholar.org/graph/v1"


def s2_item(p, source, query):
    ex = p.get("externalIds") or {}
    return rec(source, query, p.get("title"), p.get("year"), ex.get("DOI"), ex.get("ArXiv"),
               [a.get("name") for a in p.get("authors") or []], p.get("venue"), p.get("abstract"),
               ",".join(p.get("publicationTypes") or []), s2id=p.get("paperId"),
               extra={"s2_pdf": (p.get("openAccessPdf") or {}).get("url"), "cited_by": p.get("citationCount")})


def s2_search(q, limit=100):
    j = get(f"{S2}/paper/search", "s2", {"query": q, "limit": limit, "fields": S2F})
    return (j or {}).get("data") or [], (j or {}).get("total", 0)


def s2_bulk(q, from_year=2000, max_pages=1):
    """Bulk search (Boolean: `|` OR, `+` AND, quotes). Up to 1000 per page, continuation tokens."""
    params = {"query": q, "fields": S2F, "year": f"{from_year}-"}
    j = get(f"{S2}/paper/search/bulk", "s2", params) or {}
    data, total = list(j.get("data") or []), j.get("total", 0)
    pages = 1
    while j.get("token") and pages < max_pages:
        j = get(f"{S2}/paper/search/bulk", "s2", {**params, "token": j["token"]}) or {}
        data += j.get("data") or []
        pages += 1
    return data, total


def s2_paper(pid):
    """pid: S2 paperId, 'DOI:10.x/y', 'arXiv:2003.07037'."""
    return get(f"{S2}/paper/{pid}", "s2", {"fields": S2F})


def s2_links(pid, kind):
    """kind = references | citations"""
    out, off = [], 0
    key = "citedPaper" if kind == "references" else "citingPaper"
    while True:
        j = get(f"{S2}/paper/{pid}/{kind}", "s2", {"fields": S2F, "limit": 1000, "offset": off})
        if not j:
            break
        out += [d[key] for d in j.get("data") or [] if d.get(key)]
        if j.get("next") is None:
            break
        off = j["next"]
    return out


# ---------------- OpenCitations ----------------
def oc_links(doi, kind):
    j = get(f"https://api.opencitations.net/index/v2/{kind}/doi:{doi}", "oc") or []
    side = "cited" if kind == "references" else "citing"
    out = []
    for x in j:
        m = re.search(r"doi:(\S+)", x.get(side, ""))
        if m:
            out.append(norm_doi(m.group(1)))
    return out


# ---------------- Unpaywall / CORE ----------------
def unpaywall(doi):
    if not http.MAILTO:
        return None
    return get(f"https://api.unpaywall.org/v2/{doi}", "unpaywall", {"email": http.MAILTO})


def core_search_title(title):
    import os
    if not os.environ.get("CORE_API_KEY"):
        return []
    t = re.sub(r'["\\]', " ", title)
    j = get("https://api.core.ac.uk/v3/search/works", "core", {"q": f'title:"{t}"', "limit": 5}) or {}
    return j.get("results") or []
