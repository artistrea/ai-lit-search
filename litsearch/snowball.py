"""Backward (references) and forward (citations) snowballing via S2, OpenCitations and OpenAlex."""
from . import sources as src


def snowball_one(w, label, doi=None, s2id=None, oaid=None, note=""):
    for kind in ("references", "citations"):
        qname = f"{label}:{kind}"
        n_s2 = n_oc = n_oa = 0
        if s2id:
            ps = src.safe(src.s2_links, s2id, kind, default=[], label=f"{label} {kind}"); n_s2 = len(ps)
            w.add(src.s2_item(p, "S2 snowball", qname) for p in ps if p.get("title"))
        if doi:
            ds = src.safe(src.oc_links, doi, kind, default=[], label=f"{label} {kind}"); n_oc = len(ds)
            w.add(src.openalex_item(x, "OpenCitations snowball", qname)
                  for x in src.safe(src.openalex_by_dois, ds, default=[], label=label))
        if oaid:
            oid = oaid.rsplit("/", 1)[-1]
            if kind == "references":
                wk = src.safe(src.openalex_work, oid, label=label) or {}
                ws = src.safe(src.openalex_by_ids, wk.get("referenced_works") or [], default=[], label=label)
            else:
                ws = src.safe(src.openalex_filter, f"cites:{oid}", default=[], label=label)
            n_oa = len(ws)
            w.add(src.openalex_item(x, "OpenAlex snowball", qname) for x in ws)
        for s, n in (("Semantic Scholar", n_s2 if s2id else None), ("OpenCitations", n_oc), ("OpenAlex", n_oa)):
            w.log(s, f"{kind} of {label} ({doi or s2id or oaid})", n, f"snowball {note}".strip())
        print(f"  {label} {kind}: S2 {n_s2}, OC {n_oc}, OA {n_oa}", flush=True)


def _ids_for(r):
    doi = (r.get("doi") or "").split("; ")[0] or None
    arx = (r.get("arxiv") or "").split("; ")[0] or None
    s2id = r.get("s2id") or None
    oaid = r.get("openalex") or None
    if not s2id and (doi or arx):
        p = src.safe(src.s2_paper, f"DOI:{doi}" if doi else f"arXiv:{arx}")
        s2id = (p or {}).get("paperId")
    if not oaid and doi:
        oaid = (src.safe(src.openalex_work, doi) or {}).get("id")
    return doi, s2id, oaid


def run(pj, step="r1", ids=None, from_screening=None, groups=None):
    """step r1 default: the seeds. Otherwise snowball the given record ids, or every record screened
    with a decision in `from_screening` (e.g. "I") and a group in `groups` that isn't a seed."""
    targets = []
    if ids or from_screening:
        rs = pj.records()
        if from_screening:
            man = pj.screening()
            ids = list(ids or []) + [k for k, (d, g, _) in man.items()
                                     if d in from_screening and (not groups or g in groups)
                                     and not rs.get(k, {}).get("seed")]
        for rid in dict.fromkeys(ids):
            if rid not in rs:
                print(f"  unknown id {rid}"); continue
            doi, s2id, oaid = _ids_for(rs[rid])
            targets.append((f"{step}:{rid}", doi, s2id, oaid))
    else:
        seeds = pj.load_json("seeds.json")
        if not seeds:
            raise SystemExit("no work/seeds.json: run `litsearch seeds resolve` (or pass --ids)")
        targets = [(f"seed:{s['seed']}", s.get("doi"), s.get("s2id"), s.get("openalex")) for s in seeds]
    print(f"[snowball {step}] {len(targets)} targets", flush=True)
    with pj.raw_writer(f"snowball_{step}") as w:
        for label, doi, s2id, oaid in targets:
            snowball_one(w, label, doi, s2id, oaid, step)
