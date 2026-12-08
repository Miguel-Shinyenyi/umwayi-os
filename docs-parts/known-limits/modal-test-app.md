section: Cloud runs (G-0170), found while building the Modal test app
title: The Modal test app is written but has not run, and Modal spend is not counted
number: 349

These are facts of the code of this change.

- `deploy/modal_app.py` was not run by this change: CI has no `modal` package and no Modal account, and the builder never signs in. The first run is the owner's.
- The Modal API calls (`Image.debian_slim`, `add_local_dir` with `ignore`, `Volume.from_name`, `App.function`) are written from Modal's documented interface and are not checked by a test; a Modal release can change them.
- Modal containers run under gVisor; Landlock may be missing there, and the `landlock` suite may fail or skip for that reason alone.
- Modal spend is not counted by umwayi's budget governor; each run is bounded by its 30 minute timeout and one CPU.
