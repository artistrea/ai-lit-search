"""Regression: a record's own oa_url is a candidate even when it also has an S2 id."""
import pytest

from litsearch import fulltext
from litsearch import sources as src

OA = "https://repo.example.edu/paper.pdf"


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(src, "unpaywall", lambda doi: None)
    monkeypatch.setattr(src, "s2_paper", lambda pid: {"openAccessPdf": None})
    monkeypatch.setattr(src, "openalex_work", lambda wid: None)
    monkeypatch.setattr(src, "arxiv_search", lambda q, n: ([], 0))
    monkeypatch.setattr(src, "core_search_title", lambda t: [])


def record(**kw):
    return {"doi": "", "arxiv": "", "title": "Some paper", "s2id": "", "openalex": "", "oa_url": "", **kw}


@pytest.mark.parametrize("use_s2", [True, False])
def test_oa_url_kept_with_s2id(use_s2):
    urls = [c[0] for c in fulltext.candidates(record(s2id="abc123", oa_url=OA), use_s2)]
    assert OA in urls


def test_oa_url_without_s2id():
    assert OA in [c[0] for c in fulltext.candidates(record(oa_url=OA))]
