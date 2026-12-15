section: Goal loop
title: What the are-we-there check of the main goal does not cover
number: 460

Step 5 (2026-12-15): goalthere reads one row per bullet or numbered line under `Where this ends` (at most 40, each cut to 200 characters) with the main goal section reader, asks the panel once for `row N|yes/partly/no|proof path|proof test or command|one line` with the rows and the whole map slice as nonce-tagged data, and returns the record of the lines met, the lines not met and the proof. A yes whose proof path is not a file of the map, or has no path, counts as no and is counted as downgraded. When every row is met with proof the record says so in one line and has no `not_met`, so the caller adds no node.

- Rows are bullets and numbered lines only. A row written as prose under the part is not a row, and a file whose part holds no such line asks the panel about nothing and reports every row (none) met.
- Proof is a path in the map. A yes that points at a test run, a command, or a file outside the map still counts as no; a partly with no proof stays partly and is listed unproven, never silently dropped.
- The map is names only. The check compares proof paths with the map file list; it never reads a file and never runs a command, so a stale map proves the wrong files with no warning from this step.
- The panel reply is read after its last nonce line. An echoed prompt never parses as an answer, and a row with no readable answer counts as no without counting as downgraded.
- No command writes. The module reads and writes nothing and starts no helper; the panel is an argument, so a missing or raising panel counts every row as no.
