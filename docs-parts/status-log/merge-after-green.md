date: 2026-12-14
pr: none
what: the panel's merge step asks again at the same head once the checks it refused for have turned green
tests: `tests/test_deploy_driver.py` (2 new), `tests/test_panel.py` (the read of the checks).

On 2026-12-14 pull request 402 had two accepts from the panel and a failed test shard. The loop ran the failed jobs again and they passed, at the same head. The merge step had looked once while the checks were red, had said no, and remembered that no for the head. Nothing made it look again, so a green pull request that everyone had accepted stayed open for 40 minutes until a person merged it.

It is like a doorman who turns a guest away because the guest list has not arrived, and writes the name in a book of people not to let in tonight. The list arrives a minute later with the guest on it, but the doorman only reads the book. Now a name written down for a missing list is checked against the list each time the guest comes back. The picture stops being true in one place: a guest turned away for any other reason stays in the book until something about the guest changes.

This change does not make the panel vote again, does not merge on red checks, and does not touch a refusal for any other reason. A pull request whose task waits for the owner is still not looked at.
