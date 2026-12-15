date: 2026-12-15
pr: none
what: Muse Code try 7, step 15: the dated part added to main-goal.md on agree
tests: python3 -m unittest tests.test_muse_try_07_agree

On agree one dated part is added at the end of main-goal.md. The owner text is never rewritten: the file before the part stays byte equal, checked as a byte prefix before the atomic write through a temp file and rename. The same day with the same hash twice is refused with again, and a part over the 60000 character file limit is refused with big. One logbook line goes out with the hash before and after. The tree=True talk path writes the vetted tree first and then the dated part.

It is like signing the shop work list at the bottom with the date: the list above the signature keeps every word, the signature adds the date and what was agreed, and signing twice changes nothing.
