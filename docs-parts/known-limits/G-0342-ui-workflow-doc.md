section: Helpers
title: The UI workflow with design tools is a design page only; no real tool was called and every vendor number is unverified (G-0342)
number: 547

The page `docs/ui-workflow.md` designs a goal of kind `ui` that uses the goal creation path and the shadow mode path with five free design tools as extra helpers. Nothing is built: there is no kind `ui`, no acceptance list parser, no helper wrapper and no check script. No real tool has been called.

The credit numbers and endpoints come from the owner's notes and were not checked against a vendor page. Four of the five tools use a browser sign in that a Modal worker cannot do, so the first lane is the owner's machine, and whether a copied login folder keeps a tool signed in on Modal is unverified. Whether each tool prints a usage limit line that `umwayi/usagepause.py` recognises is unknown, so a tool that runs out of credits may look like a failed run. A design tool makes screens and never judges them: the panel judges stay the existing CLI helpers.
