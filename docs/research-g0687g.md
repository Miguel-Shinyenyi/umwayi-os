# Research G-0687g: merge order across goal pull requests, and import order for JS, Go and Rust

## Purpose

Owner flow step 4: when several goal pull requests are open, they merge in module order, core up, and a goal that another goal's files depend on merges first. Q-1373 makes that order explicit with one fixed log line per decision. Q-1372 extends `goalfiles.order_map` beyond Python imports, so a JS, TS, Go or Rust project gets the same order.

## Current state

- The code never runs a merge word. The panel or the owner merges. What the loop decides is which open pull request it looks at next: `goalci.one_of` (umwayi/goalci.py:507) took the open pull requests in turn by pull request number, which is the order they were opened, not the order of the modules. The CI step (`goalci._step`) and the main merge step (`goalloop._main_merge`, via `one_of`) both use it.
- `goalfiles.order_map` (umwayi/goalfiles.py:310) already knows which goal reads files that another goal changes. `earlier_files` and `parallel_blocker` use it to start and publish goals. Nothing used it for the merge side.
- A pull request whose base moved got main merged in only when it conflicted or was red (`goalloop._behind_and_stuck`, umwayi/goalloop.py:1228). A behind pull request with CI still running was awaited on the old base.
- `goalfiles._imports` read `.py` files only, so `order_map` gave a JS, Go or Rust project no order.

## Decisions log

1. `goalfiles.merge_order(root, goals)` returns the goals in merge order: a goal after the goal `order_map` says it depends on, otherwise by goal id. `goalci.by_merge_order` sorts the entries of the open pull requests with it, and `one_of` takes them in that order. Source: a GitHub merge queue lands its entries in a fixed order and a stacked set is queued in the correct order, [merging a pull request with a merge queue](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue).
2. `goalci.merge_notes` says one fixed line per goal pull request (`goalfiles.merge_line`): `Merge order: pull request #N of goal G merges first ...` or `... waits for goal H: it reads FILES, which goal H changes; ...`. It is said once per place in the order (`goalci.once`) and never when only one goal is open.
3. A pull request that is behind main with unfinished CI counts as held in `_behind_and_stuck`, so the main merge step merges main into its branch before its CI is awaited. This is the base moved rule of a merge queue: each entry is tested on the latest base plus the entries ahead of it ([same source](https://docs.github.com/en/pull-requests/how-tos/merge-and-close-pull-requests/merging-a-pull-request-with-a-merge-queue)). The step that merges main into the branch is the existing one (no new git word). `goalsync.take_main` is not called from the CI step: it only fast-forwards the root's own `main` and already runs before every task start (umwayi/goalloop.py:3642). I read the task text as "main is taken in first", which is the branch merge.
4. `goalfiles._imports` reads JS and TS (relative `import`, `export ... from`, `require`), Go (quoted paths of `import` below the `module` line of go.mod, as a folder entry) and Rust (`mod name;`, `use crate::a::b`) with regular expressions over the file text. No parser, no subprocess, no network. A build graph is made by static import analysis, and a missed edge only makes an order, never a block: [Nx mental model](https://nx.dev/docs/concepts/mental-model).

Tests: `tests/test_g0687g_merge_order.py`. One fake project per language.

## Open questions

- The merge itself stays with the panel or the owner. The loop does not hold back a merge of a later goal; it only looks at and reports the pull requests in order. A hard gate (a required status check that fails until the earlier goal merged) needs a change to `.github/` and is an owner decision.
- Go imports of packages outside the module path, Rust `use` of a workspace crate and JS path aliases (tsconfig paths) are not resolved. Only the imports that name a file or folder of this repo are read.
- Rust `use crate::a::b` names `a/b.rs`, `a/b/mod.rs` and each prefix; a `use` of an item inside a file (`use crate::a::item`) adds a path that does not exist, which is harmless.
