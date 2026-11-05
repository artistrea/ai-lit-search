"""Regression: the `languages` setting must reach the non-Latin-title auto-exclusion."""
import pytest

from litsearch.project import Project
from litsearch.triage import auto_rules

HEAD = 'title = "t"\nfrom_year = 2000\n'
TRIAGE = '[triage]\ntopic = "markov"\n'


def record(rid, title):
    return {"id": rid, "title": title, "year": 2020, "type": "article", "abstract": "a markov model"}


RECORDS = {r["id"]: r for r in (record("R0001", "Марковская модель"), record("R0002", "A Markov model"))}


@pytest.mark.parametrize("toml", [
    HEAD + 'languages = ["en"]\n' + TRIAGE,   # top level, as in the template
    HEAD + TRIAGE + 'languages = ["en"]\n',   # under [triage]: Project moves it to the top level
], ids=["top-level", "under-triage"])
def test_non_latin_title_excluded(tmp_path, toml):
    (tmp_path / "search.toml").write_text(toml)
    out = auto_rules(Project(tmp_path), RECORDS)
    assert out["R0001"][1].startswith("auto: language outside scope")
    assert "R0002" not in out


def test_no_languages_no_exclusion(tmp_path):
    (tmp_path / "search.toml").write_text(HEAD + TRIAGE)
    assert auto_rules(Project(tmp_path), RECORDS) == {}
