"""Regression: a 200 response with an unparseable body must not be written to the cache."""
import json
import os

import pytest

from litsearch import http


class FakeResponse:
    def __init__(self, text):
        self.text, self.status_code, self.headers = text, 200, {}

    def json(self):
        return json.loads(self.text)

    def raise_for_status(self):
        pass


def test_bad_body_not_cached(monkeypatch):
    http.GAP["test"] = 0
    bodies = iter(["<html>temporary error page</html>", '{"ok": true}'])
    monkeypatch.setattr(http.S, "get", lambda *a, **k: FakeResponse(next(bodies)))
    url = "https://example.org/cache-test"

    with pytest.raises(json.JSONDecodeError):
        http.get(url, "test")
    assert not [f for f in os.listdir(http.CACHE) if f.startswith("test_")]

    # The next call goes to the network again (not a poisoned cache) and caches the good body.
    assert http.get(url, "test") == {"ok": True}
    monkeypatch.setattr(http.S, "get", lambda *a, **k: pytest.fail("should have been served from cache"))
    assert http.get(url, "test") == {"ok": True}
