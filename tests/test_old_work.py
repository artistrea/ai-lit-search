"""Regression: work older than from_year must stay reachable: seeds are never auto-excluded, and old hubs
are kept (flagged) in seed suggestions."""
import json

from litsearch import seeds
from litsearch import sources as src
from litsearch.project import Project
from litsearch.triage import auto_rules

TOML = 'title = "t"\nfrom_year = 2000\n[triage]\ntopic = "markov"\n'


def project(tmp_path):
    (tmp_path / "search.toml").write_text(TOML)
    return Project(tmp_path)


def record(rid, year, seed="", title="Watchdog processors", abstract="control flow"):
    return {"id": rid, "title": title, "year": year, "type": "article", "abstract": abstract, "seed": seed}


def test_seed_before_from_year_not_excluded(tmp_path):
    rs = {r["id"]: r for r in (record("R0001", 1988, seed="mahmood1988"), record("R0002", 1988))}
    out = auto_rules(project(tmp_path), rs)
    assert "R0001" not in out                       # seed: kept despite year and missing topic term
    assert out["R0002"][1].startswith("auto: published before 2000")


def test_old_hub_kept_and_flagged(tmp_path, monkeypatch):
    pj = project(tmp_path)
    raws = [{"title": f"markov paper {i}", "abstract": "", "query": "Q1", "source": "OpenAlex", "doi": f"10.1/{i}",
             "openalex": f"https://openalex.org/W{i}", "cited_by": 1, "refs": ["W900", "W901"]} for i in range(3)]
    (tmp_path / "work" / "raw" / "search_openalex.jsonl").write_text("\n".join(json.dumps(r) for r in raws))
    hubs = {"W900": 1988, "W901": 2015}
    monkeypatch.setattr(src, "openalex_by_ids", lambda ids: [
        {"id": f"https://openalex.org/{i}", "publication_year": hubs[i], "title": i, "doi": None,
         "cited_by_count": 10} for i in ids])
    rows = {r["ident"]: r for r in seeds.suggest(pj) if r["kind"] == "hub"}
    assert rows["openalex:W900"]["note"] == "before from_year 2000"
    assert rows["openalex:W901"]["note"] == ""
    assert "before from_year" in (tmp_path / "work" / "seed_candidates.tsv").read_text()
