# Research n50: time wasted on every slice (Q-1938, Q-1940, Q-1941, Q-1950)

## Purpose
From the e2e56 to e2e58 logs: each snapshot tarred 308 MB of session folders the session store already keeps (about 140 s), a pre-loop ran failing warm turns again each slice (8 to 10 s each), `goalfiles.order_map` re-read and re-parsed each plan file on each call, `LogTail` hashed the old prefix of the logbook on each grown read, and `pool.learner_names` read the agents file once per agent. Q-1937, Q-1924 and Q-1935 were found already built in main (n35, n31, n36) and are not touched.

Place in the flow: under every goal. Slice start (restore, pre-loop warm turns, pool pass), the panel and goal loops (order map, builder watch) and slice end (snapshot). No owner step is involved; the fixes only remove waiting.

## Current state
- Q-1938: `snapshot.save(skip_sessions=...)` leaves out the `SESSION_PATHS` folders that `sessionstore.covered_paths` says the store holds (a copy exists, the unit is not waiting for a pass, no file over FILE_CAP). A restore puts the store over the snapshot, so the folder returns. The line of a save says how many folders were left out. State files stay in the tar. The delta never held session paths.
- Q-1950: `LogTail` keeps the last 4096 bytes before the old end (an anchor) and the inode. A grown file is read with a seek from there; the prefix is not read or hashed. Any doubt (another inode, anchor differs, tail does not parse) is a full checked read. The chain check stays with full reads and writers, so a change in the middle of the old text is no longer seen by this reader.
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
- Anchor of 4096 bytes: a full read every N polls (for example every 100) would restore the middle check. Recommendation: add only if a tamper case is seen; writers and the end of run read it in full.
