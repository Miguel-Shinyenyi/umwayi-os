section: Builder lessons from projects (try 07, step 22)
title: Project waits and refusals return as fixed queue rows
number: 472

A project records waits for the owner, refused plans, refused pull
requests, fix tries that hit their cap and hand merges. The step 22
reader turns each kind into one bounded row with fixed words only:
the cause, a title of the shape Project ID plus plain words, and a
stable key of project id and cause. No helper text, no file content,
no path and nothing secret ever enters a row.

- The home queue files at most five new rows per call through the
  queue add with if-not-open, so the same cause never opens twice.
- Two projects with the same cause file one row each, since the key
  holds the project id.
- An unreadable project root gives no rows and no error.
