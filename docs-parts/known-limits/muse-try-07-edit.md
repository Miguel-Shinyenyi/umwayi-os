section: Goal loop
title: What the in place edit of a tree that exists does not cover
number: 467

Step 16 (2026-12-15): goaledit changes the named nodes of a tree that exists in place, and the talk with existing=True applies only the named proposals on agree.

- One change names one node. A change dict carries an id plus only title, aim, area, checks and depends; a change with no id, an unknown id, a key outside that set, or a change the tree refuses reports its word and changes nothing.
- Only draft, vetted and back move, plus queued with the flag. A changed leaf in those states goes back to draft for vetting and keeps its id; done is done and never changes, and a node in building is never pulled.
- Waiting changes are kept, not applied. A change to a building node, or to a queued node without queued_ok, reports waits and is kept in waiting; release_waiting retries each kept change and returns only the ids applied, so entries that still wait stay with the caller.
- The talk names the round. The record named list joins the ids carried by the latest panel answer nodes with the ids typed as change id in the owner lines of the last round; earlier rounds do not count.
- Existing agree skips the vetting loop. Named clear yes proposals become in place changes, the rest are dropped and counted, and a changed leaf stays in draft for a later vet, so every other node keeps its bytes.
