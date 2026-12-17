section: Grow pass tools
title: What the grow save, fresh and behind tools do not cover
number: 503

- `--save-asks DIR` keeps every helper prompt byte for byte with its reply, plus `asks.json` with N, role, agent, when and char counts. It refuses on a private root without the `excerpts: true` project key, a DIR that is not empty or inside `.git`, and a DIR under the root that git does not ignore. At most 200 asks are kept and one file holds at most 200 KiB, so a very long pass is cut and the counts still name the full reply.
- `--fresh` copies the grow state and tree files to `.umwayi/backup/<UTC stamp>-...` (at most 10 stamps) and then clears the asked keys, the asked-today counter and all but the root node. It never clears `calls_today` and refuses when any node is queued or running. Manual use only: `keep` and `--auto` reject `--fresh`.
- A root behind its local `origin/main` prints one fixed line naming the count. `grow --auto` and each `keep` round then run nothing; manual `grow` prints the line and still runs. A root that is not a git checkout, has no `origin/main` ref, or whose git call fails reads as not behind and still runs.
- The save folder and the backup folder are runtime records, never tracked files: the save folder must sit where git ignores it, and the backup folder inherits the ignore mark of `.umwayi`.
