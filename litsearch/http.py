"""Cached, rate-limited HTTP shared by every source client."""
import datetime
import hashlib
import json
import os
import time

import requests


def load_env(path=None):
    """Read KEY=VALUE lines from the secrets file into os.environ, without overriding variables already set.

    Default path: $LITSEARCH_ENV, else `.env` at the root of this repo (found from the package location, so it
    works from any directory with the editable install). `.env` is gitignored; see .env.example.
    """
    path = path or os.environ.get("LITSEARCH_ENV") or os.path.join(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__))), ".env")
    if not os.path.isfile(path):
        return
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k = k.strip().removeprefix("export ").strip()
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in "'\"":
                v = v[1:-1]
            if k and v:
                os.environ.setdefault(k, v)


load_env()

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
# A Retry-After longer than this (e.g. an exhausted OpenAlex daily budget, which resets hours later) means
# give up on the source now, so `sources.safe` reports and skips it instead of sleeping for hours.
MAX_WAIT = int(os.environ.get("LITSEARCH_MAX_WAIT", 300))
# Sources to leave out of this run (comma list, e.g. "s2" while it is rate-limited without a key). Cached
# responses are still served; uncached calls fail at once, so `sources.safe` reports and skips them.
SKIP = {x.strip() for x in os.environ.get("LITSEARCH_SKIP_SOURCES", "").split(",") if x.strip()}


def get(url, src, params=None, as_json=True, retries=None, use_cache=True):
    """GET with on-disk cache, per-source spacing and exponential back-off on 429/5xx. 404 -> None."""
    key = hashlib.sha1((url + json.dumps(params, sort_keys=True)).encode()).hexdigest()
    p = os.path.join(CACHE, f"{src}_{key}")
    if use_cache and os.path.exists(p):
        with open(p) as f:
            txt = f.read()
        return json.loads(txt) if as_json else txt
    if src in SKIP:
        raise RuntimeError(f"{src}: skipped (LITSEARCH_SKIP_SOURCES)")
    sp = dict(params or {})
    headers = {}
    # Keys go in headers, never in the URL: request URLs end up in error messages and logs.
    if src == "openalex" and os.environ.get("OPENALEX_API_KEY"):
        headers["Authorization"] = f"Bearer {os.environ['OPENALEX_API_KEY']}"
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
        except requests.RequestException as e:
            # Timeouts/connection errors used to retry silently, which looked like a hung step.
            print(f"    {src}: {type(e).__name__}, retrying in {wait}s", flush=True)
            time.sleep(wait); wait = min(wait * 2, 120); continue
        if r.status_code == 429 or r.status_code >= 500:
            ra = r.headers.get("Retry-After", "")
            delay = int(ra) if ra.isdigit() else wait
            if delay > MAX_WAIT:
                raise RuntimeError(f"{src}: HTTP {r.status_code}, Retry-After {delay}s exceeds {MAX_WAIT}s "
                                   f"(daily quota used up?); skipping: {url}")
            if attempt == 0 or delay >= 60:
                rl = r.headers.get("X-RateLimit-Remaining")
                rl = f" (rate-limit remaining {rl})" if rl is not None else ""
                print(f"    {src}: HTTP {r.status_code}{rl}, retrying in {delay}s", flush=True)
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
