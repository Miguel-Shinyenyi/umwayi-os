date: 2026-12-08
pr: none
what: The goal test helper date (`tests/goal/fakeroot.py` `DATE`) is now the later of the UTC date and the local date, so it is never behind the system date the goal commands write with. Between local midnight and UTC midnight east of Greenwich the UTC date was a day behind, the logbook refused the helper's older entry, and 11 tests of `tests/goal/test_status.py` failed on main (seen 2026-12-08 about 02:45 Nairobi, finding F3 of G-0012, which its builder wrote down). Tests only.
tests: `tests/goal/test_fake_date.py` (the helper date is not behind the system or the UTC date); `tests/goal/test_status.py` under TZ=UTC and TZ=Pacific/Kiritimati.
