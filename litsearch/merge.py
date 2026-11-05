"""Deduplicate work/raw/*.jsonl -> work/records.json, out/records.xlsx, out/records.ris.

Dedup order: DOI, then arXiv id, then normalised title (fuzzy >= 95) with year +-1. Two records with the
same title but different DOIs (conference/journal versions) are kept apart and linked. Record ids (R0001)
are stable across re-runs: new records get the next free number.
"""
import glob
import json
import os
import re
import unicodedata
from collections import defaultdict

import openpyxl
from openpyxl.styles import Font
from rapidfuzz import fuzz

REPO_PREFIXES = ("10.5281/", "10.17632/", "10.6084/")  # Zenodo, Mendeley Data, figshare
KEEP = ("abstract", "venue", "year", "type", "doi", "arxiv", "s2id", "openalex", "oa_url", "s2_pdf")


def ntitle(t):
    t = unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def load(pj):
    raws = []
    for p in sorted(glob.glob(pj.p("work", "raw", "*.jsonl"))):
        if os.path.basename(p) == "check.jsonl":
            continue
        raws += [json.loads(l) for l in open(p)]
    return [r for r in raws if r.get("title")]


def merge(raws):
    groups, by_doi, by_arx, by_title = [], {}, {}, defaultdict(list)

    def find(r):
        if r["doi"] and r["doi"] in by_doi:
            return by_doi[r["doi"]]
        if r["arxiv"] and r["arxiv"] in by_arx:
            return by_arx[r["arxiv"]]
        nt = ntitle(r["title"])
        if len(nt) < 12:
            return None
        for gi in by_title.get(nt[:40], []):
            g = groups[gi]
            if fuzz.ratio(nt, g["ntitle"]) >= 95 and (not r["year"] or not g["year"] or abs(r["year"] - g["year"]) <= 1):
                # same title, both with DOIs that differ -> two manifestations: link, don't merge
                if r["doi"] and g["dois"] and r["doi"] not in g["dois"] and not (
                        r["doi"].startswith(REPO_PREFIXES) and all(d.startswith(REPO_PREFIXES) for d in g["dois"])):
                    g.setdefault("_maybe_versions", set()).add(r["doi"])
                    return None
                return gi
        return None

    for r in raws:
        gi = find(r)
        if gi is None:
            gi = len(groups)
            groups.append({"ntitle": ntitle(r["title"]), "year": r["year"], "dois": set(), "arxivs": set(),
                           "hits": [], "best": dict(r)})
            by_title[ntitle(r["title"])[:40]].append(gi)
        g = groups[gi]
        g["hits"].append(r)
        if r["doi"]:
            g["dois"].add(r["doi"]); by_doi[r["doi"]] = gi
        if r["arxiv"]:
            g["arxivs"].add(r["arxiv"]); by_arx[r["arxiv"]] = gi
        b = g["best"]
        for k in KEEP:
            if not b.get(k) and r.get(k):
                b[k] = r[k]
        if len(r.get("authors") or []) > len(b.get("authors") or []):
            b["authors"] = r["authors"]
        if len(r.get("abstract") or "") > len(b.get("abstract") or ""):
            b["abstract"] = r["abstract"]
        if (r.get("cited_by") or 0) > (b.get("cited_by") or 0):
            b["cited_by"] = r["cited_by"]
    return groups


def link_versions(groups, manual):
    key = {}
    for i, g in enumerate(groups):
        for d in g["dois"]:
            key[d] = i
        for a in g["arxivs"]:
            key["arxiv:" + a] = i
    links = defaultdict(set)
    for a, b in manual:
        a, b = a.lower(), b.lower()
        if a in key and b in key and key[a] != key[b]:
            links[key[a]].add(key[b]); links[key[b]].add(key[a])
    for i, g in enumerate(groups):
        for d in g.get("_maybe_versions", ()):
            if d in key and key[d] != i:
                links[i].add(key[d]); links[key[d]].add(i)
    return links


