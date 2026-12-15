section: Goal loop
title: What the deterministic vet of a leaf does not cover
number: 453

- Claims are names only. The vet compares the leaf area, new list and checks against the code map paths and marks; it never reads a file and never runs a check. A map that is stale or built from another root gives a wrong pass or a wrong refusal with no warning from this step.
- Flags are not refusals. A leaf flagged ask or guarded still passes the exit code; the caller attaches the guard tests as checks. A leaf with only flags prints its words, not ok, yet the command still exits 0.
- Twice sees leaves only. A claim shared with a node that has children is not reported, and a depends line excuses the pair in both directions, through a chain. The check is text overlap of claims, not file identity on disk.
- Open and recent see only what the caller passes. The vet keeps no history itself; goals the caller does not list never refuse, and a goal id in the detail is only the caller own label.
- A check runs when its first word is found. The vet asks the finder (the system which by default) for the first word, or accepts a first word that is a file of the map; it never checks the rest of the line and never runs anything.
- Big counts only what the map holds. A folder claim counts every mapped file under it; files outside the map count nothing, and a limit key the caller leaves out is not checked at all.
- Own is the caller word. A claim listed in own is never owner and never missing, even inside a locked folder; the vet knows no such folder itself and never grants own on its own.
- A new file takes the mark of its place. A file in new is not in the map yet, so the vet reads the nearest folder above it that holds a mapped file; when every file under that folder needs the owner the new file is refused, and a mixed folder or no such folder passes this check.
- No command writes. `umwayi tree vet` reads the tree and builds the map of the root and prints one line per draft or back leaf; a leaf in any other state gets no line.
