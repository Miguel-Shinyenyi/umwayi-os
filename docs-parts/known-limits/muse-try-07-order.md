section: Goal loop
title: What the leaf order of a goal tree does not cover
number: 453

Step 13 (2026-12-15): plan_order groups the draft, vetted and back leaves into waves from their claims and depends lines. Leaves with no claim in common and no depends path between them share a wave. Leaves that share a claim form a pair (earlier, later): the depends line sets the direction when there is one, else the lower id in number order (1.2 before 1.10). Waves are the layers of a topological order of the depends lines and the sharing order, each wave in id order, so a wave never holds two leaves that share a claim and never holds a leaf before a leaf it depends on that is also ordered. A leaf that shares a claim with a queued or building leaf is blocked by that leaf id and gets no wave. A leaf is also blocked when a leaf it depends on, directly or through a chain, has no wave before it. A depends on a queued or building leaf blocks it by that leaf id, and a depends on a blocked leaf blocks it by the nearest blocked leaf id. A depends on a done leaf never blocks. forecast names, per ordered leaf, the other ordered leaves it shares a claim with, and queue_order flattens the waves.

- Claims are names only. The order compares claim text with the vet overlap check; it never reads a file and never checks the map, so a claim that names nothing still orders.
- Pairs see ordered leaves only. A claim shared with a node that has children is not a pair, and a depends line excuses nothing: it sets the direction of the pair instead. A done leaf neither blocks nor joins the waves.
- Blocked leaves get no wave and no direction. A blocked leaf still appears in pairs, but the waves order only the leaves that are free to run.
- Two refusals only. A cycle through depends, or through the sharing order together with depends, is refused with the word cycle; an empty tree is refused with notree. Each refusal is one fixed line that names no path and no title.
- No command writes. `umwayi tree order` reads the tree and prints the waves, the pairs, the blocked leaves and the free leaves; a missing tree prints one line.
