section: Goal loop
title: What one grow pass from a main goal to a vetted tree does not cover
number: 471

Integration A (2026-12-16): goalgrow runs one pass from the main goal file to a saved tree with vetted leaves, asking the panel through the injected ask and writing the tree and one small state file only.

- One module per pass. The pass reads the current module of main-goal.md and adds proposals under the tree root it names for that module; a tree of another module is never mixed in, and a main goal with no readable module stops the pass before any ask.
- The same key asks nothing again. The pass is keyed on the main goal text, the tree and the gathered evidence, the step 8 key; a repeat pass with the same key returns at once with no ask. Proven rows are kept by area hash, so an area whose code did not change is not asked again.
- The pass never queues, plans, builds or publishes. It adds draft nodes, splits what is too large, vets before any judge, votes, attaches integrity counts and marks kept leaves vetted in forecast order; the queue, the plan and the build belong to later steps.
- A refused leaf never reaches a judge. The deterministic vet drops refusals first; a judge that errors or answers unreadably counts as no answer, so the node is dropped with its reason kept in the summary.
- A stopped pass still saves. A bound on asks per pass caps the panel calls; an ask that raises, or a pass that reaches the bound, still writes the tree it holds, so the record on disk stays valid.
