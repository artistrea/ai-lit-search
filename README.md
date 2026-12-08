# ai-lit-search

## Install

Requires [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer (uv fetches it if needed).

```bash
cd ~/projects/personal/ai-lit-search
ln -s "$PWD/skills/ai-lit-search" ~/.claude/skills/ai-lit-search   # the skill, for Claude Code
uv tool install -e .                                              # puts `litsearch` on your PATH
litsearch -h
```

The install is editable, so changes to the code take effect without reinstalling. If you add a dependency
(`uv add <pkg>`), run `uv tool install -e . --reinstall` to pick it up. Without the tool install,
`bin/litsearch` runs the CLI from the repo and `uv run` syncs the environment from `uv.lock` on each call.
Once linked, the skill is available in Claude Code as `/ai-lit-search`.

API keys and email go in `.env` at the repo root, which `litsearch` reads at startup from any directory
(`LITSEARCH_ENV` points elsewhere; variables already in the environment win). `.env` is gitignored. Copy the
template and fill it in your own editor:

```bash
cp .env.example .env && chmod 600 .env
```

- `OPENALEX_API_KEY`: strongly recommended. Without it OpenAlex allows $0.10/day shared per IP (about 100
  searches); a free key gives $1/day of your own.
- `S2_API_KEY`: Semantic Scholar is slow and often rate-limited without one.
- `LITSEARCH_MAILTO`, or `mailto` in `search.toml`: Unpaywall needs it, and Crossref is faster with it.
- `CORE_API_KEY`: CORE full texts.
- `LITSEARCH_CACHE` (default `~/.cache/ai-lit-search`), `LITSEARCH_RETRIES` (default 8) and `LITSEARCH_MAX_WAIT`
  (default 300 s: a longer `Retry-After`, such as an exhausted daily quota, skips the source instead of waiting).
- `LITSEARCH_SKIP_SOURCES`: comma list of sources to leave out of a run (e.g. `s2` while it is rate-limited).
  Cached responses are still used; the skipped calls are reported like any other failed source.
- `pdftotext` (from poppler-utils), for text extraction.

Keys are sent in headers only, never in URLs, so they don't show up in error messages. `.claude/settings.json`
denies Claude Code reading `.env` and running `env`/`printenv`. These rules stop accidents, not a determined
process: anything `litsearch` can read, a shell command can too.

Tests: `uv run pytest`. They're offline; HTTP calls are stubbed.

## What it is

A focused, reproducible literature search on any topic, run by Claude Code through the `/ai-lit-search` skill. It
is generalised from the stolen-vehicle search in `~/projects/personal/stolen-review`.

The code doesn't change between topics. Everything theme-specific lives in one `search.toml` per project:
questions, concept blocks, queries, seeds, triage rules, exclusion codes and extraction fields.

It covers scholarly literature, plus standards and industry practice the skill finds by web search.
It does not search patents.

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
| (query size) | `search` warns when a query has over 25 terms in total and refuses over `limits.max_terms` (default 40): OpenAlex times out (HTTP 504) on large booleans. Split blocks/queries instead. |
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
