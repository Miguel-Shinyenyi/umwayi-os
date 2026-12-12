date: 2026-12-12
pr: 376
what: A project has a main goal. The owner writes `main-goal.md` in the root: what the project is for, where it ends, and context that may grow. When the queue runs low the driver asks the guide "are we there, and what is left"; what is left becomes task rows that `goal next` plans. The question is asked again when the file grows. The file is made in a talk at the owner's terminal: the three panel members say whether the draft can be built, and it is written only when two say yes or partly and the owner types agree. `deploy/maingoal.py`, `Driver.ask_main_goal`; the file is on the never list.
tests: `tests/test_deploy_maingoal.py`; a made up guide, no real one yet.
