# ResearchLib usability proposals

Planning only. Keep the default compact response, seven MCP tools and stateless operation.

## 1. Make repeat searches reproducible

`SearchService.search` collects provider batches in completion order. `merge_records`
starts each group with the first record. Check for changes in metadata or tie ordering
by varying response delays against identical fixtures. If confirmed, merge in stable
provider order and use a stable ID to break remaining ties. Require identical compact
and full responses across all tested completion orders.

## 2. Make incomplete searches actionable

The service distinguishes display limits and candidate truncation. In the CLI and
interactive results, explain which limit applied, which providers failed, and how
to retry only failed sources with the original filters. Offer a larger limit only
when more ranked results are available and the 100-result cap permits it.
Test empty, partial, capped and successful responses without extra network calls.

## 3. Explain matches on demand

Use the existing ranking components to show matched title terms, source ranks and
a short explanation of how the selected sort affects results. Keep compact output
unchanged. Verify that citations affect citation sorting only and that explanations
never expose missing abstracts as evidence.

## 4. Simplify recurring journal checks

Add a local validation and preview mode for watchlists. Show resolved journals,
sources, date window and query before fetching. Identify unknown fields and invalid
identifiers with the config path and a suggested fix. Test a user override and
a misspelled venue without contacting providers or storing search history.
