date: 2026-12-15
pr: none
what: Muse Code try 7, step 13: the conflict forecast and the order of the leaves, with `umwayi tree order`
tests: python3 -m unittest tests.test_muse_try_07_order

From the claims and the depends lines of the tree, the new goalorder module groups the draft, vetted and back leaves into waves that may run side by side. Leaves that share a claim form a pair in depends or number order, and a leaf that shares a claim with a queued or building leaf is blocked by that leaf and gets no wave. forecast names each leaf future clash in one line, and queue_order flattens the waves. The tree order command prints the waves, the pairs and the blocked leaves and reads only. A cycle is refused with one fixed word and line, and an empty tree with notree.
