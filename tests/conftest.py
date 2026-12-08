import os
import tempfile

# litsearch.http creates and uses its cache dir at import time: point it somewhere disposable first.
os.environ["LITSEARCH_CACHE"] = tempfile.mkdtemp(prefix="litsearch-test-cache-")
os.environ.pop("LITSEARCH_MAILTO", None)
# Never load the developer's real secrets file during tests.
os.environ["LITSEARCH_ENV"] = os.path.join(os.environ["LITSEARCH_CACHE"], "no-such-env")
for k in ("OPENALEX_API_KEY", "S2_API_KEY", "CORE_API_KEY"):
    os.environ.pop(k, None)
