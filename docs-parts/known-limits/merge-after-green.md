section: The panel
title: What forgetting a refusal for red checks does not cover
number: 424

- Only the words `ci_not_green` and `checks_not_passed` are forgotten on green checks. A refusal for a conflict, a guard file or a split vote stands until the head moves, as before.
- It costs one read of GitHub for such a pull request after each slice while its checks are red.
- A `merge-asked.json` entry written before this change has no word, so it stands until the head moves.
- A pull request whose task is not `in review` (it needs the owner, or it failed) is still not looked at by the merge step, whatever its checks say.
- None of this ran with a real helper.
