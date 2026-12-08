"""Rule-based exclusion + priority scoring, so a human/Claude only reads the records that matter.

[triage] in search.toml:
    topic = "regex"           # no match in title+abstract -> auto-exclude ("no topic term")
    noise = "regex"           # homonym noise (e.g. "fugitive emissions"); excluded unless noise_rescue matches
    noise_rescue = "regex"
    nonpaper = "regex"        # optional override of the default (comments, errata, datasets...)
    [[triage.priority]]       # each match adds weight; to_screen.tsv is sorted by total score
    label = "markov"; regex = "markov|hmm"; weight = 3
"""
import collections
import csv
import math
import re

NONPAPER = (r"^(comment on|reply (on|to)|review:|reviewer|research data|dataset|data for|code for|supplementary|"
            r"correction|erratum|corrigendum|retraction|withdrawn|front matter|back matter|table of contents|"
            r"index$|editorial)")
NONPAPER_TYPES = ("dataset", "peer-review", "paratext", "erratum", "other", "editorial", "retraction")


def text(r):
    return (r["title"] + " " + (r.get("abstract") or "")).lower()


def auto_rules(pj, rs):
    t = pj.cfg.get("triage") or {}
    topic = re.compile(t["topic"], re.I) if t.get("topic") else None
    noise = re.compile(t["noise"], re.I) if t.get("noise") else None
    rescue = re.compile(t["noise_rescue"], re.I) if t.get("noise_rescue") else None
    nonpaper = re.compile(t.get("nonpaper", NONPAPER), re.I)
    # Top-level `languages` (Project moves a [triage] one up there): crude script check only
    langs = pj.cfg.get("languages")
    out = {}
    for r in rs.values():
        if r.get("seed"):  # the user chose seeds by hand: never auto-exclude them (e.g. a pre-from_year classic)
            continue
        x = text(r)
        if r["year"] and r["year"] < pj.from_year:
            out[r["id"]] = ("exclude", f"auto: published before {pj.from_year}")
        elif nonpaper.search(r["title"].lower()) or (r["type"] in NONPAPER_TYPES and not r["abstract"]):
            out[r["id"]] = ("exclude", "auto: not a research paper (comment/dataset/erratum/editorial)")
        elif noise and noise.search(x) and not (rescue and rescue.search(x)):
            out[r["id"]] = ("exclude", "auto: off-topic homonym (triage.noise)")
        elif topic and not topic.search(x):
            out[r["id"]] = ("exclude", "auto: no topic term in title or abstract (triage.topic)")
        elif langs and re.search(r"[Ѐ-ӿ؀-ۿ぀-ヿ一-鿿가-힯]", r["title"]):
            out[r["id"]] = ("exclude", "auto: language outside scope (non-Latin title)")
    return out


def score(pj, r):
    x = text(r)
    s, labels = 0.0, []
    for p in (pj.cfg.get("triage") or {}).get("priority", []):
        if re.search(p["regex"], x, re.I):
            s += float(p.get("weight", 1)); labels.append(p["label"])
    if r.get("seed"):
        s += 100; labels.append("SEED")
    # small tie-breakers: found by several queries/sources; has an abstract
    s += 0.1 * min(r.get("n_hits") or 0, 10) + (0.5 if r.get("abstract") else 0)
    return round(s, 2), labels


def run(pj, include_screened=False, min_score=None):
    rs = pj.records()
    auto = auto_rules(pj, rs)
    pj.save_json("screen_auto.json", auto)
    man = pj.screening()
    rows = []
    for r in rs.values():
        if r["id"] in auto or (r["id"] in man and not include_screened):
            continue
        s, labels = score(pj, r)
        if min_score is not None and s < min_score:
            continue
        rows.append((s, r, labels))
    rows.sort(key=lambda x: (-x[0], -(x[1]["year"] or 0)))
    path = pj.work("to_screen.tsv")
    with open(path, "w", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["id", "score", "labels", "year", "title", "abstract"])
        for s, r, labels in rows:
            w.writerow([r["id"], s, ",".join(labels), r["year"], r["title"],
                        (r["abstract"] or "NO ABSTRACT")[:600].replace("\t", " ")])
    c = collections.Counter(v[1] for v in auto.values())
    print(f"{len(rs)} records; auto-excluded {len(auto)}:")
    for k, n in c.most_common():
        print(f"  {n:6d}  {k}")
    print(f"already screened {len(man)}; to screen {len(rows)} -> {path}")
    if rows:
        buckets = collections.Counter(int(s) for s, _, _ in rows)
        print("score distribution (int score: n):", dict(sorted(buckets.items(), reverse=True)[:15]))


# ------------------------------------------------------------------ vocabulary mining
STOP = set("""a about above after again against all also am an and any are as at be because been before being
below between both but by can could did do does doing down during each few for from further had has have having
he her here hers him his how i if in into is it its itself just me more most my no nor not now of off on once only
or other our out over own same she should so some such than that the their them then there these they this those
through to too under until up very was we were what when where which while who whom why will with would you your
paper propose proposed method methods approach results show using based study new also two one used use however
model models data our we which can results provide present existing different well real various furthermore
first several"""
           .split())


def ngrams(t, n):
    w = [x for x in re.findall(r"[a-z][a-z\-]+", t.lower())]
    for i in range(len(w) - n + 1):
        g = w[i:i + n]
        if g[0] in STOP or g[-1] in STOP:
            continue
        yield " ".join(g)


def terms(pj, ids=None, decision="I", top=40):
    """Phrases over-represented in the target set (seeds, or screened-in records) relative to all records:
    candidate terms to add to concept blocks."""
    rs = pj.records()
    if ids:
        target = [rs[i] for i in ids if i in rs]
    else:
        man = pj.screening()
        target = [r for r in rs.values() if r.get("seed") or (man.get(r["id"], ("",))[0] or "?") in decision]
    if not target:
        raise SystemExit("no target records: pass ids, mark seeds, or screen some records first")
    have = {t.lower() for b in pj.blocks.values() for t in b}
    bg, fg = collections.Counter(), collections.Counter()
    for r in rs.values():
        for n in (1, 2, 3):
            bg.update(set(ngrams(text(r), n)))
    for r in target:
        for n in (1, 2, 3):
            fg.update(set(ngrams(text(r), n)))
    N, n = len(rs), len(target)
    out = []
    for g, f in fg.items():
        if f < max(2, n * 0.1) or g in have:
            continue
        lift = (f / n) / ((bg[g] + 1) / (N + 1))
        out.append((round(f / n * math.log(lift + 1), 3), g, f, bg[g]))
    out.sort(reverse=True)
    print(f"target {n} records vs all {N}. phrase: in-target / in-all (terms already in blocks skipped)")
    for s, g, f, b in out[:top]:
        print(f"  {s:6.3f}  {g:40s} {f:4d} / {b}")
