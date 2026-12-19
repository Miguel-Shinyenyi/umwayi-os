date: 2026-12-18
pr: none
what: an agent in agents.yaml may list `aliases`, old names that still find it, so the helpers can be renamed by their CLI without breaking old goal files, queue rows or rules. New `canonical` in `umwayi/agents.py`; `docs/helper-rename.md` holds the exact edits.
tests: python3 -m unittest tests.test_g0321_aliases tests.test_docs tests.test_generated_files tests.test_merge_main

The owner asked that each helper carry the name of its CLI, so a Claude Code helper has claude in its name and a Muse helper has muse. The live agents file uses a u- prefix. Renaming nine agents in one stroke would break every goal file, queue row and rule that still says the old name, and the logbook cannot be edited because it is a hash chain.

Think of a person who changes their name at the town hall. The registry keeps one record and lists the old name as a former name, so a letter addressed to the old name still reaches them. This change does the same. An agent lists up to four old names. A lookup by an old name finds the agent, and a run is recorded under the new name.

The change resolves aliases where the code reads a name from an old file: the goal run, the plan run, the builder rotation after a repeated fix, the guide rotation and the enforce command. A guide page lists the nine renames, the exact lines for the live files, the order of edits, a check and the way back.
