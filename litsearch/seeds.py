"""Seeds: resolve the configured ones, or suggest candidates when the user has none.

Seed identifiers in search.toml: a DOI, `arxiv:2003.07037`, `s2:<paperId>`, `openalex:W123`, or
`title:Some exact title` (resolved by title search; check the match it prints).
"""
import collections
import csv
import re

from rapidfuzz import fuzz

from . import sources as src


def _title_lookup(title):
    best = None
    data, _ = src.safe(src.s2_search, title, 5, default=([], 0))
    for p in data:
        r = fuzz.ratio(src.clean(p.get("title")).lower(), title.lower())
        if r >= 90 and (best is None or r > best[0]):
            best = (r, p)
    return best[1] if best else None


def resolve(pj):
    seeds = pj.cfg.get("seeds", [])
    if not seeds:
        print("no seeds in search.toml. Without seeds: `litsearch search --scout` then `litsearch seeds suggest`.")
        return []
    out = []
    with pj.raw_writer("seeds") as w:
        for s in seeds:
            ident = s["ident"].strip()
            kind, _, val = ident.partition(":")
            kind = kind.lower()
            p = wk = None
            if kind == "arxiv":
                p = src.safe(src.s2_paper, f"arXiv:{val}")
                wk = src.safe(src.openalex_work, f"10.48550/arxiv.{val}")
            elif kind == "s2":
                p = src.safe(src.s2_paper, val)
            elif kind == "openalex":
                wk = src.safe(src.openalex_work, val)
            elif kind == "title":
                p = _title_lookup(val)
                if p is None:
                    ws, _ = src.safe(src.openalex_search, f'"{val}"', 5, default=([], 0))
                    wk = next((x for x in ws if fuzz.ratio((x.get("title") or "").lower(), val.lower()) >= 90), None)
            else:  # DOI
                p = src.safe(src.s2_paper, f"DOI:{src.norm_doi(ident)}")
                wk = src.safe(src.openalex_work, ident)
            doi = src.norm_doi(((p or {}).get("externalIds") or {}).get("DOI")) or \
                src.norm_doi((wk or {}).get("doi")) or (src.norm_doi(ident) if kind not in
                                                         ("arxiv", "s2", "openalex", "title") else None)
            if wk is None and doi:
                wk = src.safe(src.openalex_work, doi)
            if p is None and wk is not None and doi:
                p = src.safe(src.s2_paper, f"DOI:{doi}")
            title = (p or {}).get("title") or (wk or {}).get("title")
            print(f"  {s['id']:24s} S2={'y' if p else '-'} OA={'y' if wk else '-'} | {title} "
                  f"({(p or {}).get('year') or (wk or {}).get('publication_year')})")
            if p:
                w.add([src.s2_item(p, "seed", f"seed:{s['id']}")])
            if wk:
                w.add([src.openalex_item(wk, "seed", f"seed:{s['id']}")])
            if not p and not wk:
                w.log("seed", ident, 0, "NOT RESOLVED")
            out.append({"seed": s["id"], "ident": ident, "group": s.get("group", pj.groups[0]),
                        "doi": doi, "s2id": (p or {}).get("paperId"), "openalex": (wk or {}).get("id"),
                        "title": title})
    pj.save_json("seeds.json", out)
    return out


