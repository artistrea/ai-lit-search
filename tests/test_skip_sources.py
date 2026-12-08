import pytest

from litsearch import http


def test_skipped_source_fails_fast_but_serves_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(http, "CACHE", str(tmp_path))
    monkeypatch.setattr(http, "SKIP", {"s2"})
    with pytest.raises(RuntimeError, match="skipped"):
        http.get("https://example.invalid/x", "s2")
    import hashlib, json
    key = hashlib.sha1(("https://example.invalid/y" + json.dumps(None, sort_keys=True)).encode()).hexdigest()
    (tmp_path / f"s2_{key}").write_text('{"ok": 1}')
    assert http.get("https://example.invalid/y", "s2") == {"ok": 1}


def test_oversized_queries_are_flagged():
    from litsearch import search

    class P:
        cfg = {"limits": {"max_terms": 5}}
        queries = {"Q1": {"blocks": [["a", "b", "c"], ["d", "e", "f"]]}, "Q2": {"blocks": [["a"], ["b"]]}}

    cap, big = search.oversized(P())
    assert cap == 5 and big == {"Q1": 6}
