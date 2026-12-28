date: 2026-12-28
pr: 597
what: G-0416, the code map in the task prompt. `orient.task_slice` gives a builder the purpose, imports and imported_by of the files its task names (version 2 map; version 1 says no dependency data); `UMWAYI_TASK_SLICE_CAP`. Research `docs/research-h05.md`; deploy sentence in `docs/modal-deploy.md`.
tests: `tests/test_g0416_task_slice.py` (planted two file repo, real map); `tests.test_g0338_orient`, fix try runner and dirty scope modules pass.
