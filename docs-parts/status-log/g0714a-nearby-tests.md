date: 2026-12-27
pr: 580
what: G-0714a (owner order). After the builder step of a build and of each fix try, umwayi runs the tests nearest the change in one process (text pins of removed strings, pin tests, the CI plan, at most 12). A test that passes on the base and fails on the branch fails the try with `nearby_tests`. The builder prompt names the text pins. Code: owner stop.
tests: `tests/test_g0714a_nearby_tests.py`.
