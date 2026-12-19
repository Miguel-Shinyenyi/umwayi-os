section: Helpers
title: The raised login limits, the allowlist scrub and the once per slice fallback are tested on fakes only (G-0325)
number: 534

The login folder rule is 8 MiB per file, 256 files and 64 MiB per folder, and the status head is cut by an allowlist. Neither ran on Modal. The owner's next slice shows whether a folder that was refused before now copies.

- The total cap of 64 MiB per folder is mine, not the owner's. It is a safety bound and can be raised by one number (`MAX_TOTAL` in `deploy/logins.py`).
- The allowlist scrub redacts any run of 20 or more letters, digits, `_` or `-`, so a long plain word is hidden too. That is a choice for safety: a hidden word costs a clue, a shown secret costs a key.
- The Claude fallback is counted once per slice. A slice that needs a second answer later gets the first one again.
- The test that pickles the project function with Modal's serializer is skipped where `modal` is not installed, and the tests workflow does not install it.
