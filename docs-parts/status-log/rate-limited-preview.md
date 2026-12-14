date: 2026-12-14
pr: none
what: the panel's merge condition passes over a preview deploy that failed only because the host's free build limit for the day was used up
tests: `tests/test_rate_limited_preview.py` (6).

On 2026-12-14 the preview host stopped building for the day: its free limit was used up, and it said so with "Deployment rate limited, retry in 24 hours". From then on every push to a pull request got one failed check that had nothing to do with the change. Pull requests 407 and 410 had passed every test and had two accepts from the panel, and the panel still refused to merge them, because it read any failed check as red. Pull request 407 was merged by hand.

It is like a shop that will not sell anything while the lamp over the door is broken, though the till, the scales and the shelves are all in order. The lamp is not what the customer came for. Now the shopkeeper sells when only the lamp is out, and still closes when the scales are wrong. The picture stops being true in one place: only one kind of broken lamp is passed over, the one the electricity company switched off for the day, and a lamp that broke for another reason still closes the shop.

This change does not ignore a preview that failed to build, does not ignore any test, and does not make the host build less often. With no other check that ended well the pull request is not green.
