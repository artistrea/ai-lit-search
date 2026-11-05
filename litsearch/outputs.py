"""out/screening.xlsx (screening, extraction, side list, query log), out/fulltext_requests.xlsx, counts."""
import collections
import glob
import json
import os

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill

DEC = {"I": "include", "M": "maybe", "X": "exclude", "S": "exclude (side list)"}
DEFAULT_CODES = {
    "ot": "off-topic",
    "np": "not a research paper (data/code deposit, editorial, spam)",
    "rev": "review/survey without own method and results (used for reference chasing)",
    "lang": "language outside scope",
    "dup": "duplicate of another record",
    "old": "outside the year range",
}
DEFAULT_FIELDS = ["group", "data", "population", "task", "methods", "metrics", "baselines", "findings",
                  "limitations", "access", "relevance", "relevance_why", "notes"]


def codes(pj):
    return {**DEFAULT_CODES, **pj.cfg.get("codes", {})}


def fields(pj):
    return (pj.cfg.get("extraction") or {}).get("fields", DEFAULT_FIELDS)


def sheet(wb, title, cols, rows, widths):
    ws = wb.create_sheet(title)
    ws.append(cols)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="DDDDDD")
    for r in rows:
        ws.append([("" if v is None else str(v)[:32000]) for v in r])
    ws.freeze_panes = "B2"
    for i, w in enumerate(widths):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    ws.auto_filter.ref = ws.dimensions
    return ws


def query_log(pj):
    log = []
    for f in sorted(glob.glob(pj.p("work", "log", "*.jsonl"))):
        log += [json.loads(l) for l in open(f)]
    return log


def build(pj):
    rs = pj.records()
    cd = codes(pj)
    auto = pj.load_json("screen_auto.json", {})
    man = pj.screening()
    extraction = pj.load_json("extraction.json", {})
    fulltext = pj.load_json("fulltext.json", {})
    wb = openpyxl.Workbook(); wb.remove(wb.active)

    rows = []
    for rid in sorted(rs):
        r = rs[rid]
        if rid in man:
            dec, code, note = man[rid]
            group = code if dec in ("I", "M") else ""
            reason = note if dec in ("I", "M", "S") else (cd.get(code, code) + (f" — {note}" if note else ""))
            how = "manual (title/abstract or full text)"
        elif rid in auto:
            dec, reason, group, how = "X", auto[rid][1], "", "rule-based"
        else:
            dec, reason, group, how = "", "not screened (below triage priority)", "", "priority triage"
        rows.append([rid, r["year"], r["title"], r["doi"] or r["arxiv"], DEC.get(dec, dec), group, reason, how,
                     r.get("seed", ""), r["linked_versions"], r["sources"], r["queries"]])
    sheet(wb, "screening", ["id", "year", "title", "doi/arxiv", "decision", "group", "reason", "screened_by", "seed",
                            "linked_versions", "sources", "queries"], rows,
          [8, 6, 70, 28, 14, 12, 60, 18, 12, 14, 30, 30])

    fl = [f for f in fields(pj) if f != "group"]
    rows = []
    for rid in sorted(rs):
        if man.get(rid, ("",))[0] not in ("I", "M"):
            continue
        e = extraction.get(rid, {})
        ft = fulltext.get(rid, {})
        if "access" in fl and not e.get("access"):
            e = {**e, "access": "open full text" if ft.get("got") else "abstract only (pending)"}
        rows.append([rid, rs[rid]["title"], rs[rid]["year"], man[rid][1] + (" (maybe)" if man[rid][0] == "M" else "")]
                    + [e.get(c, "") for c in fl])
    sheet(wb, "extraction", ["id", "title", "year", "group"] + fl, rows, [8, 50, 6, 14] + [22] * len(fl))

    rows = [[rid, rs[rid]["year"], rs[rid]["title"], rs[rid]["doi"] or rs[rid]["arxiv"], man[rid][1], man[rid][2]]
            for rid in sorted(rs) if man.get(rid, ("",))[0] == "S"]
    sheet(wb, "side_list", ["id", "year", "title", "doi/arxiv", "code", "note"], rows, [8, 6, 70, 30, 10, 70])

    log = query_log(pj)
    sheet(wb, "query_log", ["source", "query", "date", "hits", "note"],
          [[q["source"], q["query"], q["date"], q["hits"], q["note"]] for q in log], [24, 90, 12, 10, 60])
    sheet(wb, "codes", ["code", "meaning"], sorted(cd.items()), [10, 90])
    wb.save(pj.p("out", "screening.xlsx"))
    print(f"out/screening.xlsx: {len(rs)} screening rows, {sum(1 for d in man.values() if d[0] in 'IM')} "
          f"extraction rows, {len(log)} log lines")


def requests_sheet(pj, items, limit=10):
    """items: [(rid, why)], most important first. Writes out/fulltext_requests.xlsx (max `limit`)."""
    rs = pj.records()
    ft = pj.load_json("fulltext.json", {})
    man = pj.screening()
    if len(items) > limit:
        print(f"note: {len(items)} requested; keeping the first {limit}")
        items = items[:limit]
    wb = openpyxl.Workbook(); ws = wb.active; ws.title = "requests"
    ws.append(["id", "save as", "title", "year", "doi", "link", "why it matters", "free publisher copy?"])
    for c in ws[1]:
        c.font = Font(bold=True)
    for rid, why in items:
        r = rs[rid]
        doi = (r["doi"] or "").split("; ")[0]
        link = f"https://doi.org/{doi}" if doi else (f"https://arxiv.org/abs/{r['arxiv']}" if r["arxiv"] else "")
        why = why or man.get(rid, ("", "", ""))[2]
        manual = "; ".join((ft.get(rid) or {}).get("publisher_manual", [])[:2])
        ws.append([rid, f"pdfs/{rid}.pdf", r["title"], r["year"], doi, link, why, manual])
    for i, w in enumerate((8, 16, 70, 6, 30, 40, 60, 40)):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i + 1)].width = w
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.alignment = Alignment(wrap_text=True, vertical="top")
    wb.save(pj.p("out", "fulltext_requests.xlsx"))
    print(f"out/fulltext_requests.xlsx: {len(items)} papers")


def stats(pj):
    raw = 0
    by_step = collections.Counter()
    for f in sorted(glob.glob(pj.p("work", "raw", "*.jsonl"))):
        n = sum(1 for _ in open(f))
        raw += n; by_step[os.path.basename(f)[:-6]] = n
    rs = pj.records()
    auto = pj.load_json("screen_auto.json", {})
    man = pj.screening()
    ft = pj.load_json("fulltext.json", {})
    ex = pj.load_json("extraction.json", {})
    print(f"raw records: {raw}  ({', '.join(f'{k} {v}' for k, v in by_step.items())})")
    print(f"after dedup: {len(rs)}; linked versions: {sum(1 for r in rs.values() if r['linked_versions'])}")
    print(f"auto-excluded: {len(auto)}; screened by hand: {len(man)}; "
          f"unscreened: {len(rs) - len(auto) - len([k for k in man if k not in auto])}")
    c = collections.Counter((d, g) for d, g, _ in man.values() if d in "IMS")
    for (d, g), n in sorted(c.items()):
        print(f"  {DEC[d]:20s} {g:14s} {n}")
    pdfs = {os.path.splitext(os.path.basename(p))[0] for p in glob.glob(pj.p("pdfs", "*"))}
    print(f"full texts on disk: {len(pdfs)} (fetched openly: {sum(1 for v in ft.values() if v['got'])}); "
          f"coded in extraction.json: {len(ex)}")
    print(f"query log lines: {len(query_log(pj))}")
