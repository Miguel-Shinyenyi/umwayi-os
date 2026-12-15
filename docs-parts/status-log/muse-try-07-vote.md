date: 2026-12-15
pr: none
what: Muse Code try 7, step 10: one vote per node by two judges, with the judges rule and the vote record
tests: python3 -m unittest tests.test_muse_try_07_vote

Two judges read the node aim and only the slice for the node own areas, and answer accept or reject with one reason line. Two accepts keep the node with its state unchanged; anything else drops it with its children and keeps the reason. A dropped text voted again is dropped at once with the word again: no judge is asked and no vote is spent.

It is like asking two readers to keep or cut one card from a stack: both must say keep, and a card once cut stays cut without a second reading.
