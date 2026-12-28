date: 2026-12-28
pr: 596
what: G-0722b, code map version 2 (owner order 2026-12-28). The map holds per Python file the purpose, defs, imports, imported_by, tested_by and entry flag, plus log_index and flow, by ast with fixed code. New `umwayi/codegraph.py`; `umwayi map show FILE`, `map deps FILE --depth N`, `map where TEXT`. Version 1 files still read.
tests: python3 -m unittest tests.test_g0722b_code_map_v2 tests.test_muse_try_07

A helper can now ask which files a file leans on and which lean on it, and which file prints a log line it sees, without opening the code.

It is like adding the street index and the bus routes to a town map that only had house numbers.
