date: 2026-12-11
pr: none
what: A design note for a review queue, nothing built: `docs/review-queue-design.md`. Up to two tasks of one root sit in review in a fixed order, the second may not become ready until the first is merged, and then main is merged into it through the existing catch-up merge. Each of ten rules has a spec line and a planted fault. The window is an owner setting in `umwayi.json`, default 1.
tests: none new; the docs tests (the four parts, the links, the line count).

The note is docs only and builds nothing. It reuses `goalpush.merge_open` and does not write a second merge path.