def stable_ids(pj, groups, order):
    prev = pj.load_json("records.json")
    if not prev:
        return {gi: f"R{n + 1:04d}" for n, gi in enumerate(order)}
    by_key = {}
    for r in prev:
        for d in r["doi"].split("; "):
            if d:
                by_key.setdefault("doi:" + d, []).append(r["id"])
        for a in r["arxiv"].split("; "):
            if a:
                by_key.setdefault("arx:" + a, []).append(r["id"])
        by_key.setdefault(f"t:{ntitle(r['title']) or r['title'].lower()}:{r['year']}", []).append(r["id"])
    nxt = max(int(r["id"][1:]) for r in prev) + 1
    rid, used = {}, set()
    for gi in order:
        g = groups[gi]
        keys = ["doi:" + d for d in sorted(g["dois"])] + ["arx:" + a for a in sorted(g["arxivs"])] + \
               [f"t:{g['ntitle'] or g['best']['title'].lower()}:{g['best'].get('year')}"]
        hit = next((i for k in keys for i in by_key.get(k, []) if i not in used), None)
        if hit is None:
            hit = f"R{nxt:04d}"; nxt += 1
        rid[gi] = hit; used.add(hit)
    return rid


def write(pj, groups, links):
    seeds = pj.load_json("seeds.json", [])
    seed_key = {}
    for s in seeds:
        for k in (s.get("doi"), s.get("s2id"), s.get("openalex")):
            if k:
                seed_key[k] = s["seed"]
    order = sorted(range(len(groups)), key=lambda i: (-(groups[i]["best"].get("year") or 0), groups[i]["ntitle"]))
    rid = stable_ids(pj, groups, order)
    rows = []
    for gi in order:
        g = groups[gi]; b = g["best"]
        seed = next((seed_key[k] for k in list(g["dois"]) + [b.get("s2id"), b.get("openalex")] if k in seed_key), "")
        if not seed and any(h["source"] == "seed" for h in g["hits"]):
            seed = next(h["query"][5:] for h in g["hits"] if h["source"] == "seed")
        rows.append({"id": rid[gi], "title": b["title"], "year": b.get("year"),
                     "authors": "; ".join(b.get("authors") or []), "venue": b.get("venue") or "",
                     "type": b.get("type") or "", "doi": "; ".join(sorted(g["dois"])),
                     "arxiv": "; ".join(sorted(g["arxivs"])),
                     "sources": "; ".join(sorted({h["source"] for h in g["hits"]})),
                     "queries": "; ".join(sorted({h["query"] for h in g["hits"]})), "n_hits": len(g["hits"]),
                     "linked_versions": "; ".join(sorted(rid[j] for j in links.get(gi, ()))),
                     "seed": seed, "cited_by": b.get("cited_by") or "",
                     "s2id": b.get("s2id") or "", "openalex": b.get("openalex") or "",
                     "oa_url": b.get("oa_url") or b.get("s2_pdf") or "", "abstract": b.get("abstract") or ""})
    pj.save_json("records.json", rows)

    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "records"
    cols = list(rows[0].keys())
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
    for r in rows:
        ws.append([str(r[c])[:32000] if r[c] is not None else "" for c in cols])
    ws.freeze_panes = "B2"
    for i, w in enumerate((8, 70, 6, 30, 30, 14, 28, 12, 30, 20, 6, 12, 10, 8, 14, 14, 30, 80)):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    wb.save(pj.p("out", "records.xlsx"))

    with open(pj.p("out", "records.ris"), "w") as f:
        for r in rows:
            t = r["type"].lower()
            ty = "JOUR" if "journal" in t or t == "article" else "CONF" if "proceed" in t or "conference" in t \
                else "THES" if "dissert" in t or "thesis" in t else "GEN"
            f.write(f"TY  - {ty}\nID  - {r['id']}\nTI  - {r['title']}\n")
            for a in r["authors"].split("; "):
                if a:
                    f.write(f"AU  - {a}\n")
            if r["year"]:
                f.write(f"PY  - {r['year']}\n")
            if r["venue"]:
                f.write(f"T2  - {r['venue']}\n")
            for d in r["doi"].split("; "):
                if d:
                    f.write(f"DO  - {d}\n")
            if r["arxiv"]:
                f.write(f"UR  - https://arxiv.org/abs/{r['arxiv'].split('; ')[0]}\n")
            if r["abstract"]:
                f.write(f"AB  - {r['abstract']}\n")
            f.write(f"N1  - sources: {r['sources']}; queries: {r['queries']}\nER  - \n\n")
    return rows


def run(pj):
    raws = load(pj)
    if not raws:
        raise SystemExit("no raw records in work/raw/")
    groups = merge(raws)
    links = link_versions(groups, pj.cfg.get("version_links", []))
    rows = write(pj, groups, links)
    print(f"raw {len(raws)} -> deduplicated {len(rows)}; with version links "
          f"{sum(1 for r in rows if r['linked_versions'])}; seeds found {sum(1 for r in rows if r['seed'])}")
