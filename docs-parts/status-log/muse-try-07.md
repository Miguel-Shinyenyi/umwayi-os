date: 2026-12-15
pr: none
what: Muse Code try 7, step 1: the code map that leads the planning of a goal, built with fixed code and no helper
tests: python3 -m unittest tests.test_muse_try_07

A helper planned work with little view of the code, and the panel saw the plan late. Now the panel gets a map of the code first. One command walks the files git tracks and writes one record: one area per folder that directly holds files, each file with its language, size, test files and the rules answer for a builder writing it.

The test files come from a small ladder: a given test map first, then tight name matches (the full path, the module import, or the test marked name), then the test files of the same folder. A test file is one whose own name carries a test mark; helpers in test folders do not count. At most twelve tests are listed per file, with the real total beside them. The rules answer asks what a builder of the project may write in a task; the record names that builder, or null. The map knows only tracked files, and a test found by name may not really cover the file.
