section: Goal publish
title: What one pull request at a time does not cover
number: 431

- Only `goal publish` looks at pull requests from outside. The outside builder keeps its side by its own rule (it opens one only when none is open); nothing in the repository stops a person from opening a second.
- Both sides read the list and then open. Two that read it in the same moment can both open one. Nothing holds a lock between the read and the open.
- A pull request from outside that stays open holds back every publish of umwayi for as long as it is open. umwayi goes on building; the work waits in review, not published.
- A task whose own pull request is open still pushes its fix while one from outside is open, so two can be open for that time.
- The repair steps (CI, conflict, ready) and the panel do not look at a pull request from outside. Who opened it merges it.
- None of this ran against GitHub: `gh` is a double in the tests.
