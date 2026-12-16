section: Goal loop
title: What the terminal talk that turns an idea into a tree does not cover
number: 469

- The panel is one answer per round. The talk asks one panel member each round and reads only the tagged lines with that round nonce; an untagged line or a line with another nonce is not read, and a round with no readable answer still spends the round.
- The owner text is data with a bound. Each owner line is cut to a fixed length and carried between nonce-tagged data markers; a line the terminal cannot read counts as stop, and an empty line counts as stop too.
- Agree builds from the latest answer only. Earlier rounds shape the talk but only the latest parsed answer proposes goals; a goal proposed earlier and dropped later is not built.
- Clear no never becomes a goal. A proposed goal marked clear no is raised as an open question line and is never added to the tree, even when it would pass the vet.
- The vet sees only what the caller passes. Every new leaf is vetted with the caller vet arguments (open and recent claims, guards, limits, own); what the caller does not list never refuses, and a leaf that still fails stays in draft unless the owner drops it, so nothing unvetted is returned as vetted.
- A proposal out of tree shape is left out. A goal whose area sits outside the root area or breaks another tree rule is reported with the rule word and skipped; the talk agrees on the rest.
- The tree talk asks the first panel member. The `tree=True` path of the main goal talk builds one map and reads one tree, asks the first named member each round, and writes the tree file only on agree; without agree the file keeps its bytes.
- No command writes. The module starts no helper, writes no file and keeps no history; the open questions live in the returned record, not in a file.
