date: 2026-12-27
pr: 578
what: the e2e39 run and the guide asks G-0403 and G-0404 answered in one pull request: the judge roster comes from the agents file, helper diversity wins in the short case, owner file changes go to an open questions section, approvals write the logbook on the main thread, a first Bedrock 413 swaps the builder at no cost, and the run lines name what they count.
tests: python3 -m unittest tests.test_g0713a_judge_roster tests.test_g0713b_main_thread tests.test_g0713c_try_economy tests.test_g0713d_lines

The e2e39 run on Modal started on PR 577. It proved the end lines, the free restart bound, the 413 recognition and the agent level seat line. It also showed that every judge draw used nine names, one agent per helper, so the amendment votes failed for lack of a seat, that a plan approval from a worker thread was refused by the logbook, and that a 413 sent the same agent three times with a request that grew.

Most lanes have a test that fails on the old code and a live line the next run must show. Some lanes only add a line or a hold: E39-17 adds a line and the re-ask stays. Some items stay open: E39-01 and E39-25 name the size and the limit but nothing shrinks the request, and E39-06 names the holder of a hold but does not shorten it. Guard file logbook.py is changed, so this pull request is an owner stop. The guide asks one and two of G-0404 are not built, by owner order, because they work against automation.
