section: Goal run
title: A plan context over the size limit is trimmed once before the guide is asked again
number: 567

- The 200 KB limit is on the files the guide names in a task's context, and it is checked after the plan is read. It was never an assembled prompt of umwayi. The `defines:` lines and the note "a file the task does not list" that `goal show` prints are facts for the judges. They do not count toward the limit, and the note never sends a plan back by itself.
- A context over the limit now loses the entries that the task also lists in its own files, largest first, only while it is over, and never down to nothing. The line `Context: task N was cut from A KB to B KB before the guide was asked (K files left out, the task lists them itself).` says so. A total that still does not fit is refused as before and the guide is asked once more. The limit does not move and no refusal is weakened.
- Unverified: that a builder always reads the files it lists to change, which is the reason a listed file can leave the context. Not run on Modal. A plan that names large files nobody lists to change is still refused and asked again.
