date: 2026-12-12
pr: 375
what: The builders of a project take turns. The projects file takes `builders`, a list of agent names; when the panel approves a plan, the builder is the name after the last approved goal's builder. Before this the panel approved every plan with the last builder, so one helper built every task. `goal approve` still decides: a builder it refuses is passed and the next is tried.
tests: `tests/test_panel_approves.py`, `tests/test_deploy_projects.py`; fakes only.
