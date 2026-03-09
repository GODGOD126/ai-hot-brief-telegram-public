# Source Policy

## Goal

Produce a fast Chinese AI digest for a general audience, not a technical research brief.

## Runtime Budget

- Keep the full run under 10 minutes.
- Treat the runtime budget as a maximum timeout, not a mandatory runtime.
- End the script stage as soon as the planned source batches are scanned.
- Prefer low-cost HTTP sources first.
- Use native web search and direct webpage reading in Stage 2.
- Do not use browser MCP tools in the automation-safe path.

## Source Priority

1. Official feeds, X/Twitter core accounts, and major aggregators
2. Google News RSS
3. Major media and discovery feeds
4. Hacker News
5. Reddit

## Collection Model

- Use a single-pass Stage 1 script collection.
- Merge repeated sightings by `story_key`.
- Scan X expansion sources before media expansion sources.
- Treat Stage 1 as candidate-pool construction only.
- Stage 2 must also collect, but only by adding more candidates into the same pool.
- Final ranking happens only after both collection stages are complete.

## Stage 2 Required Actions

Codex must do all of the following after the script run:

- run a fresh live-web search pass
- inspect the pages named in `stage2_web_source_hints`
- read strong story pages directly through native web access
- add Stage 2 findings into the same candidate pool
- only then do the final ranking with both quantitative signals and qualitative judgment
- rewrite final Chinese files with UTF-8-safe editing only; do not use shell redirection or PowerShell `Set-Content`

## Ranking Rules

Use quantitative signals such as:

- `review_score`
- `heat_score`
- `breakout_score`
- `source_count`
- `observed_sources`
- freshness
- source tier

Then add qualitative judgment about:

- whether ordinary readers will care
- whether the story is genuinely fresh
- whether it has already spread beyond a single niche source
- whether it is more suitable for the hot list or the watch list

## Hot Section

Use for `过去 2 小时最值得发的 5 条`.

- Prefer stories published in the last 120 minutes.
- Allow older stories only when they are still clearly hot now.
- Cross-run repeats are allowed when a story is still hot.

## Watch Section

Use for `接下来可能爆的 5 条`.

- Prefer product previews, company moves, platform changes, regulation, lawsuits, interviews, and major-person statements.
- Avoid low-level engineering items by default.

## Exclusions

Exclude by default from the final brief:

- papers
- benchmarks
- parameter-count comparisons
- model training or inference internals
- infrastructure-only optimizations
- developer-only technical updates

Allow exceptions only when a technical item already has clear general-audience spread.
