"""litsearch: theme-agnostic literature search pipeline. Run `litsearch -h`.

Every command takes -C/--project DIR (default: current directory, which must hold search.toml).
"""
import argparse
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
TEMPLATES = os.path.join(HERE, "..", "templates")


def ids_arg(xs):
    out = []
    for x in xs or []:
        if os.path.exists(x):  # a file of ids, one per line (first token)
            out += [l.split()[0] for l in open(x) if l.strip() and not l.startswith("#")]
        else:
            out += [i for i in x.replace(",", " ").split() if i]
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="litsearch", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("-C", "--project", default=".", help="project directory (holds search.toml)")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("init", help="create a project skeleton (search.toml, protocol.md, folders)")
    p.add_argument("dir")
    sub.add_parser("check", help="test every source API and log the result")
    p = sub.add_parser("search", help="run the configured queries")
    p.add_argument("--sources", help="comma list: openalex,openalex_ta,s2,arxiv,crossref")
    p.add_argument("--queries", help="comma list of query names (default all)")
    p.add_argument("--scout", action="store_true",
                   help="quick relevance-ranked pass (OpenAlex + S2 top 50 per query) to find seeds")
    sub.add_parser("human-queries", help="write out/human_queries.md (IEEE, Scopus, WoS, ACM strings)")
    p = sub.add_parser("seeds", help="resolve configured seeds, or suggest candidates")
    p.add_argument("action", choices=["resolve", "suggest"])
    p.add_argument("--top", type=int, default=30)
    p = sub.add_parser("snowball", help="references + citations of seeds (default) or given records")
    p.add_argument("--step", default="r1", help="label, e.g. r1 (seeds), r2 (new core papers)")
    p.add_argument("--ids", nargs="*", help="record ids or a file of ids")
    p.add_argument("--from-screening", help="decisions to take from screening.txt, e.g. I or IM")
    p.add_argument("--groups", help="comma list of groups (with --from-screening)")
    p = sub.add_parser("ingest", help="read human exports in exports/ (IEEE/Scopus CSV, RIS)")
    p.add_argument("files", nargs="*")
    sub.add_parser("merge", help="deduplicate raw records -> records.json/.xlsx/.ris")
    p = sub.add_parser("triage", help="rule-based exclusion + priority-sorted work/to_screen.tsv")
    p.add_argument("--include-screened", action="store_true")
    p.add_argument("--min-score", type=float)
    p = sub.add_parser("terms", help="phrases over-represented in seeds/included records (block ideas)")
    p.add_argument("ids", nargs="*")
    p.add_argument("--decision", default="I")
    p = sub.add_parser("show", help="print records (title, year, ids, abstract)")
    p.add_argument("ids", nargs="+")
    p = sub.add_parser("fulltext", help="fetch legal OA full texts into pdfs/")
    p.add_argument("ids", nargs="*")
    p.add_argument("--decision", help="take ids from screening.txt with these decisions, e.g. I or IM")
    p.add_argument("--no-s2", action="store_true", help="skip Semantic Scholar (slow without a key)")
    p = sub.add_parser("request", help="write out/fulltext_requests.xlsx for the human (max 10)")
    p.add_argument("ids", nargs="+", help="ids, most important first; `R0012=why it matters` allowed")
    sub.add_parser("build", help="write out/screening.xlsx")
    sub.add_parser("stats", help="counts for findings.md")

    a = ap.parse_args(argv)

    if a.cmd == "init":
        d = os.path.abspath(a.dir)
        os.makedirs(d, exist_ok=True)
        for name in ("search.toml", "protocol.md"):
            dst = os.path.join(d, name)
            if os.path.exists(dst):
                print(f"exists, left alone: {dst}")
            else:
                shutil.copy(os.path.join(TEMPLATES, name), dst)
                print(f"created {dst}")
        for sd in ("exports", "pdfs", "out", "work"):
            os.makedirs(os.path.join(d, sd), exist_ok=True)
        gi = os.path.join(d, ".gitignore")
        if not os.path.exists(gi):
            open(gi, "w").write("pdfs/\nwork/text/\n*.partial\n")
        return

    from .project import Project
    pj = Project(a.project)

    if a.cmd == "check":
        from . import search; search.check(pj)
    elif a.cmd == "search":
        from . import search
        search.run(pj, a.sources.split(",") if a.sources else None,
                   a.queries.split(",") if a.queries else None, a.scout)
    elif a.cmd == "human-queries":
        from . import search; search.human_strings(pj)
    elif a.cmd == "seeds":
        from . import seeds
        seeds.resolve(pj) if a.action == "resolve" else seeds.suggest(pj, a.top)
    elif a.cmd == "snowball":
        from . import snowball
        snowball.run(pj, a.step, ids_arg(a.ids), a.from_screening.upper() if a.from_screening else None,
                     a.groups.split(",") if a.groups else None)
    elif a.cmd == "ingest":
        from . import ingest; ingest.run(pj, a.files)
    elif a.cmd == "merge":
        from . import merge; merge.run(pj)
    elif a.cmd == "triage":
        from . import triage; triage.run(pj, a.include_screened, a.min_score)
    elif a.cmd == "terms":
        from . import triage; triage.terms(pj, ids_arg(a.ids), a.decision.upper())
    elif a.cmd == "show":
        rs = pj.records()
        for rid in ids_arg(a.ids):
            r = rs.get(rid)
            if not r:
                print(f"{rid}: unknown"); continue
            print(f"{rid} | {r['year']} | {r['title']}\n  {r['authors'][:120]}\n  {r['venue']} | doi {r['doi']} "
                  f"| arXiv {r['arxiv']} | cited {r['cited_by']} | seed {r['seed']}\n  queries: {r['queries']}\n"
                  f"  {r['abstract'] or 'NO ABSTRACT'}\n")
    elif a.cmd == "fulltext":
        from . import fulltext
        ids = ids_arg(a.ids)
        if a.decision:
            ids += [k for k, (d, _, _) in pj.screening().items() if d in a.decision.upper()]
        fulltext.run(pj, list(dict.fromkeys(ids)), not a.no_s2)
    elif a.cmd == "request":
        from . import outputs
        items = [(x.split("=", 1)[0], x.split("=", 1)[1] if "=" in x else "") for x in a.ids]
        outputs.requests_sheet(pj, items)
    elif a.cmd == "build":
        from . import outputs; outputs.build(pj)
    elif a.cmd == "stats":
        from . import outputs; outputs.stats(pj)

    from .sources import FAILED
    if FAILED:
        print(f"\n{len(FAILED)} source calls gave up (rate limits/outages); re-run the command later to fill gaps:")
        for fn, what, err in FAILED[:10]:
            print(f"  {fn} {what}: {err}")


if __name__ == "__main__":
    sys.exit(main())
