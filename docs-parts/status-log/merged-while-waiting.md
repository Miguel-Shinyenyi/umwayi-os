date: 2026-12-14
pr: none
what: a task that needs the owner is recorded as merged once its own pull request is merged; the state table has the move `needs owner` to `merged`
tests: `tests/goal/test_merged_while_waiting.py` (6), one more in `tests/test_deploy_driver.py`, the table in `tests/goal/test_packet.py`.

On 2026-12-14 two tasks of goal G-0179 had gone to the owner after their pull requests were opened: one at the fix cap, one when its fix try asked for something. Both pull requests, 401 and 403, were then repaired and merged. The tasks did not notice. They went on asking the owner for an answer, each with a deadline, and nothing more of the goal started while they asked. Only a task in review was ever checked against GitHub.

It is like a parcel office that keeps sending "please collect your parcel" cards after the parcel was handed over at the counter, because the cards come from one book and the handover is written in another. Now the clerk looks in the handover book before each card goes out, and tears the card up when the parcel is gone. The picture stops being true in one place: a parcel that was sent back or lost, a failed or stopped task, still has its old entry.

This change does not answer for the owner, does not merge anything, and does not look at tasks that failed or were stopped. A task that needs the owner and whose pull request is still open waits as before.
