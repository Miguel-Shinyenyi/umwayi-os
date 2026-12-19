section: Helpers
title: The design tool code only builds text and checks it; no helper config is written, no goal uses a tool and no add command has been run (G-0342)
number: 549

`umwayi/designtools.py` builds the argument list that adds a design tool to a helper, but nothing runs it and nothing writes a config file, so a helper has no tool until the owner says go and a later change does it. Every list comes from the helper's own help text, read once on 2026-12-19, and none has been run; a flag may differ in another version. Kimi has no way to add a server, so it gets no design tool. A UI goal is marked only by a `UI:` start of its text, and no planner or runner reads the mark yet. The acceptance list is parsed but nothing checks a screen against it. The vendor numbers and endpoints are the owner's notes, not checked against a vendor page.
