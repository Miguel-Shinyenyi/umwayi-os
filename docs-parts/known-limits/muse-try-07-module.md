section: Goal loop
title: What the current module of the main goal does not cover
number: 465

Step 4 (2026-12-15): the file names one current module under `Current module`, and each module of the file is a second level or deeper heading. `current_module` returns the name, or raises ModuleError with `none` (no line or an empty one) or `unknown` (not a heading of a module in the file). `ask` and the talk refuse before any helper runs when the module is bad, and `ask` drops rows of other modules, counted in one line. `module_root` says whether a tree record root title is the current module (`same`, `other`, `empty`).

- Modules are headings only. A module is any second level or deeper heading outside the fixed parts, so a typo in a heading is a new module and a module written only in prose is not one. An `unknown` name stays refused even when a row or a tree names it.
- Rows are matched by text only. A row is of a module when its title starts with the first word of the module name and a colon, or the whole module name sits in its title or text. A row of two modules counts as of the current one when it names the current one too.
- Drops are silent past one line. A dropped row is counted in one line, but the answer that named it is otherwise kept as is, and rows already in the queue are never changed.
- The root check reads no file. `module_root` compares the raw names without regard to case and writes nothing, so a stale file or a stale record gives a wrong word with no warning from this step.
