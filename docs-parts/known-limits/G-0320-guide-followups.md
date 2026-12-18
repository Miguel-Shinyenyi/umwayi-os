section: Modal
title: A run nobody marked is treated as carrying a user's text, and a probe is not counted by the budget governor (G-0320)
number: 532

A helper run through `shadow._agent_run` that does not say whether its prompt carries a user's text is treated as if it did: no free route is seated for it. The judges of a pull request are marked as code and may be seated on a free route. The merge step of `deploy/panelstep.py` still passes `shadow._agent_run`, so it counts as unmarked until that default is changed to `shadow._code_run`, an owner file. If the seat code fails, a run with a user's text starts nothing and prints one fixed line; a run marked as code runs the named helper as before.

`modal run deploy/modal_projects.py::probe_routes` uses the owner's subscription requests and the budget governor does not count them. Its worst case is 7 CLIs, 4 model tries each, 60 seconds each, 28 minutes. It prints that before it starts. It deletes the scratch homes of any earlier run first, but a container that is killed keeps its copies of the logins until its disk goes.

The `PYTHONPATH` layer of the Modal image is read as data in tests, but only a real slice on Modal shows that a container can load the project function. The `sys.path.insert` lines in the functions of `deploy/modal_projects.py` stay until that slice has run.

The shard seconds of seven test files are local wall times of three runs, not times from the CI shard reports.
