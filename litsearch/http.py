"""Cached, rate-limited HTTP shared by every source client."""
import datetime
import hashlib
import json
import os
import time

import requests

CACHE = os.environ.get("LITSEARCH_CACHE", os.path.expanduser("~/.cache/ai-lit-search"))
os.makedirs(CACHE, exist_ok=True)

# Minimum seconds between calls, per source. Semantic Scholar without a key needs >=5 s.
GAP = {"s2": 5.5, "crossref": 1.0, "openalex": 0.3, "arxiv": 3.5, "oc": 1.0, "unpaywall": 0.3, "core": 2.0}
if os.environ.get("S2_API_KEY"):
    GAP["s2"] = 1.1

MAILTO = os.environ.get("LITSEARCH_MAILTO", "")
S = requests.Session()
_last = {}


def set_mailto(m):
    global MAILTO
    MAILTO = m or MAILTO
    ua = "ai-lit-search/0.1" + (f" (mailto:{MAILTO})" if MAILTO else "")
    S.headers.update({"User-Agent": ua})


set_mailto(MAILTO)


RETRIES = int(os.environ.get("LITSEARCH_RETRIES", 8))


def get(url, src, params=None, as_json=True, retries=None, use_cache=True):
    """GET with on-disk cache, per-source spacing and exponential back-off on 429/5xx. 404 -> None."""
    key = hashlib.sha1((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    p = os.path.join(CACHE, f"{src}_{key}")
    if use_cache and os.path.exists(p):
        with open(p) as f:
            txt = f.read()
        return json.loads(txt) if as_json else txt
    sp = dict(params or {})
    headers = {}
    if src == "openalex" and os.environ.get("OPENALEX_API_KEY"):
        sp["api_key"] = os.environ["OPENALEX_API_KEY"]
    if src == "s2" and os.environ.get("S2_API_KEY"):
        headers["x-api-key"] = os.environ["S2_API_KEY"]
    if src == "core" and os.environ.get("CORE_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['CORE_API_KEY']}"
    wait = 10
    for attempt in range(retries or RETRIES):
        dt = time.time() - _last.get(src, 0)
        if dt < GAP.get(src, 1):
            time.sleep(GAP.get(src, 1) - dt)
        _last[src] = time.time()
        try:
            r = S.get(url, params=sp, headers=headers, timeout=60)
        except requests.RequestException:
            time.sleep(wait); wait = min(wait * 2, 120); continue
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("Retry-After", "")
            delay = int(ra) if ra.isdigit() else wait
            if attempt == 0 or delay >= 60:
                print(f"    {src}: HTTP {r.status_code}, retrying in {delay}s", flush=True)
            time.sleep(delay); wait = min(wait * 2, 120); continue
        if r.status_code == 404:
            return None
        r.raise_for_status()
        out = r.json() if as_json else r.text  # parse before caching, so a bad body is never cached
        with open(p, "w") as f:
            f.write(r.text)
        return out
    raise RuntimeError(f"gave up on {src} after {retries or RETRIES} tries: {url}")


def today():
    return datetime.date.today().isoformat()
