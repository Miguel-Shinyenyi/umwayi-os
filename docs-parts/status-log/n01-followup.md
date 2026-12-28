date: 2026-12-28
pr: 599
what: n01: items of the PR 598 audit closed. Q-1870 merge_outside runs after a refusal only pass and a fault keeps the count; Q-1839 the code map is built once per process before a task slice; Q-1817/Q-1843 pin check reads the helper installs of modal_projects.py; Q-1806/Q-1849 the SIGTERM save says its fault; Q-1852/Q-1793 shadow line has no owner compare.
tests: h06_blockers, g0416_task_slice, g0724d_pin_checker, h04_cap_grace_restart, g0699_shadow_no_file_class: each new test fails on the old code.
