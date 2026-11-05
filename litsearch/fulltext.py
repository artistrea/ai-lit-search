"""Find and fetch *legal open-access* full texts; write the request list for the rest.

Never downloads from subscription publishers' hosts (IEEE, Elsevier, Springer, ACM, Wiley, T&F, ...)
unless the copy is Creative-Commons licensed; never from ResearchGate, Academia.edu or shadow libraries.
Those links are listed for the human instead.
"""
import os
import re
import shutil
import subprocess
import time
import urllib.parse

from rapidfuzz import fuzz

from . import sources as src
from .http import S

SUBSCRIPTION = ("ieeexplore.ieee.org", "ieee.org", "sciencedirect.com", "elsevier.com", "link.springer.com",
                "springer.com", "springernature.com", "nature.com", "dl.acm.org", "acm.org", "wiley.com",
                "tandfonline.com", "sagepub.com", "emerald.com", "jstor.org", "oup.com", "cambridge.org",
                "iop.org", "degruyter.com", "inderscience.com", "worldscientific.com")
NEVER = ("researchgate.net", "academia.edu", "sci-hub", "libgen", "z-lib", "annas-archive")


def blocked(url, cc=False):
    host = urllib.parse.urlparse(url).netloc.lower()
    if any(b in host for b in NEVER):
        return True
    return False if cc else any(host == b or host.endswith("." + b) or b in host for b in SUBSCRIPTION)


def candidates(r, use_s2=True):
    out = []
    for d in [x for x in (r["doi"] or "").split("; ") if x]:
        j = src.safe(src.unpaywall, d)
        for loc in (j or {}).get("oa_locations") or []:
            cc = (loc.get("license") or "").startswith("cc")
            for k in ("url_for_pdf", "url"):
                if loc.get(k):
                    out.append((loc[k], f"Unpaywall {loc.get('host_type')} {loc.get('version') or ''} "
                                        f"{loc.get('license') or ''}".strip(), k == "url_for_pdf", cc))
        m = re.search(r"PMC\d+", str(j or ""))
        if m:
            out.append((f"https://europepmc.org/articles/{m.group(0)}?pdf=render", "Europe PMC", True, True))
    if use_s2 and r.get("s2id"):
        u = ((src.safe(src.s2_paper, r["s2id"]) or {}).get("openAccessPdf") or {}).get("url")
        if u:
            out.append((u, "Semantic Scholar openAccessPdf", True, False))
    if r.get("oa_url"):
        out.append((r["oa_url"], "record oa_url", r["oa_url"].lower().endswith(".pdf"), False))
    if r.get("openalex"):
        w = src.safe(src.openalex_work, r["openalex"].rsplit("/", 1)[-1])
        for loc in (w or {}).get("locations") or []:
            if loc.get("is_oa"):
                cc = (loc.get("license") or "").startswith("cc")
                for k in ("pdf_url", "landing_page_url"):
                    if loc.get(k):
                        out.append((loc[k], f"OpenAlex {((loc.get('source') or {}).get('display_name') or '')} "
                                            f"{loc.get('license') or ''}".strip(), k == "pdf_url", cc))
    for a in [x for x in (r["arxiv"] or "").split("; ") if x]:
        out.append((f"https://arxiv.org/pdf/{a}", "arXiv", True, True))
    if not r["arxiv"]:
        t = re.sub(r"[^\w\s]", " ", r["title"])[:200]
        try:
            items, _ = src.arxiv_search(f'ti:"{t}"', 3)
        except Exception:  # noqa: BLE001
            items = []
        for i in items:
            if fuzz.ratio(src.clean(i["title"]).lower(), r["title"].lower()) > 90:
                out.append((f"https://arxiv.org/pdf/{i['arxiv']}", "arXiv (title match)", True, True))
    for c in src.core_search_title(r["title"]):
        if c.get("downloadUrl") and fuzz.ratio((c.get("title") or "").lower(), r["title"].lower()) > 90:
            out.append((c["downloadUrl"], "CORE", True, False))
    seen, uniq = set(), []
    for c in out:
        if c[0] not in seen:
            seen.add(c[0]); uniq.append(c)
    return uniq


def try_download(pdfdir, rid, cands):
    dest = os.path.join(pdfdir, f"{rid}.pdf")
    if os.path.exists(dest):
        return dest, "already present"
    for url, how, is_pdf, cc in sorted(cands, key=lambda c: (not c[2], "arXiv" not in c[1])):
        if blocked(url, cc):
            continue
        try:
            time.sleep(2)
            resp = S.get(url, timeout=60, allow_redirects=True)
        except Exception:  # noqa: BLE001
            continue
        if blocked(resp.url, cc):
            continue
        if resp.status_code == 200 and resp.content[:5] == b"%PDF-":
            with open(dest, "wb") as f:
                f.write(resp.content)
            return dest, f"{how}: {url}"
    return None, None


def to_text(pj, rid):
    pdf = pj.p("pdfs", f"{rid}.pdf")
    txt = pj.p("work", "text", f"{rid}.txt")
    if os.path.exists(pdf) and not os.path.exists(txt) and shutil.which("pdftotext"):
        subprocess.run(["pdftotext", "-layout", pdf, txt], check=False)
    return txt if os.path.exists(txt) else None


def run(pj, ids, use_s2=True):
    rs = pj.records()
    res = pj.load_json("fulltext.json", {})
    for rid in ids:
        r = rs[rid]
        c = candidates(r, use_s2)
        path, how = try_download(pj.p("pdfs"), rid, c)
        manual = [u for u, s, _, cc in c if blocked(u, cc)]
        res[rid] = {"got": bool(path), "source": how, "candidates": [list(x[:2]) for x in c],
                    "publisher_manual": manual}
        txt = to_text(pj, rid) if path else None
        print(f"  {rid} {'GOT' if path else '-- '} {(how or '')[:80]}"
              + ("" if path else f" | manual: {manual[0] if manual else 'no OA candidate'}")
              + (" (text extracted)" if txt else ""), flush=True)
        pj.save_json("fulltext.json", res)
    got = sum(1 for i in ids if res[i]["got"])
    print(f"{got}/{len(ids)} open full texts in pdfs/")
    if not shutil.which("pdftotext"):
        print("note: pdftotext not found (poppler-utils); read PDFs directly")
