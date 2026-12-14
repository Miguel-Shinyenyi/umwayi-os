date: 2026-12-14
pr: none
what: `goal publish` runs the test files that the `quick` job of CI would run for the branch before it pushes, and a failure goes to the fix loop; `tools.ci_shards check` fails on a shard file whose entries are out of order
tests: `tests/test_quick_before_publish.py` (22), `LayoutTests` in `tests/test_ci_shards.py` (6).

On 2026-12-13 umwayi opened pull requests 399 and 402 and both were red at once. In 399 a merge by git had left two entries of the shard file in the wrong order, and the check of that file did not look at the order. In 402 the docs page was two lines over its cap and a list of command names in a test lacked the new command. The quick job of CI named all three within two minutes, but umwayi learned of them only from GitHub, its own fix try was cut off, and each time a person repaired the branch from outside.

It is like a baker who sends every tray to the shop and hears from the shopkeeper that a loaf is burnt. The shopkeeper only needs a glance, and the baker could take the same glance at the oven door. Now the baker looks first, and a burnt loaf goes back to the bench instead of out of the door. The picture stops being true in one place: the glance at the oven door is only the quick look, and the shop still does the full check.

This change does not run the full test suite before a publish, does not change what CI runs, and does not make a fix try longer. A repo without the CI plan tool publishes as before.
