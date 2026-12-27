date: 2026-12-27
pr: 581
what: G-0715l (owner, 2026-12-27). The elastic agent pool: a floor of 6 drawable agents per role (a judge by voice), spin up from usable helpers (2 a slice) when a role with demand is short, prime, discard one a slice when idle 3 slices or when the base meets the floor again. State in `.umwayi/pool.json`, never agents.yaml; `agents.load` is the seam. Code: owner stop.
tests: `tests/test_g0715l_pool.py` (fake agents and helpers, scratch roots).
