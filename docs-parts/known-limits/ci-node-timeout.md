section: CI (G-0142), found while waiting on PR 276
title: A Node test can hang once; the node job now stops after 15 minutes, and the hanging test is not yet known
number: 348

On 2026-12-07 the node job of run 47912507808 (PR 276) printed passing tests up to the client tests (about line 114 of its log, "the word token forgets the token") and then nothing for 1 h 17 min. A normal run takes 3 to 4 minutes. PR 276 changed no file under `ui/` or `site/`. The owner cancelled it and a re-run passed in about 4 minutes, so the hang has not repeated.

- The cause is not found. It may be a Node test that leaves a handle, a server or a timer open, or a stalled runner. If it hangs again, the next test after the last printed line is the first to run alone with `node --test --test-timeout`.
- Since this limit, `timeout-minutes: 15` ends the node job. A hang then shows as a failed node check after 15 minutes, not as a check that runs for hours. A re-run is still a person's choice.
