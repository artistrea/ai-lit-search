# Literature search: TOPIC

This is a focused, useful literature search, not a formal systematic review. The goal is to know what prior work
exists, so we can position OUR WORK and pick methods, metrics and baselines that hold up. Be thorough in searching
and honest in coding; skip formal-review overhead that doesn't serve that goal.

## Background

What we are doing, and why we need the search. One paragraph. Cite the paper(s) that triggered it, if any.

## Questions

- **RQ1.** ...
- **RQ2.** ...

The real question behind them: **has anyone already done X?** A paper that does it matters more than everything else.

## Scope

Include: ...
Exclude, with a short reason: ...
Languages, years (from_year chosen from the age of the field), publication types: ...
Out-of-scope but useful papers go on a side list (decision `S`), not counted.
When unsure from the abstract, keep it for a full-text check (decision `M`).

## Seeds

See `seeds` in `search.toml`. None yet? Then use the seedless bootstrap: scout search → suggested seeds → confirm.

## Searching

Concept blocks and queries live in `search.toml` (`litsearch human-queries` prints them for IEEE/Scopus/WoS).
Automated sources: OpenAlex, Semantic Scholar, arXiv, Crossref; snowballing via Semantic Scholar, OpenCitations and
OpenAlex (references and citations of every seed, then one more round from new core papers).
Human-run sources: list them here (IEEE Xplore, Scopus...). Exports go in `exports/`.

Communities that could have built the idea, each with its own vocabulary and queries: list them here.
Standards and industry practice: web search (ISO, IEC, SAE, AUTOSAR, vendor docs, known tools).
Not searched: patents.

## Full texts

Get every legal open copy first (Unpaywall, arXiv, Semantic Scholar, OpenAlex, CORE, Europe PMC, open publishers,
author pages). Never script downloads from subscription publishers. Ask the human for at most 10 at a time, most
important first, via `out/fulltext_requests.xlsx`; they save PDFs to `pdfs/<record id>.pdf`.

## What to record per included paper

Fields: see `[extraction]` in `search.toml`. Give a page/section for anything coded from full text; `not reported` when absent.

## Outputs (in `out/`)

1. `records.xlsx` + `records.ris`: everything retrieved, deduplicated, with source and query.
2. `screening.xlsx`: screening decisions with reasons, extraction, side list, query log, codes.
3. `findings.md`: counts; answers to each RQ with key papers named; the closest prior work and exactly what each
   does or lacks; methods/metrics/baselines worth adopting; a ranked reading list of 10-15 papers.

Check-ins with the human: after the seeds and queries are set (unless told to run autonomously), at each
full-text request, when `findings.md` is drafted.
