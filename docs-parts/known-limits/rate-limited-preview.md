section: The panel
title: What passing over a rate limited preview deploy does not cover
number: 426

- The rule reads the link GitHub gives for the status, because GitHub's list holds no text for it. If the host changes that link, the status counts as red again and the panel merges nothing until the rule is changed.
- Only the merge condition of the panel reads it. The `gh pr checks` command and the pull request page still show the status as failed.
- While the limit lasts no preview is built, so a change that breaks the preview build is not seen by this check that day. The `node` job of CI still builds and tests the pages.
- One host and one context are named. A second preview host needs a second rule.
- It does not make the host build less often. Each push still asks for a preview.
