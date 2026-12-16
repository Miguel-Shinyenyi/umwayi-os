section: Goal loop
title: What sending a merge, a refusal, or a conflict back does not cover
number: 470

Step 18 (2026-12-16): goalback sends one pull request event back to the tree: merged marks the leaf done and closes each parent whose children are all done up the tree; refused twice or conflict sends the leaf back for vetting with the reason and stops fix tries; refused once changes nothing.

- The event is given, never learned. apply_event takes node, queue text, kind, count and reason as arguments; it never reads a pull request, never counts refusals and never asks whether a branch conflicts. The loop must map what it learned to the event, and the exact hook points sit in the step report.
- A first refusal changes nothing. Refused with count below 2 returns wait with an unchanged tree; the caller keeps the refusal count itself, since the tree holds none.
- Parents close whatever state they sit in. A merge writes states directly (the tree is validated for shape, not stepped through the transition table), so a parent whose children are all done goes to done even from draft; a parent with one open child stays.
- Done dominates. A node already done answers already to any later event, and a leaf back for vetting can still merge later when its new try is merged.
- The reason sits on the leaf and in the result. The tree record allowlists one optional node field, reason, checked like every other field (one line, at most 120 characters); result["reason"] carries the same word and result["stop_fix_tries"] tells the caller to start no more fix tries. A merge clears a stale reason from every node it marks done.
- The next step reads the current module tree only. tree_done is true when every leaf is done; next_step answers are_we_there then (run step 5 again), else more. A tree of another module is never mixed in.
