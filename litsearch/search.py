"""Run the configured concept-block queries against each source, and print human query strings."""
import itertools
import math
import re

from . import sources as src

ALL = ("openalex", "openalex_ta", "s2", "arxiv", "crossref")


def q(t):
    return f'"{t}"' if re.search(r"[\s\-/]", t) else t


def boolean(blocks, op_or=" OR ", op_and=" AND ", fmt=q):
    return op_and.join("(" + op_or.join(fmt(t) for t in b) + ")" for b in blocks)


def norm(s):
    s = (s or "").lower().replace("-", " ")
    return re.sub(r"\s+", " ", s)


def has(text, term):
    return re.search(r"(?<![a-z0-9])" + re.escape(norm(term)), text) is not None


def matches(r, blocks):
    text = norm(r["title"] + " " + (r["abstract"] or ""))
    return all(any(has(text, t) for t in b) for b in blocks)


def wants(qopt, source):
    allowed = qopt.get("sources")
    if not allowed:
        return True
    base = source.split("_")[0]
    return source in allowed or base in allowed


# ---------------------------------------------------------------- per source
def run_openalex(pj, w, queries, scout):
    n = 50 if scout else int(pj.cfg.get("limits", {}).get("openalex_top", 200))
    for name, qo in queries.items():
        if not wants(qo, "openalex"):
            continue
        qs = boolean(qo["blocks"])
        ws, total = src.openalex_search(qs, per_page=n, from_year=pj.from_year)
        w.add(src.openalex_item(x, "OpenAlex", name) for x in ws)
        w.log("OpenAlex (search)", f"{name}: {qs}", total, f"top {len(ws)} by relevance; from {pj.from_year}")
        print(f"  OpenAlex {name}: total {total}, kept {len(ws)}", flush=True)


def run_openalex_ta(pj, w, queries, scout):
    pages = int(pj.cfg.get("limits", {}).get("openalex_ta_pages", 20))
    for name, qo in queries.items():
        if not wants(qo, "openalex_ta"):
            continue
        qs = boolean(qo["blocks"]).replace(",", " ")
        ws = src.openalex_filter(f"title_and_abstract.search:{qs},from_publication_date:{pj.from_year}-01-01",
                                 200, pages)
        w.add(src.openalex_item(x, "OpenAlex (title/abstract)", name) for x in ws)
        w.log("OpenAlex (title_and_abstract)", f"{name}: {qs}", len(ws),
              f"all retrieved up to {pages * 200}; from {pj.from_year}")
        print(f"  OpenAlex-TA {name}: {len(ws)}", flush=True)


def run_s2(pj, w, queries, scout):
    pages = int(pj.cfg.get("limits", {}).get("s2_bulk_pages", 3))
    for name, qo in queries.items():
        if not wants(qo, "s2"):
            continue
        if scout:  # relevance-ranked search; bulk search is unranked
            qs = " ".join(t for b in qo["blocks"] for t in b[:2])
            data, total = src.s2_search(qs, 50)
            label = "Semantic Scholar (relevance)"
        else:
            qs = boolean(qo["blocks"], " | ", " + ")
            data, total = src.s2_bulk(qs, pj.from_year, pages)
            label = "Semantic Scholar (bulk)"
        w.add(src.s2_item(p, "Semantic Scholar", name) for p in data if p.get("title"))
        w.log(label, f"{name}: {qs}", total, f"{len(data)} retrieved; year {pj.from_year}-")
        print(f"  S2 {name}: total {total}, kept {len(data)}", flush=True)


def run_arxiv(pj, w, queries, scout):
    n = 50 if scout else 200
    for name, qo in queries.items():
        if not wants(qo, "arxiv"):
            continue
        qs = " AND ".join("(" + " OR ".join(f"all:{q(t)}" for t in b) + ")" for b in qo["blocks"])
        items, total = src.arxiv_search(qs, n)
        w.add(src.arxiv_item(i, "arXiv", name) for i in items if i["year"] >= pj.from_year)
        w.log("arXiv", f"{name}: {qs}", total, f"{len(items)} retrieved")
        print(f"  arXiv {name}: total {total}, kept {len(items)}", flush=True)


