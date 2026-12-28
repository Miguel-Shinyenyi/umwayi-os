date: 2026-12-29
pr: 604
what: Code map gets the flow. Call graph (callers by name, capped), ordered run phases, data files written and read, callers in the task slice, five calls in a weak summary, map rebuilt when the head moves (`_MAP_BUILT` stamp), run history trimmed to 400 lines past 800. Files `umwayi/codegraph.py`, `umwayi/codemap.py`, `umwayi/orient.py`, `umwayi/goalfix.py`.
tests: `tests/test_n10_code_map_flow.py`, `tests/test_g0722b_code_map_v2.py`, `tests/test_g0416_task_slice.py`, `tests/test_g0338_orient.py`.
