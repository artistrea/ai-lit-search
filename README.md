# ai-lit-search

A focused, reproducible literature search on any topic, run by Claude Code through the `/ai-lit-search` skill. It
is generalised from the stolen-vehicle search in `~/projects/personal/stolen-review`.

The code doesn't change between topics. Everything theme-specific lives in one `search.toml` per project:
questions, concept blocks, queries, seeds, triage rules, exclusion codes and extraction fields.

## Install

```bash
ln -s ~/projects/personal/ai-lit-search/skills/ai-lit-search ~/.claude/skills/ai-lit-search   # the skill
~/projects/personal/ai-lit-search/bin/litsearch -h       # CLI; `uv run` syncs the env from pyproject.toml/uv.lock
```

Requires [uv](https://docs.astral.sh/uv/). Add a dependency with `uv add <pkg>` in this repo. `uv tool install -e .`
also works if you'd rather have `litsearch` on your PATH.

Tests: `uv run pytest`. They're offline; HTTP calls are stubbed.

Optional environment variables:

- `LITSEARCH_MAILTO`, or `mailto` in `search.toml`: Unpaywall needs it, and Crossref and OpenAlex are faster with it.
- `S2_API_KEY`: Semantic Scholar is slow and often rate-limited without one.
- `OPENALEX_API_KEY`, `CORE_API_KEY`: extra quota, and CORE full texts.
- `LITSEARCH_CACHE` (default `~/.cache/ai-lit-search`) and `LITSEARCH_RETRIES` (default 8).
- `pdftotext` (from poppler-utils), for text extraction.

## Pipeline

```
init → (seeds resolve | search --scout → seeds suggest → pick → seeds resolve)
     → search → snowball → ingest → merge → triage → screen (work/screening.txt) → terms (refine blocks)
     → snowball --step r2 --from-screening I → merge → triage → screen
     → fulltext → request (≤10 for the human) → code (work/extraction.json) → build → stats → findings.md
```

| command | what it does |
| --- | --- |
| `init DIR` | Creates the skeleton: `search.toml`, `protocol.md`, `exports/ pdfs/ out/ work/`. |
| `check` | Pings every source and logs which ones fail. |
| `search [--scout] [--sources …] [--queries …]` | Runs the queries on OpenAlex (relevance; `openalex_ta` is exhaustive title/abstract), S2 bulk, arXiv and Crossref (term pairs + term check). `--scout` is a quick top-50 pass for finding seeds. |
| `human-queries` | Writes `out/human_queries.md` with IEEE Xplore / Scopus / WoS / ACM strings. |
| `seeds resolve` | Resolves seeds given as DOI, `arxiv:`, `s2:`, `openalex:` or `title:`. |
| `seeds suggest` | Without seeds: ranks co-citation **hubs** (works referenced by many hits) and strong **hits** into `work/seed_candidates.tsv`. |
| `snowball [--step r2] [--ids …] [--from-screening I --groups core]` | Pulls references and citations via S2, OpenCitations and OpenAlex. |
| `ingest [files]` | Reads human exports: IEEE CSV, Scopus CSV, any RIS. File name gives the query: `ieee_Q1a.csv`. |
| `merge` | Deduplicates by DOI → arXiv → fuzzy title + year ±1, keeps record ids stable, links versions. Writes `out/records.xlsx/.ris`. |
| `triage` | Applies the auto-exclusion rules and writes `work/to_screen.tsv`, sorted by priority score. |
| `terms [ids]` | Lists phrases over-represented in seeds or included records: block ideas. |
| `show ids…` | Prints records. |
| `fulltext ids… / --decision I` | Fetches legal OA copies into `pdfs/<id>.pdf`. Never scrapes subscription publishers. |
| `request R0012="why" …` | Writes `out/fulltext_requests.xlsx` (max 10). |
| `build` | Writes `out/screening.xlsx` (screening, extraction, side list, query log, codes). |
| `stats` | Prints counts for findings.md. |

`-C DIR` goes before the command (`litsearch -C lit/ merge`). The default is the current directory.

## Files in a project

- `work/raw/<step>.jsonl`, `work/log/<step>.jsonl`: raw records and the query log. Each step rewrites its own
  file. On failure the old file is kept and a `.partial` is written.
- `work/records.json`: deduplicated records, ids `R0001…`.
- `work/screening*.txt`: hand decisions, one per line: `R0012 I core | note`. Decisions are I include,
  M maybe, X exclude (+ code), S side list.
- `work/screen_auto.json`, `work/to_screen.tsv`: triage output.
- `work/seeds.json`, `work/seed_candidates.tsv`, `work/fulltext.json`, `work/extraction.json`, `work/text/`.

Every HTTP response is cached, so re-running any step is cheap. A source that keeps failing (rate limit, outage)
is reported and skipped. It doesn't abort the step.

`examples/stolen-vehicle.toml` is the original search expressed as config.