def crossref_plan(qo, max_calls):
    """Crossref has no Boolean search: run one call per term combination and keep hits whose
    title/abstract contain a term from every combined block. If the full product is too large,
    combine only the first two blocks (or `crossref_blocks = [i, j]`)."""
    blocks = qo["blocks"]
    idx = qo.get("crossref_blocks")
    if idx is None:
        idx = list(range(len(blocks)))
        if math.prod(len(b) for b in blocks) > max_calls:
            idx = idx[:2]
    use = [blocks[i] for i in idx]
    combos = [" ".join(c) for c in itertools.product(*use)]
    if qo.get("crossref_append"):
        combos = [f"{c} {qo['crossref_append']}" for c in combos]
    return combos, use


def run_crossref(pj, w, queries, scout):
    lim = pj.cfg.get("limits", {})
    max_calls = int(lim.get("crossref_max_calls", 150))
    rows = int(lim.get("crossref_rows", 200))
    for name, qo in queries.items():
        if not wants(qo, "crossref"):
            continue
        combos, check = crossref_plan(qo, max_calls)
        raw = kept = 0
        for qs in combos:
            items, total = src.crossref_search(qs, rows, prefix=qo.get("crossref_prefix"), from_year=pj.from_year)
            rs = [src.crossref_item(it, "Crossref", name) for it in items]
            ok = [r for r in rs if matches(r, check)]
            w.add(ok)
            raw += len(rs); kept += len(ok)
            pre = f" [prefix {qo['crossref_prefix']}]" if qo.get("crossref_prefix") else ""
            w.log("Crossref", f"{name}: {qs}{pre}", total,
                  f"top {len(rs)} by relevance; {len(ok)} kept after title/abstract term check")
        print(f"  Crossref {name}: {len(combos)} calls, {raw} raw, {kept} kept", flush=True)


def oversized(pj, queries=None, cap=None):
    """Queries whose total term count (summed over their blocks) exceeds `cap` (default limits.max_terms, 40).
    OpenAlex's search endpoint times out (HTTP 504, retried for many minutes) on ~45-term booleans under load,
    while ~20-term ones return in seconds; `check` passes regardless because it sends a one-term query."""
    cap = cap or int(pj.cfg.get("limits", {}).get("max_terms", 40))
    qs = pj.queries if queries is None else queries
    return cap, {k: sum(len(b) for b in v["blocks"]) for k, v in qs.items()
                 if sum(len(b) for b in v["blocks"]) > cap}


WARN_TERMS = 25


def run(pj, which=None, only=None, scout=False):
    queries = pj.queries
    if only:
        queries = {k: v for k, v in queries.items() if k in only}
    which = which or (["openalex", "s2"] if scout else [s for s in ALL if s != "openalex_ta"])
    _, warn = oversized(pj, queries, WARN_TERMS)
    if warn and any(s.startswith("openalex") for s in which):
        print(f"warning: queries over {WARN_TERMS} terms may time out on OpenAlex (HTTP 504) under load: "
              + ", ".join(f"{k}={n}" for k, n in warn.items()) + ". If they do, split them.", flush=True)
    cap, big = oversized(pj, queries)
    if big and any(s.startswith("openalex") for s in which):
        raise SystemExit("query too large for OpenAlex (it times out with HTTP 504): "
                         + ", ".join(f"{k}={n} terms" for k, n in big.items())
                         + f". Keep each query <= {cap} terms in total: split big blocks into sub-blocks "
                           "(EXa/EXb) and queries into Q1a/Q1b in search.toml, or raise limits.max_terms.")
    step = "scout" if scout else "search"
    for s in which:
        print(f"[{step}] {s}", flush=True)
        try:
            with pj.raw_writer(f"{step}_{s}") as w:
                globals()["run_" + s](pj, w, queries, scout)
        except Exception as e:  # noqa: BLE001 - one failing source must not stop the others
            print(f"  {s} FAILED: {str(e)[:200]}\n  partial results kept in work/raw/{step}_{s}.jsonl.partial; "
                  f"re-run later with --sources {s} (responses so far are cached)", flush=True)


