date: 2026-12-28
pr: 596
what: G-0724c, Q-1813 and Q-1805. A vibe session is made again in the folder of the run (`vibe` in `FOLDER_PLATFORMS`). The judge probe records its outcome per slice (`.umwayi/judge-probe.json`); a tester, guide or judge seat is not drawn for a helper whose probe did not pass in this slice, with one line per slice. Live lines: `Seat u-vibe is skipped as tester: probe not passed (WORD)` and `Judge probe: vibe ...`. Q-1805 is an open question.
tests: `tests/test_g0724c_seats.py`; fakes only. Research: [research-g0724c.md](research-g0724c.md).
