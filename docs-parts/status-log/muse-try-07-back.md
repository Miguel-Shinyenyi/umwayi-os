date: 2026-12-16
pr: none
what: Muse Code try 7, step 18: what a merge, a refusal, or a conflict sends back to the tree
tests: python3 -m unittest tests.test_muse_try_07_back

New umwayi/goalback.py sends one pull request event back to the tree. Merged marks the leaf done and closes each parent whose children are all done up the tree, with the changed ids in the result; a parent with one open child stays. Refused twice, or a conflict, sends the leaf back for vetting with the bounded one line reason on the leaf and in the result, and stop_fix_tries set, so the caller starts no more fix tries; a first refusal waits and changes nothing. A merge clears a stale reason from every node it marks done. Unknown, not-a-leaf, already-done, and unknown kinds change nothing. tree_done is true when every leaf of the current module is done, and next_step answers are_we_there then (run step 5 again), else more. Same event twice gives the same tree, and the input never changes. The loop wiring is not done: no loop file names goalback, and the report names the exact hook points. Docs part 470 and this status part added; built with the project docs command.

It is like reporting each finished errand back to the household list: a done errand is ticked and a finished set closes its heading, a twice refused errand goes back to the list with its reason pinned and no more trips wasted, and when the last errand is ticked the household asks again whether the week goal holds.