# ---------------------------------------------------------------- source check
def check(pj):
    tests = {
        "openalex": lambda: src.openalex_search('"machine learning"', 1)[1],
        "s2": lambda: src.s2_search("machine learning", 1)[1],
        "arxiv": lambda: src.arxiv_search('all:"machine learning"', 1)[1],
        "crossref": lambda: src.crossref_search("machine learning", 1)[1],
        "opencitations": lambda: len(src.oc_links("10.1038/nature14539", "references")),
        "unpaywall": lambda: (src.unpaywall("10.1038/nature14539") or {}).get("is_oa", "disabled (no mailto)"),
        "core": lambda: len(src.core_search_title("deep learning")) or "disabled (no CORE_API_KEY)",
    }
    from . import http
    http.RETRIES = 2  # fail fast
    with pj.raw_writer("check") as w:
        for name, fn in tests.items():
            try:
                res = fn(); status = "ok"
            except Exception as e:  # noqa: BLE001 - we want to report any failure
                res, status = repr(e)[:200], "FAIL"
            print(f"  {name:14s} {status}  {res}")
            w.log(name, "source check", None, f"{status}: {res}")
            if name == "s2" and status == "FAIL":
                print("    -> s2 is rate-limited (no/pending S2_API_KEY?). Run long steps with "
                      "LITSEARCH_SKIP_SOURCES=s2, or every call waits out minutes of 429s; say so in findings.md.")
    cap, big = oversized(pj, cap=WARN_TERMS)
    if big:
        print(f"  queries over {cap} terms (may time out on OpenAlex; split if they do; "
              f"search refuses >{oversized(pj)[0]}): " + ", ".join(f"{k}={n}" for k, n in big.items()))


# ---------------------------------------------------------------- strings for the human
def human_strings(pj):
    """Print Boolean strings for databases only the human can query (IEEE Xplore, Scopus, WoS, ACM)."""
    out = []
    for name, qo in pj.queries.items():
        b = qo["blocks"]
        ieee = boolean(b, fmt=lambda t: f'"All Metadata":{q(t)}')
        scopus = "TITLE-ABS-KEY(" + boolean(b) + f") AND PUBYEAR > {pj.from_year - 1}"
        wos = "TS=(" + boolean(b) + ")"
        acm = "[[" + "]] AND [[".join(" OR ".join(f"Abstract: {q(t)}" for t in blk) for blk in b) + "]]"
        out.append((name, ieee, scopus, wos, acm))
    lines = [f"# Query strings for the human (from {pj.from_year} onward)", ""]
    for title, k in (("IEEE Xplore (Advanced Search -> Command Search)", 1), ("Scopus (Advanced)", 2),
                     ("Web of Science (Advanced)", 3), ("ACM DL (Advanced, abstract field)", 4)):
        lines += [f"## {title}", "", "```"]
        lines += [f"{o[0]}  {o[k]}" for o in out]
        lines += ["```", ""]
    lines += ["Export as CSV (IEEE, Scopus) or RIS (any) with abstracts, save in `exports/` named by query "
              "(e.g. `exports/ieee_Q1.csv`), then run `litsearch ingest`.", ""]
    text = "\n".join(lines)
    with open(pj.p("out", "human_queries.md"), "w") as f:
        f.write(text)
    print(text)
    # IEEE Command Search caps a query at a limited number of search terms; warn on long ones.
    for name, ieee, *_ in out:
        n = ieee.count('"All Metadata"')
        if n > 25:
            print(f"warning: {name} has {n} terms; IEEE Command Search may reject it. Split the block "
                  f"(e.g. {name}a / {name}b) in search.toml.")
