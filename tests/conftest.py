import os
import tempfile

# litsearch.http creates and uses its cache dir at import time: point it somewhere disposable first.
os.environ["LITSEARCH_CACHE"] = tempfile.mkdtemp(prefix="litsearch-test-cache-")
os.environ.pop("LITSEARCH_MAILTO", None)
