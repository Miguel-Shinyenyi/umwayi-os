section: Goal loop
title: What the panel vote on a goal node does not cover
number: 458

Step 10 (2026-12-15): goalvote lets two judges vote on one node of a goal tree. Each judge reads the node aim and only the slice for the node own areas, nonce-tagged as data, and answers accept or reject with one reason line in the panel verdict shape. Two accepts keep the node with its state unchanged; anything else removes the node with its children and keeps the reason. A text already dropped (title, aim and area, normalised and hashed) is removed at once with the word again: no judge is asked and no vote is spent. The vote row holds the node, the hash, each judge word, the rule word, the accept count and the fixed day; no path and no prompt text. The function reports the judge calls made: 2 for a fresh text, 0 for a seen one.

- The brief names a kept state of vetted-pending. The tree module has no such state (draft, vetted, queued, building, done, back), so a kept node keeps its state and no new state is introduced. A kept draft stays draft.
- Depends lines that named a removed node are cut so the record stays valid. Dropping the root has no valid empty record, so the tree is returned unchanged and the caller treats kept False on the root as dropping the goal.
- A double reject is the only fix; a split is again and a silence is owner, by the panel decide words. A judge that raises or answers nothing readable counts as no answer, never an accept.
- Claims are names only. The vote never reads a file and never checks the map is fresh; a stale map judges the wrong files and no step here warns.
