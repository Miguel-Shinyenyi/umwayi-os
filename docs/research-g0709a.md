# Research g0709a: logbook cache held to the file, owner files never merged by the panel

## Purpose

Close guide G-0402 asks 1 and 2 (PR 575 review). Ask 1: the cached tail check `.umwayi/logbook.verified` sits outside the guard record, so a hand that edits an earlier entry and rewrites the record and the cache skipped the full chain check. Ask 2: a test that a pull request touching only an owner file is never merged by the panel.

Flow place: ask 1 is the logbook write under every check and agent run. Ask 2 is the panel merge step (`shadow.judge`, `panel.panel_result`, `panel.never_delegated`, and `deploy/panelstep.py`, which asks `never_delegated` again before it merges).

## Current state

Ask 1. The cache held size, digest of the checked part, newest date and newest Chain value. The fast path compared size and digest only. The Chain value was trusted. A forged cache (digest of the edited file) passed, and the next append wrote over a broken chain. Now `_walk_chain` walks the hash chain of the checked part link by link with hashes only (no parse) and the newest value must equal the cached one. Any doubt gives the full check. The view (`logbook.verify`, `serve`, `up`, `feedback`) never used the cache: it reads and parses the whole file every call. A test pins that.

Ask 2. Outside shadow mode every file of the guide's list was owner's except `queue.md`, which no list named: two accepting judges and green checks merged it. `queue.md` is now `owner_file` in `panel.NEVER`. In shadow mode `never_delegated(shadow=True)` skips all file classes by the owner's order (G-0631, G-0699). Money, secret and publish actions still stop. The new tests pin both.

Guard pin: this repo holds no hash pin of `umwayi/logbook.py` (searched tests, deploy, docs, tools). The pin is the new test module `tests/test_g0709p1_logbook_cache.py`, and the comment in `_walk_chain`.

## Decisions log

- Chose the guide's second option (compare the cache to the file) and strengthened it, because the cache changes on every append and cannot sit under a fixed guard hash.
- Walk of hashes, no parse: keeps the lock hold short (`test_g0705j_logbook_hold` still passes: tail parse at most 2 entries, 20000 entries under 1 s).
- Limit, stated plainly: someone who forges the logbook, the record and the cache AND recomputes every Chain value after the edit still passes. Only an outside anchor (`umwayi logbook anchor`, COUNT:HEX held elsewhere) catches that. Not changed.
- Shadow mode left as the owner ordered. The guide asks that these files are never merged in shadow mode too. That contradicts G-0699 (owner, 2026-12-26). Not changed; pinned by test.

Research (fetched):
- RFC 6962, https://datatracker.ietf.org/doc/html/rfc6962: auditors "efficiently verify the append-only property of updates to their Merkle Trees, without auditing the entire tree", with a consistency proof against an existing tree head. Emulated: a head value (our newest Chain value) checked against the file. Not emulated: Merkle proofs, our chain is linear so a check is O(n) hashes.
- SQLite WAL, https://www.sqlite.org/walformat.html: "The checksums are verified on each frame of the WAL as it is read. The scan stops at the first invalid checksum." Emulated: verify every link, stop at the first bad one.
- git fsck (every object id covers its parents, so a full check walks the graph): unfetched.

## Open questions

- Shadow mode and owner files: keep the owner's order (panel decides after a backup) or restore a hard stop for these files? Needs the owner's word. Recommendation: keep the order, because every other shadow fix assumes it.
- Should the run keep an outside anchor of the logbook (COUNT:HEX at slice start, in the Modal log)? Recommendation: yes, it closes the limit above.
- Live line for the next Modal run: no new line. A fast append still prints nothing; a forged cache shows `hash chain is broken` at the next append.
