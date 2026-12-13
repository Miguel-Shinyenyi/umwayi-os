section: The panel
title: What the add only rule for test files in a fix try does not check
number: 416

- An added test is not proven to fail without the change. That check (the tester undoes the change and reruns) is queue task Q-0341.
- A new test that asserts nothing passes the rule.
- The skip check reads added lines for fixed words (`skip`, `expectedFailure`, `xfail`, `pytest.mark`, `__test__`). A harmless line that holds one of them fails the try; a skip written another way is not seen.
- A line of a test file may not be changed, also not to correct it: a change is a removed line and an added one.
- A test file whose name git quotes (odd characters) fails the try as unread.
- Only the word `tests_missing` of a panel reject opens test files. A fix try for a failing check or a failed CI run stays closed.
- None of this ran with a real helper.
