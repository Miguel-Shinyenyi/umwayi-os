# Research n50: time wasted on every slice (Q-1938, Q-1940, Q-1941, Q-1950)

## Purpose
From the e2e56 to e2e58 logs: each snapshot tarred 308 MB of session folders the session store already keeps (about 140 s), a pre-loop ran failing warm turns again each slice (8 to 10 s each), `goalfiles.order_map` re-read and re-parsed each plan file on each call, `LogTail` hashed the old prefix of the logbook on each grown read, and `pool.learner_names` read the agents file once per agent. Q-1937, Q-1924 and Q-1935 were found already built in main (n35, n31, n36) and are not touched.

Place in the flow: under every goal. Slice start (restore, pre-loop warm turns, pool pass), the panel and goal loops (order map, builder watch) and slice end (snapshot). No owner step is involved; the fixes only remove waiting.

## Current state
- Q-1938: `snapshot.save(skip_sessions=...)` leaves out the `SESSION_PATHS` folders that `sessionstore.covered_paths` says the store holds (a copy exists, the unit is not waiting for a pass, no file over FILE_CAP). A restore puts the store over the snapshot, so the folder returns. The line of a save says how many folders were left out. State files stay in the tar. The delta never held session paths.
- Q-1950: `LogTail` keeps the last 4096 bytes before the old end (an anchor) and the inode. A grown file is read with a seek from there; the prefix is not read or hashed. Any doubt (another inode, anchor differs, tail does not parse) is a full checked read. The chain check stays with full reads and writers, so a change in the middle of the old text is not seen by one seek read. n55 (N1) bounds that: see the next item.
- n55 (N1), what forces the full checked read (`read_checked`, which raises on a tamper or a broken chain): (1) no earlier read, or the stat moved during it; (2) no file; (3) a symlink or not a regular file; (4) link count not 1; (5) another inode; (6) not longer than before; (7) the last 4096 bytes before the old end differ; (8) the new bytes do not start with a new entry, do not decode or do not parse; (9) the first new row's Chain value is not `chain_value(last known value, its text)`, a later new row breaks the chain, or chain lines appear or vanish against what is known (the last value is the newest `- Chain:` line in the anchor; none in the anchor while rows are chained is a doubt); (10) every 20th read of one `LogTail` (`FULL_EVERY_POLLS`). Also forced: the first read of each watch (every task run and slice start) and `read(full=True)` when the watch ends (the end of each task run, `_Run.watch`).
- n55 (N1), the bound on a tamper before the anchor: a row edited before the last 4096 bytes, then a valid row appended, is invisible to items 1 to 9. Item 10 makes the full read come at most 20 polls later, and one poll is `REFUSAL_POLL_S` (15 s), so at most 300 s after the edit; the end of the task run reads in full at once. `tests/test_n55_logtail_bound.py` pins this: the full read raises on that file, the seek reader does not at the first poll, and the 20th read raises. The guard file `umwayi/logbook.py` is not changed.
- Q-1950: `pool.learner_names` reads rules and the agents file once (`roleseats.rules_yes`) instead of once per agent.
- Q-1941: `goalfiles._imports` memoises each file by root, path, mtime and size (and go.mod for Go files).
- Q-1940: `orient` keeps `.umwayi/warm-held.json`. A needs_rule failure holds that agent until the hash of rules.yaml changes. A usage_limit failure holds every agent of that helper for 6 hours. A warm turn that runs clears it. A skipped agent is still marked stale, so its next start gets the full orientation.
- Not built: the 54 s step between `Copilot check` and `Hermes: N state files placed` (lines 38 to 39 of e2e58). By code order it is `chown -R` of `/opt/hermes` in `hermes_handoff` (deploy/container.py). Not proven: no live timing.

## Decisions log
- Emulated: Filebeat keeps the offset of the last line read and reads only new lines (fetched, https://www.elastic.co/guide/en/beats/filebeat/current/how-filebeat-works.html: "The state is used to remember the last offset a harvester was reading from and to ensure all log lines are sent."). Not emulated: a persisted registry file; the watch lives one run.
- Emulated: restic skips a file whose metadata matches (fetched, https://restic.readthedocs.io/en/stable/040_backup.html: "a file is considered unchanged when its path, size and modification time match"; on Unix inode and ctime too). The import memo uses path, mtime and size.
- Usage limit hold of 6 hours: a free tier limit resets in hours; the warm turn is optional.

## Open questions
- Hermes chown: recommendation, chown only `/opt/hermes/home` and the files the helper writes, or chown at image build with a fixed uid. Needs one timed Modal run to see the real cost first.
- Anchor of 4096 bytes: closed by n55 (a full read every 20 polls, at each watch start and at each task run end).
