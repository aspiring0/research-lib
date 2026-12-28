# ResearchLib usability

Implemented and covered by regression tests. See [CLI usage](../README.md#cli).

1. Search merges in provider order and breaks ranking ties by identifier.
2. Text and interactive searches distinguish candidate and display limits and show
   filter-preserving retry commands for failed sources.
3. `rlib search --explain` reports title matches, source ranks and sort behavior.
4. `rlib watch NAME --preview` validates a preset and resolves its journals offline.
