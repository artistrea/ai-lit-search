---
name: ai-lit-search
description: Run a focused, reproducible literature search on any topic. You set up concept-block queries and run them on OpenAlex, Semantic Scholar, arXiv and Crossref, snowball over references and citations, deduplicate, triage and screen, fetch legal open-access full texts, code the key papers and write findings.md with a ranked reading list. Works with or without seed papers. Use when the user asks for a literature search, related-work survey, "what has been done on X", "has anyone already done Y", or invokes /ai-lit-search. Covers scholarly literature plus standards and industry practice found by web search; it does not search patents.
argument-hint: "<topic or research question> [seed DOIs/arXiv ids/titles] [project dir]"
---

# ai-lit-search

You run a **targeted, useful literature search**. It is not a PRISMA systematic review. The user wants a small set
of papers they can actually read and build on, chosen for their research questions, plus an honest answer to the
real question behind most searches: **has anyone already done this?** Be thorough when searching and honest when
coding. Skip formal-review overhead that doesn't serve that goal: don't hand-screen thousands of records, and don't
ask for 80 PDFs.

Patents are not covered: none of the sources index them. When the question is about novelty, say in
`findings.md` that patents were not searched.

The tool is `litsearch` (repo `~/projects/personal/ai-lit-search`, CLI `~/projects/personal/ai-lit-search/bin/litsearch`).
Everything theme-specific lives in the project's `search.toml`; the code never needs editing per topic. If a
step really needs new code, add it to the repo in a theme-agnostic form. Don't write one-off scripts in the
project.

```bash
L=~/projects/personal/ai-lit-search/bin/litsearch
$L -C <project> <command>      # -C goes BEFORE the command; default is the current dir
```

Read `~/projects/personal/ai-lit-search/README.md` once for the command list and file layout.
`examples/stolen-vehicle.toml` is a complete worked config (5 queries, 12 seeds, 2 groups, priority rules,
custom codes and extraction fields). Use it as the model for a good `search.toml`.

## Phase 0: set up the project

1. **Project dir.** If the user is already in a research project, use a subfolder such as `lit/` or the project
   root, provided it has no `search.toml` of its own. Otherwise ask where. Then run `$L init <dir>`.
2. **Protocol.** Fill `protocol.md` from what the user told you: background, 2-3 RQs, the "has anyone done X"
   question, scope (include/exclude, with one reason per exclusion), languages and years. If a protocol already
   exists (e.g. `CLAUDE.md` says "follow protocol.md"), follow it and derive `search.toml` from it.
3. **Communities.** Before writing any block, list every research community that could have built the idea or
   most of it, and write them into the protocol. An idea often spans fields that never cite each other and use
   different words for the same thing. For example, "learn a program's normal execution and flag deviations" is
   control-flow checking and watchdog processors in dependability, anomaly-based intrusion detection in security,
   side-channel monitoring in embedded systems, and hang detection in systems. Give each community its own
   vocabulary block and at least one query. A single generic "domain AND task" query finds only the community
   whose words you happened to use.
