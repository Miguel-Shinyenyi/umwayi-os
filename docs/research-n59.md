# Research n59: the seed survives a preemption

## Purpose

e2e60: the container was preempted 23 s after `seed staged, 12 files`. The restart restored the older snapshot, `seed/.applied` was already on the Volume and `.again` was gone, so nothing was staged again. The seed was lost (Rules: 121 rules, not 128). The same happened in e2e59 when the run was killed before its end snapshot (Q-1972). The marker that stops a re-stage must be written only after the placed files are in a snapshot that reached the Volume.

## Current state

- `deploy/seed.py` `apply` stages `seed/` into `<home>/.seed` and no longer writes `.applied` or drops `.again`. It writes `<home>/.seed-pending` (`staged=N`, `again=STAMP`, `placed=0`). The note sits in the home, so a snapshot carries it.
- `seed.place` (driver `prepare`) sets `placed=1` after the files are in the root.
- The next start (`apply(..., restored=True)`, container passes it when the home came from a snapshot) finds `placed=1` in the restored home. That home is the proof that the snapshot holds the placed files. Only then it writes `.applied` and drops `.again` (only when `.again` is the one seen at stage time, by mtime and size). One line: `Seed: staged N files, applied, marker written (the restored snapshot holds them).`
- A restored home with no note (older snapshot) stages again. Staging twice is safe: `place` never overwrites a file that is there, and the `.again` files (REPLACE_NAMES, REPLACE_TRACKED) are replaced again, with `_same` leaving an identical file alone. A warm container (home not wiped, so no restore; `container.py` restores only when `home/root` is missing) is proved by the newest snapshot of the Volume: when it is whole and holds the note with `placed=1`, the marker is committed at once (the end snapshot of the last slice reached the Volume), so an edited rules.yaml is never replaced. The end snapshot can fail (`snapshot_not_saved`, exit 2): then there is no proof, the warm home keeps its placed files and edits, stages nothing and tries the commit again at the next start.
- `deploy/shadow.py` `roster_left_out` reads the closed list from `roleseats.rules_closed` directly.
- Flow: this sits in the boot step before the loop (seed, then the main goal hook, goals). It makes the seed step survive a preemption without the owner running `.again` again.

## Decisions log

- Emulated: write ahead logging, the change is durable before the commit record says so (https://www.postgresql.org/docs/current/wal-intro.html, fetched: "changes to data files ... must be written only after those changes have been logged"). Here the placed files and the note go into the snapshot first; the Volume marker is the commit record, written after.
- Emulated: Modal's own advice for a restarted Function, make the work retryable (https://modal.com/docs/guide/preemption, fetched: Modal will "gracefully terminate the Function and restart it on the same input"; the page keeps no state for you). Idempotent staging is that advice.
- Emulated: commit mark as the point of commitment, recovery treats work without one as absent (search result on SQLite WAL, not fetched as a page: unfetched).
- Not emulated: a checksum of the note (the snapshot already has its own sha256 file).
- Chosen against: a home marker as the only marker. The owner's `.again` file is on the Volume; a lost consumption would replace rules.yaml every slice and clobber amendments.
- Chosen against: writing `.applied` in `SliceSnapshots.save`. A tar can read the home before `place` ends. The restored note is the proof instead, and no container code besides one argument changed.
- Cost: the marker is written one start later than before (the start after the slice). Until then `.again` stays on the Volume.

## Open questions

- Should the owner see `.again` still on the Volume during the slice? Recommendation: no change; the line at the next start says it was consumed.
- The e2e60 `not_eligible` words for the Bedrock readers: the fixture says `rule_refused` on the old code too. Recommendation: after the next run, if a reader still says `not_eligible`, add a word for the filter `roleseats.fits` (role) in `roster_left_out`; the cause is then not the rules.
