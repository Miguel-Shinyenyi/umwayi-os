date: 2026-12-26
pr: 577
what: the e2e38 run and the guide asks G-0402 answered in one pull request: seats and benches rotate by agent when helpers run short, the already_done loop and the 413 misread end, the plan approval refusal names its cause, gap rows carry the stuck task, the run end lines print before the kill, and the logbook lock names its holder.
tests: python3 -m unittest tests.test_g0711a_slice_end tests.test_g0710s1_agent_rotation tests.test_g0710a_already_done

The e2e38 run on Modal started on PR 575. It proved the panel, the usage limit swap with hand over, goal creation from gap rows and the first pull request the run opened itself. It also showed that every plan approval ended in a refusal that named a terminal, that builders reported the work done without a change for hundreds of units, that the end lines never printed because the container killed the driver, and that all amendment votes failed for lack of two helpers.

Every lane has a test that fails on the old code and a live line the next run must show. The seats now rotate by agent when fewer helpers than seats are free. The logbook cache check, the owner file class and the guide asks G-0402 one to six are in. Guard files logbook.py and panel.py are changed, so this pull request is an owner stop.
