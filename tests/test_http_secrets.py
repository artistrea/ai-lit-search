"""Secrets file loading, keys kept out of URLs, and giving up on long Retry-After."""
import os

import pytest

from litsearch import http


class Resp:
    def __init__(self, status=200, text='{"ok": true}', headers=None):
        self.status_code, self.text, self.headers = status, text, headers or {}

    def json(self):
        import json
        return json.loads(self.text)

    def raise_for_status(self):
        pass


def test_load_env(tmp_path, monkeypatch):
    f = tmp_path / "env"
    f.write_text('# comment\nLS_T_A=one\nexport LS_T_B="two words"\nLS_T_EMPTY=\nLS_T_SET=fromfile\n')
    monkeypatch.setenv("LS_T_SET", "fromshell")
    for k in ("LS_T_A", "LS_T_B", "LS_T_EMPTY"):
        monkeypatch.delenv(k, raising=False)
    http.load_env(str(f))
    try:
        assert os.environ["LS_T_A"] == "one"
        assert os.environ["LS_T_B"] == "two words"
        assert "LS_T_EMPTY" not in os.environ
        assert os.environ["LS_T_SET"] == "fromshell"
    finally:
        for k in ("LS_T_A", "LS_T_B"):
            os.environ.pop(k, None)


def test_openalex_key_in_header_not_url(monkeypatch):
    monkeypatch.setenv("OPENALEX_API_KEY", "sekret")
    http.GAP["openalex"] = 0
    seen = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        seen.update(params=params, headers=headers)
        return Resp()

    monkeypatch.setattr(http.S, "get", fake_get)
    http.get("https://api.openalex.org/works/key-test", "openalex", {"x": 1}, use_cache=False)
    assert "sekret" not in repr(seen["params"])
    assert seen["headers"]["Authorization"] == "Bearer sekret"


def test_long_retry_after_gives_up(monkeypatch):
    http.GAP["test"] = 0
    calls = []
    monkeypatch.setattr(http.S, "get", lambda *a, **k: calls.append(1) or Resp(429, "", {"Retry-After": "39000"}))
    monkeypatch.setattr(http.time, "sleep", lambda s: pytest.fail("should not sleep"))
    with pytest.raises(RuntimeError, match="Retry-After"):
        http.get("https://example.org/quota", "test", use_cache=False)
    assert len(calls) == 1
