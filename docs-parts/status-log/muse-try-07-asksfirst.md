date: 2026-12-16
pr: none
what: Muse try 7 asks first gate: the slice hides the ask mark unless the map has a rules file and names a builder
tests: python3 -m unittest tests.test_muse_try_07_slice

The slice text printed asks first for every file marked ask, even when the map named no builder or the root had no rules file, and the guide read the default marks as protected. Now the file line, the folded line and the head line show asks first only when the record has rules_file true and a builder name; otherwise ask files print plain, the asks first counts drop from both headers, and the owner only count stays only when above zero. With both flags set the bytes are unchanged. Seven expectations in the slice suite moved to the new text and four new tests pin the planted no rules slice, the repo both flags line, the kept marks and the proven db prompt.
