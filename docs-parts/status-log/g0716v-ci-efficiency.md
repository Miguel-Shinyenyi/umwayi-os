date: 2026-12-27
pr: 583
what: G-0716v (Q-1724, Q-1725, E42-62, E42-63). The nearby run ranks its candidates by relevance (`umwayi/siblings.py`: words of the diff, names, imports, guard; modules that fail on the base left out), runs up to 40 modules in batches of 12 inside the one time cap, and prints `Nearby tests: N of M candidate modules ran, K left out (cap)`. A fix try after a CI failure finds the sibling tests (same helper module or same asserted words), runs them with the failing tests, and its packet says to fix every cause group before the single push. New `UMWAYI_NEARBY_MODULES`.
tests: `tests/test_g0716v_siblings.py`, `tests/test_g0714a_nearby_tests.py`.
