section: Helpers
title: The scribe is tested against fakes only and has not run beside a real builder (G-0334)
number: 539

The scribe writes `.umwayi/handover/<goal>-<task>/notes.md` and `slice.json` every 15 seconds while a task builder runs, and once more
when it stops. It records names only: files, statuses, function and class names, the tests the code map names, the commit and the
last filtered lines the builder printed. A change to a file that is not under git status is not seen, and the symbol names are read
with simple patterns, so a language other than Python, JavaScript and TypeScript gets file names only. The code map is rebuilt at most
once a minute. A fault in the scribe is counted and one line is printed; the build goes on. Nothing here has run on Modal or beside a
real builder, and nothing reads the files yet until the hand over (G-0335) is built.
