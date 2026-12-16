section: Goal loop
title: What tree grow, draw and sync with named helpers do not cover
number: 479

Integration B (2026-12-16): tree grow runs the real goalgrow pass with a named guide and two named judges; tree draw queues vetted leaves with the node tail and marks them queued; tree sync sends recorded goals and tasks back through goalback and saves the tree.

- Names come from the command line only. Nothing picks or seats a helper. The guide and the two judges must name three different agents, else one fixed refusal line. Helpers run read only through the same agent run path the main goal talk uses, so the kill switch and the budget checks of that path apply.
- Draw is forecast order with if-not-open. Only vetted leaves of the current module queue, at most the max rows, each with the [node ID] tail; queued ids and held depends lines are skipped. A dry run writes nothing, and a second draw adds nothing.
- Sync maps through the queue row. Each goal maps to its node through the [node ID] tail of the queue row it was planned from, then each mapped task event runs goalback.apply_event. A merged task marks its leaf done, a twice refused one goes back, and the tree says are_we_there when the last leaf is done. The same event twice gives the same tree.
- No loop is touched. Sync never starts, plans, builds or publishes; it reads goalstate files, queue rows and task event logs, applies the mapped events and writes the tree only.

The real pass is `python3 -m deploy.maingoal grow --guide NAME --judges A,B [--max-asks N]`, not `umwayi tree grow`: that command reaches the helper through deploy/shadow._agent_run. It is the same path the main goal talk uses, so the kill switch and the budget checks of that path apply. `umwayi tree grow` with a guide and judges refuses with the one line that names that pass; only --dry-run is shipped in the core, which starts no program itself.
