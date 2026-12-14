section: The panel
title: What the check for a taken known limit number does not cover
number: 429

- It compares with the `origin/main` the root last fetched. A merge to main since then is not seen until the next fetch (the driver fetches at each slice start), so two merges inside one slice can still clash.
- Only known-limits numbers are checked. Two pull requests that are each green alone and break main together in another way (one renames what the other calls) are not seen. A full commit queue would test each entry on the tip it lands on; this does not.
- The head of the pull request must be a commit of the root's own repository. For a pull request opened from outside whose branch was never fetched, the check says no clash.
- A person who merges on GitHub by hand is not stopped by it.
- The loop's main merge is one try for a head, as before. When it fails, the pull request waits for the owner.
- None of this ran with a real helper.