def suggest(pj, top=30, steps=("scout", "search")):
    """Rank candidate seeds from retrieved records:

    - hubs: works most often *referenced* by the retrieved records (co-citation centre of the topic);
      a hub cited by many on-topic hits is usually a key paper even if no query found it;
    - hits: retrieved records found by many queries/sources, weighted by citation count.

    Only records that pass `triage.topic` (if set) count, so off-topic hits don't pollute hubs.
    """
    import glob
    import json
    import math
    import os

    topic = (pj.cfg.get("triage") or {}).get("topic")
    topic_re = re.compile(topic, re.I) if topic else None
    raws = []
    for f in sorted(glob.glob(pj.p("work", "raw", "*.jsonl"))):
        if os.path.basename(f).split("_")[0] in steps:
            raws += [json.loads(l) for l in open(f)]
    if not raws:
        raise SystemExit("no scout/search records yet: run `litsearch search --scout` first")
    if topic_re:
        raws = [r for r in raws if topic_re.search(r["title"] + " " + (r.get("abstract") or ""))]

    by_key = {}
    for r in raws:
        k = r.get("doi") or r.get("openalex") or src.clean(r["title"]).lower()
        e = by_key.setdefault(k, {"r": r, "queries": set(), "sources": set()})
        e["queries"].add(r["query"]); e["sources"].add(r["source"])
        if (r.get("cited_by") or 0) > (e["r"].get("cited_by") or 0):
            e["r"] = {**e["r"], "cited_by": r["cited_by"]}
    refcount = collections.Counter()
    for e in by_key.values():
        for ref in set(e["r"].get("refs") or []):
            refcount[ref] += 1

    hubs = []
    ids = [i for i, n in refcount.most_common(top * 2) if n >= 2]
    for wk in src.openalex_by_ids(ids):
        wid = wk["id"].rsplit("/", 1)[-1]
        yr = wk.get("publication_year")
        # Keep hubs older than from_year: a classic many hits cite is often the closest prior work. Flag it,
        # since only a seed survives the year cut in triage.
        hubs.append({"note": f"before from_year {pj.from_year}" if yr and yr < pj.from_year else "",
                     "kind": "hub", "score": refcount[wid], "in_set_citations": refcount[wid],
                     "cited_by": wk.get("cited_by_count"), "year": wk.get("publication_year"),
                     "ident": src.norm_doi(wk.get("doi")) or f"openalex:{wid}", "title": wk.get("title"),
                     "abstract": (src.oa_abstract(wk.get("abstract_inverted_index")) or "")[:400]})
    hubs.sort(key=lambda h: -h["score"])

    hits = []
    for e in by_key.values():
        r = e["r"]
        score = len(e["queries"]) * len(e["sources"]) * (1 + math.log1p(r.get("cited_by") or 0))
        hits.append({"kind": "hit", "score": round(score, 1), "in_set_citations": refcount.get(
            (r.get("openalex") or "").rsplit("/", 1)[-1], 0), "cited_by": r.get("cited_by"), "year": r.get("year"),
            "ident": r.get("doi") or (f"arxiv:{r['arxiv']}" if r.get("arxiv") else
                                      f"openalex:{(r.get('openalex') or '').rsplit('/', 1)[-1]}"
                                      if r.get("openalex") else f"title:{r['title']}"),
            "title": r["title"], "abstract": (r.get("abstract") or "")[:400],
            "queries": ",".join(sorted(e["queries"]))})
    hits.sort(key=lambda h: -h["score"])

    rows = hubs[:top] + hits[:top]
    path = pj.work("seed_candidates.tsv")
    cols = ["kind", "score", "in_set_citations", "cited_by", "year", "ident", "title", "note", "queries",
            "abstract"]
    with open(path, "w", newline="") as f:
        wr = csv.DictWriter(f, cols, delimiter="\t", extrasaction="ignore")
        wr.writeheader()
        for r in rows:
            wr.writerow({k: (str(v).replace("\t", " ").replace("\n", " ") if v is not None else "")
                         for k, v in r.items()})
    print(f"{len(raws)} on-topic raw records, {len(by_key)} unique; {len(hubs)} hubs, {len(hits)} hits")
    print(f"wrote {path}")
    print("\nTop hubs (referenced by many retrieved records):")
    for h in hubs[:15]:
        old = "  [old]" if h["note"] else ""
        print(f"  {h['score']:4d}x  {h['year']}  {h['ident']:40s} {h['title'][:90] if h['title'] else ''}{old}")
    if any(h["note"] for h in hubs[:15]):
        print(f"  [old] = published before from_year {pj.from_year}: excluded in triage unless added as a seed")
    print("\nTop hits (many queries x sources, well cited):")
    for h in hits[:15]:
        print(f"  {h['score']:6.1f}  {h['year']}  {h['ident'][:40]:40s} {h['title'][:90]}")
    return rows
