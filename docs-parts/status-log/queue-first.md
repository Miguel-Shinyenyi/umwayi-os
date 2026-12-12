date: 2026-12-12
pr: 379
what: `umwayi queue first Q-NNNN` puts an open task row first, so `goal next` plans from it before the older rows; `--undo` puts it back. Before this the queue was oldest first only, and the owner had no way to say what matters most. The order is a small file of the root; queue.md is not changed.
tests: `tests/test_queue_first.py`, `tests/test_cli_map.py`.
