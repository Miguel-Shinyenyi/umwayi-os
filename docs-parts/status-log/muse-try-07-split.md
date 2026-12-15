date: 2026-12-15
pr: none
what: Muse Code try 7, step 9: split a goal node that is too large for one pull request, with children of one area each
tests: python3 -m unittest tests.test_muse_try_07_split

A node that claims more files or more areas than one pull request holds is split before anyone builds: the panel gets the node aim and only the slice for the node own areas, and answers one line per child with one claimed area each, so the context narrows as the tree deepens. A node at depth 4 that still does not fit is named for the open questions file with no children added, and an answer with nothing usable leaves the tree unchanged with no second call.

It is like cutting an oversized parcel into letter sized envelopes, one street each, and sending the one that still does not fit at the last counter to the questions desk instead of the queue.
