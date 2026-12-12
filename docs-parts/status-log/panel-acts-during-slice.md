date: 2026-12-12
pr: 377
what: The panel acts during a slice. Every two minutes the driver looks whether a pull request's checks ended, or a plan or a question waits with no vote; then the loop ends after the work in hand, the panel acts and the next slice starts. Before this an idle loop sat out the slice. A pull request the merge step refused is not asked about again at the same head.
tests: `tests/test_deploy_driver.py`; GitHub and the panel are made up.
