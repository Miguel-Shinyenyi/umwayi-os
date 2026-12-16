section: Goal loop
title: What the dated agree part added to the main goal file does not cover
number: 471

Step 15 (2026-12-15): on agree one dated part is added at the end of main-goal.md through goalagree, and one logbook line goes out with the hash before and after.

- The owner text is never rewritten. The new file holds the old bytes byte for byte, then one blank line, then the part; the part is always added after the whole old text, never inside it, and the prefix is checked byte for byte before the write.
- The part holds only the agreed tree and the open questions. It starts with `## Agreed YYYY-MM-DD`, then a module line, one `- id title (area)` line per leaf and one `? line` per open question; there is no helper text beyond those lines.
- Lines and counts are capped. Each line is cut to 300 characters, at most 100 leaf lines and 32 question lines are kept, so a wide tree or a long talk cannot grow the part without bound.
- Agree twice is refused with one word. A part for the same day with the same hash that already ends the file is refused with `again`; a part that would push the file over 60000 characters is refused with `big`, the same limit the main goal module reads with.
- The log line carries both hashes. `hashes` returns the first 16 hex characters of the sha256 of the file text before and after, and `log_line` returns one fixed line with the day, both hashes and the leaf count; the module itself writes nothing.
- The write is atomic or nothing happens. The file is read, the part is built, the prefix is checked, then the new bytes go through a temp file and rename, and only then is the log callback called once; when any step fails nothing is written and no log line goes out.
- The tree talk keeps its old write. The `tree=True` path still writes the vetted tree file first and prints the open questions; the dated part is added after that, and a repeat agree for the same day and hash keeps the file as it is.
