section: Modal deploy
title: A goal is claimed on the remote before it starts; the encrypted claim note is not built (G-0352)
number: 559

With `UMWAYI_CLAIM=1` (set by the Modal container and the driver) a goal is claimed by pushing `umwayi/claim/G-NNNN` before it starts (umwayi/goalclaim.py). A goal that another side holds ends its run with exit 2 and the cause `claim_held`, moves no state, and the loop may ask again on its next turn, which reads the remote each time. Unverified on Modal: nothing here ran against a real remote. A claim older than 6 hours with no newer task branch commit can be taken over by the other side. Claim branches and their messages (goal id, side, time, run id) are visible to anyone who can read the repo. A failed GitHub call, or a claim message that cannot be read, stops the goal: it is not started.

The goal ids of the two sides are numbered apart, so a Mac `G-0001` and a Modal `G-0001` are different goals under one claim name. Today only Modal sets the word, so they do not meet. A goal id side letter, like the one queue rows now carry, is the fix and is not built.

The encryption option (`UMWAYI_CLAIM_ENCRYPT=1`) only checks that git-crypt is set up in the repo and then refuses the claim: the encrypted note itself is not built, because git is started with no standard input here and a tree with one encrypted file cannot be made that way. Nothing is ever pushed in plain text when the option is on.
