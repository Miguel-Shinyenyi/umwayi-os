date: 2026-12-29
pr: 605
what: Q-1889 slice 1 of 9, date bomb sweep. The first 50 test modules holding a 2026-12-2x or 2026-12-3x literal were run with the clock moved to six dates; all pass, so no test file changed. Research in docs/research-n13.md.
tests: 50 modules at 6 clocks with an in process clock runner; scratch positive control fails at 2027-02-15 as it should.
