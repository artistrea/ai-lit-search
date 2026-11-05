"""Project layout and config.

A project is a directory holding `search.toml` (the theme: questions, concept blocks, queries, seeds,
triage rules, extraction fields). All state lives under it:

    exports/   human database exports (IEEE CSV, Scopus CSV, RIS)
    pdfs/      full texts, named by record id (R0012.pdf)
    work/raw/  one JSONL of raw records per step (rewritten when the step is re-run)
    work/log/  one JSONL query log per step
    work/      records.json, seeds.json, screen_auto.json, screening.txt, extraction.json, fulltext.json
    out/       records.xlsx/.ris, screening.xlsx, fulltext_requests.xlsx, findings.md
"""
import json
import os
import tomllib

from . import http


class Project:
    def __init__(self, root):
        self.root = os.path.abspath(root)
        path = os.path.join(self.root, "search.toml")
        if not os.path.exists(path):
            raise SystemExit(f"no search.toml in {self.root} (run `litsearch init {self.root}` first)")
        with open(path, "rb") as f:
            self.cfg = tomllib.load(f)
        # Classic TOML trap: a top-level key written after a [table] header belongs to that table.
        top = ("seeds", "version_links", "mailto", "from_year", "groups", "languages", "questions", "title")
        for tbl, val in list(self.cfg.items()):
            if isinstance(val, dict):
                for k in top:
                    if k in val and k not in self.cfg:
                        print(f"warning: search.toml: `{k}` sits inside [{tbl}]; using it, but move it above the "
                              f"first [table] header")
                        self.cfg[k] = val.pop(k)
        for d in ("exports", "pdfs", "out", "work/raw", "work/log", "work/text"):
            os.makedirs(os.path.join(self.root, d), exist_ok=True)
        http.set_mailto(self.cfg.get("mailto"))
        if not http.MAILTO:
            print("warning: no mailto in search.toml or LITSEARCH_MAILTO; Unpaywall disabled, "
                  "Crossref/OpenAlex use the slower public pool")

    # ---- paths
    def p(self, *parts):
        return os.path.join(self.root, *parts)

    def work(self, name):
        return self.p("work", name)

    # ---- config helpers
    @property
    def from_year(self):
        return int(self.cfg.get("from_year", 2000))

    @property
    def blocks(self):
        return self.cfg.get("blocks", {})

    @property
    def queries(self):
        """{name: {"blocks": [[terms], ...], **options}} with block names resolved."""
        out = {}
        for name, q in self.cfg.get("queries", {}).items():
            if isinstance(q, list):
                q = {"blocks": q}
            resolved = []
            for b in q["blocks"]:
                if isinstance(b, str):
                    resolved.append(list(self.blocks[b]))
                else:  # inline list, may mix block names and literal terms: ["A", "+vehicle trajectory"]
                    terms = []
                    for t in b:
                        if t in self.blocks:
                            terms += self.blocks[t]
                        else:
                            terms.append(t.lstrip("+"))
                    resolved.append(terms)
            out[name] = {**q, "blocks": resolved}
        return out

    @property
    def groups(self):
        return self.cfg.get("groups", ["core"])

    # ---- step outputs
    def raw_writer(self, step):
        return StepWriter(self.p("work", "raw", f"{step}.jsonl"), self.p("work", "log", f"{step}.jsonl"))

    def load_json(self, name, default=None):
        p = self.work(name)
        if os.path.exists(p):
            with open(p) as f:
                return json.load(f)
        return default

    def save_json(self, name, obj):
        with open(self.work(name), "w") as f:
            json.dump(obj, f, ensure_ascii=False, indent=1)

    def records(self):
        rs = self.load_json("records.json")
        if rs is None:
            raise SystemExit("no work/records.json yet: run `litsearch merge`")
        return {r["id"]: r for r in rs}

    def screening(self):
        """Parse work/screening*.txt: `R0012 I core | note` (decision codes I/M/X/S)."""
        import glob
        man = {}
        for f in sorted(glob.glob(self.work("screening*.txt"))):
            for line in open(f):
                line = line.rstrip("\n")
                if not line.strip() or line.startswith("#"):
                    continue
                head, _, note = line.partition(" | ")
                parts = head.split()
                if len(parts) < 2:
                    continue
                man[parts[0]] = (parts[1].upper(), parts[2] if len(parts) > 2 else "", note.strip())
        return man


class StepWriter:
    """Collects records and log lines for one step and rewrites that step's files on close."""

    def __init__(self, raw_path, log_path):
        self.raw_path, self.log_path = raw_path, log_path
        self.recs, self.logs = [], []

    def add(self, recs):
        self.recs += list(recs)

    def log(self, source, query, hits, note=""):
        self.logs.append({"source": source, "query": query, "date": http.today(), "hits": hits, "note": note})

    def close(self, suffix=""):
        with open(self.raw_path + suffix, "w") as f:
            for r in self.recs:
                f.write(json.dumps(r, ensure_ascii=False) + "\n")
        with open(self.log_path + suffix, "w") as f:
            for l in self.logs:
                f.write(json.dumps(l, ensure_ascii=False) + "\n")
        print(f"  -> {len(self.recs)} raw records, {len(self.logs)} log lines "
              f"({os.path.basename(self.raw_path + suffix)})")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, *_):
        # On failure keep the previous good file and park the partial result next to it.
        # Re-running is cheap: every HTTP response is cached.
        self.close(".partial" if exc_type else "")