4. **search.toml.**
   - `mailto`: ask the user which contact email to use. Unpaywall needs one, and Crossref is faster with one. Don't invent one or fill it in silently.
   - `from_year`: choose it from the age of the field, not the template's 2000. It filters every API query, and
     older records are auto-excluded in triage (seeds are exempt). If the idea or its ancestors could date from
     the 1980s or 1990s, go back that far; relevance ranking and triage keep the extra volume manageable.
   - **Concept blocks:** one per facet (object/sensor, task, method family, population, outcome), with 5-15
     synonyms each: acronyms, spelling variants, older terms. Add a block in another language if the field
     publishes in it.
   - **Queries:** combine 2-3 blocks each. Typically one "domain AND task" query, one "domain AND method" query,
     one for each special angle in the RQs, and one per community from step 3.
   - **Query size: keep each query at 20-25 terms in total** (sum of its blocks' terms). OpenAlex's search
     endpoint times out (HTTP 504, retried for 15+ minutes per query) on ~45-term booleans, while ~20-term
     queries return in seconds. `check` won't catch this because it sends a one-term query. When a facet needs
     more synonyms, split the block (`EXa`, `EXb`) and the query (`Q1a`, `Q1b`) rather than growing it. More
     small queries is cheap; one large query can stall the whole run. `search` warns above 25 terms and refuses
     above `limits.max_terms` (default 40).
   - **`triage.topic`:** broad, so it only drops clearly off-topic hits.
   - **`triage.priority`:** labels for every feature the RQs care about. The highest weight goes to the
     combination that would answer "has anyone done X".
   - **Exclusion `codes`** and **extraction `fields`:** derived from the RQs. The fields are what you'll record per
     paper, so each RQ needs at least one.
5. Run `$L check`. Note any failing source in the protocol and carry on without it. Semantic Scholar without
   `S2_API_KEY` is slow (5.5 s per call) and often rate-limited. **If `check` shows s2 FAIL (429), run every
   step with `LITSEARCH_SKIP_SOURCES=s2` from the start** (e.g. `LITSEARCH_SKIP_SOURCES=s2 $L search`).
   Otherwise every call waits out minutes of 429 back-off: seed resolution alone took over an hour this way,
   while OpenAlex, OpenCitations, arXiv and Crossref cover search and snowballing fine. Cached s2 responses are
   still used. Say in `findings.md` that s2 was skipped. Run long steps in the background. Without `OPENALEX_API_KEY`, OpenAlex's shared keyless budget runs out after about 100 searches a
   day; if `check` or a step reports that, tell the user to add a free key. Keys live in the
   litsearch repo's `.env` (template: `.env.example`). Never read, print or edit that file or the key
   variables; the user fills it in themselves.
6. Run `$L human-queries`, which writes `out/human_queries.md` with IEEE Xplore, Scopus, WoS and ACM strings. Ask
   whether the user has access to any of them. If so, they run the strings and save the CSV/RIS exports to
   `exports/` as `ieee_Q1.csv`, `scopus_Q2.csv`, etc. Don't block on this; ingest whatever arrives later.

## Phase 1: seeds

**User gave seeds** (DOIs, arXiv ids, titles, PDFs): put them in `seeds` (`ident = "10.x/..."`,
`"arxiv:..."` or `"title:..."`). Add known preprint/journal pairs to `version_links`. Then run
`$L seeds resolve` and check that every title it prints is the intended paper.

**No seeds: bootstrap them.**
1. `$L search --scout`: OpenAlex and Semantic Scholar, top 50 per query, relevance-ranked.
2. `$L seeds suggest`: this ranks **hubs**, works referenced by many retrieved records (the citation centre of
   the topic, often missed by keywords), and **hits**, records found by many queries and sources and well cited.
   It writes `work/seed_candidates.tsv`. Hubs published before `from_year` are kept and marked `[old]` (the
   `note` column). Triage drops them unless they become seeds, so add an old hub as a seed when it is
   foundational work the user's idea builds on or competes with.
3. Read the candidates' titles and abstracts in the TSV (abstracts are cut at 400 characters) and pick **5-10
   seeds**. Its `ident` column is a DOI, `arxiv:`, `openalex:` or `title:` ident, ready to paste into `seeds`.
   `$L show` takes record ids (`R0012`) only; to read a full abstract, run `$L merge` and look the paper up in
   `work/records.json`. Pick:
   - 2-3 recent on-topic method papers closest to the RQs;
   - 1-2 surveys, which are good for reference chasing even if excluded later;
   - 1-2 highly cited classics;
   - one per distinct sub-community, if the topic spans several (e.g. a pursuit-evasion paper as well as an
     ALPR paper).

   Prefer papers with a DOI or arXiv id. Use the hits to sharpen the blocks too: run `$L terms <seed ids>` for
   phrases the seeds use that your blocks lack, and add the good ones.
4. Show the user the proposed seeds with one line each on why. If the user said to run autonomously, proceed with
   them and say so in `findings.md`.
5. Add the seeds to `search.toml`, then run `$L seeds resolve`.

## Phase 2: search and snowball

Run these in the background. They take minutes to an hour, and every HTTP response is cached, so re-running is
cheap and safe.

```bash
$L search                       # openalex, s2 (bulk), arxiv, crossref; add --sources openalex_ta for exhaustive OA
$L snowball                     # references + citations of every seed (S2 + OpenCitations + OpenAlex)
$L ingest                       # whatever human exports are in exports/
$L merge                        # dedup -> work/records.json, out/records.xlsx, out/records.ris
$L triage                       # auto-exclusions + work/to_screen.tsv sorted by priority score
```

Each step rewrites its own `work/raw/<step>.jsonl` and `work/log/<step>.jsonl`, and those logs are the query log.
Record ids (`R0001`) stay stable across merges. If a source fails mid-step, a `.partial` file is left and the
previous good file is kept; re-run the step.

**Standards and industry practice.** While the steps run, use WebSearch for what the scholarly sources miss:
standards (ISO, IEC, SAE, AUTOSAR and the like), vendor documentation and well-known tools that already do part
of the idea. Search with each community's vocabulary. Note each find with its link and the exact part of the
idea it covers. These are not records: they go straight into `findings.md`. Don't search patents; they are out
of scope (see above).

## Phase 3: screen (title/abstract)

Write decisions to `work/screening.txt` (or `screening_r2.txt`, etc.; all `screening*.txt` files are read), one
per line:

```
R0012 I core | proposes X on Y; uses Z metric            # include, group
R0034 M core | unclear if sensors are fixed; full text   # maybe -> full-text check
R0040 X gps | GPS traces, no sparse-sensor angle          # exclude, code from [codes] (+ optional note)
R0108 S gps | IOHMM destination prediction (side list)    # out of scope but useful context
```

- Work down `work/to_screen.tsv` from the top. It's sorted by priority score, and seeds score 100+. Read in
  chunks (`head -n 200`, then the next 200). Screen until the scores fall to the level where nothing has been
  relevant for ~100 records, then stop. Records below that line stay "not screened (below triage priority)" in the
  outputs, and you state that cut-off in `findings.md`. Don't hand-screen thousands of records.
- When unsure from the abstract, use `M`. Records without an abstract and with an on-topic title also get `M`.
- After screening, run `$L terms` (with no ids it uses your `I` records). If it surfaces important missing
  vocabulary, add it to the blocks and re-run `search` → `merge` → `triage`; previous decisions are kept.
- **Round 2 snowball**, once, from newly found core papers:
  `$L snowball --step r2 --from-screening I --groups core`, then `merge`, `triage`, and screen the new
  high-score records. Use `--ids` instead if round 2 would cover more than ~15 papers; pick the most central.

## Phase 4: full texts

1. Shortlist the papers that matter: usually 10-25, most important first, and every paper that might be the
   "already done" one.
2. Run `$L fulltext <ids>` (or `--decision I`). It tries Unpaywall OA locations, arXiv (also by title), the
   Semantic Scholar openAccessPdf, OpenAlex OA locations, CORE (with `CORE_API_KEY`) and Europe PMC, and saves to
   `pdfs/<id>.pdf` with text in `work/text/<id>.txt`.
   - **It never downloads from subscription publishers** (IEEE, Elsevier, Springer, ACM, Wiley…) unless the copy is
     CC-licensed, and never from ResearchGate, Academia.edu or shadow libraries.
   - Don't get around this by fetching those URLs yourself with curl, WebFetch or a browser, even if the machine
     has institutional access. You may look for author homepages, theses or institutional repositories with
     WebSearch, and fetch PDFs that are openly posted there.
3. For papers still missing where the abstract isn't enough, run `$L request R0012="why it matters" ...`
   (at most 10, core before peripheral). It writes `out/fulltext_requests.xlsx`. **Stop and ask the user** to save
   the PDFs to `pdfs/` named by id. Process whatever arrives before asking again. Papers that never arrive are coded
   from the abstract and flagged `[abs]`.

## Phase 5: code and write up

- **Code** each shortlisted paper into `work/extraction.json`, shaped as `{ "R0012": { field: value, ... } }`, with
  the fields from `[extraction]`.
  - Cite a page or section for anything coded from full text.
  - Write `not reported` when the paper doesn't say. Never infer a value from a paper's related-work section, or
    from what "such papers usually do".
  - A criterion counts as *measured* only if the paper reports results for it, not if it merely mentions it.
- Run `$L build` to write `out/screening.xlsx` (sheets: screening, extraction, side list, query log, codes) and
  `$L stats` for the counts.
- **Write `out/findings.md`**. Keep it short and practical:
  1. The bottom line: has anyone done X? Use a table with one row per required piece, showing who has it and how
     far they go.
  2. Counts from `stats`:
     - found, after dedup, auto-excluded, screened by hand;
     - the triage cut-off;
     - included per group, full text read;
     - which sources failed.
  3. Answers to each RQ in a few paragraphs, with the key papers named.
  4. The closest prior work, with exactly what each paper does and lacks.
  5. Standards and industry practice from the web search, with links and what each covers.
  6. Methods, metrics and baselines worth adopting, with the papers that used them.
  7. A ranked reading list of 10-15 papers, with id, link to the local PDF if there is one, and one line each.

  Mark every claim **[FT]** (from full text) or **[abs]** (from the abstract).

**Check in with the user** at three points: after Phase 1 (seeds and queries) unless told to run autonomously, at
each full-text request, and when `findings.md` is drafted.

## Rules

- Report what the search did, including what failed, what was capped (top-N per query) and what was left
  unscreened. A negative finding ("nobody combines A+B+C") is only as strong as the search behind it, so say how
  far the search went. That includes stating that patents were not searched.
- Use only legal sources for full texts (see Phase 4).
- Reach the scholarly APIs (OpenAlex, Semantic Scholar, arXiv, Crossref, OpenCitations, Unpaywall) only through
  `litsearch`. Never call them with curl, WebFetch or ad-hoc scripts: those calls skip the API keys, the cache and
  the query log, and their errors (e.g. OpenAlex's "use a free API key") will mislead you about what `litsearch` is
  doing. If a seed doesn't resolve, try a DOI or exact title in `seeds` and re-run `seeds resolve`; if a lookup
  `litsearch` can't do is truly needed, add it to the repo as a command.
- Keys in `.env` are loaded on every `litsearch` run. Don't blame a failure on a missing key unless `check`
  or the step itself says so; 429/5xx under load happen with keys too.
- On rate limits or 5xx, don't lower `LITSEARCH_MAX_WAIT` or `LITSEARCH_RETRIES`: that makes a busy source get
  skipped rather than waited out. Leave the defaults and re-run the step later (responses are cached).
- Keep bookkeeping light. The spreadsheets exist so the search can be described later. The user's real deliverable
  is `findings.md` and the reading list.

## When a step stalls

Watch long steps with a log tail (a Monitor on `HTTP|FAILED|-> N raw|===`), not by waiting. A healthy OpenAlex
query takes seconds, so **a step with no new record count for 5 minutes is stuck**. Read the log tail, match the
symptom below and fix it right away. Don't let it sit in back-off for an hour.

| Symptom in the log | Cause | Fix |
| --- | --- | --- |
| `openalex: HTTP 504, retrying in 120s`, repeated, while `check` passes | Query too large for OpenAlex's search endpoint | Split blocks and queries to 20-25 terms (see Phase 0); re-run `search` |
| `s2: HTTP 429` on almost every call | Semantic Scholar rate limit (no or pending key) | Re-run with `LITSEARCH_SKIP_SOURCES=s2`; note it in findings |
| `Retry-After ... exceeds ...s (daily quota used up?)` from openalex | Real budget exhaustion, or a lowered `LITSEARCH_MAX_WAIT` | Restore the default wait; if `check` also fails, the daily budget is spent: tell the user |
| A seed shows `S2=- OA=-` | Title didn't match (common for USENIX papers without a DOI) | Use a DOI or the exact title; otherwise let search/snowball find it |

Stop a stuck background step with TaskStop on its task id (you may not be allowed to `pkill`), fix the cause,
and re-run. The cache makes this cheap.
