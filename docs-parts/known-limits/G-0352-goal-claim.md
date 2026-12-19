section: Modal deploy
title: A goal is claimed on the remote before it starts; the encrypted claim note is not built (G-0352)
number: 560

With `UMWAYI_CLAIM=1` (set by the Modal container and the driver) a goal is claimed by pushing `umwayi/claim/G-NNNN` before it starts (umwayi/goalclaim.py). A goal that another side holds ends its run with exit 2 and the cause `claim_held`, moves no state, and the loop may ask again on its next turn, which reads the remote each time. Unverified on Modal: nothing here ran against a real remote. A claim older than 6 hours with no newer task branch commit can be taken over by the other side. Claim branches and their messages (goal id, side, time, run id) are visible to anyone who can read the repo. A failed GitHub call, or a claim message that cannot be read, stops the goal: it is not started.

A goal made on Modal is numbered `G-M0001` onward (the word `UMWAYI_QUEUE_SIDE=M`, G-0353), so a Mac goal and a Modal goal never share a claim name, a branch or a folder. One goal already exists on Modal as `G-0001`, made before this change: its claim name `umwayi/claim/G-0001` stays valid because the Mac side never sets the claim word. If the Mac ever sets it, that one goal would meet a Mac `G-0001`. Branch names are lowercase (`umwayi/g-m0001-t-02`).

The encryption option (`UMWAYI_CLAIM_ENCRYPT=1`) only checks that git-crypt is set up in the repo and then refuses the claim: the encrypted note itself is not built, because git is started with no standard input here and a tree with one encrypted file cannot be made that way. Nothing is ever pushed in plain text when the option is on.
