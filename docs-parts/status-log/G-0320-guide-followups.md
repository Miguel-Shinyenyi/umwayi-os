date: 2026-12-18
pr: none
what: the guide's follow up points on pull requests 497, 498 and 499 (G-0315, G-0316, G-0317) that need no owner file
tests: python3 -m unittest tests.test_g0319_pythonpath tests.test_g0318_seat_wiring tests.test_g0316_seats tests.test_g0315_probe_routes tests.test_g0313_g0314

The guide read the three pull requests that made the Modal image, the seats and the Python path, and listed what was left loose. This change ties the loose ends that need no owner file. The deploy summary now prints the container time limit, the schedule and the daily cap, and the two docs lines that still said it did not are fixed, with a test that reads the step itself. A helper run that nobody marked as carrying a user's text is now treated as carrying one, so a free route can never be seated for it by accident, and the five judges of a pull request are marked as code. When the seat code fails, a run with a user's text stops and says so, and a lost outcome prints one fixed line. The probe deletes old scratch homes first and says it is not counted by the budget governor.

Picture a post office where parcels are sorted into the fast van or the cheap van. A parcel with no label used to go in the cheap van. Now an unlabelled parcel goes in the safe van, and only parcels labelled as plain code may take the cheap one.

**G-0316 point 1: which prompts can carry a user's text.** The default of `shadow._agent_run` is now `user_text=True`.
- Marked yes (take the default): `deploy/maingoal.py` (six sites: the main goal talk holds the user's words), `deploy/amendvote.py` (the owner's amendment text), `deploy/accountwire.py` (the panel reply, passes True itself), the plan step and the answer step of `deploy/panelstep.py`.
- Marked no (`shadow._code_run`): `vote_at`, `judge_early`, `vote`, `judge`, `judge_outside` in `deploy/shadow.py` (the diff and the builder's plan).
- Unmarked, so safe by default: the merge step of `deploy/panelstep.py` passes `shadow._agent_run`. It takes True, so a free route cannot judge a merge. An owner file: see the owner question below.

**G-0316 point 4: skipped tests by name (waiting for G-0309 in `umwayi/routeswitch.py`).**
- `tests/test_g0316_seats.py`: `test_the_first_unknown_stop_swaps_nobody_and_the_second_does`, `test_a_user_text_task_seats_only_a_helper_the_rule_allows`, `test_a_user_text_task_with_no_rule_or_a_failing_rule_seats_nobody`, `test_a_held_lock_changes_nothing_and_says_so`.
- `tests/test_g0318_seat_wiring.py`: `test_the_first_unknown_stop_swaps_nobody`, `test_a_user_text_run_never_seats_a_free_route`.
Task text for the queue: "Remove each skip of the six tests above on the day G-0309 merges: delete the `skipUnless` line and its mirror `skipIf` test, and run the module."

**G-0316 point 6: what `seats.after_run` persists.** It reads the helper's output for limit patterns only, caps it at `MAX_TEXT` and never stores it. The routes file `.umwayi/routes.json` holds the seat names, `used_up` (helper name to a time), and for each switch `n`, `seat`, `from`, `to`, `when`, `kind` and `answers` (fixed words). The incoming helper's hand over notes are a separate file written by the leaving helper, capped at 8 KiB and refused whole when it holds a key shaped string. `test_a_key_shaped_string_in_the_helper_output_is_never_written_anywhere_under_the_root` runs a limit stop whose output holds a key shaped string and finds it in no file under the root.

**G-0317 (PYTHONPATH).**
- Point 1: the image definition cannot be built under the interpreter of the tests (the `modal` package is not installed there). Three new tests read it as data, from the syntax tree, not as text: one `env` call with the one key `PYTHONPATH` and the value `TOOL`, `TOOL` is `/opt/umwayi-os`, and the layer comes before `add_local_dir`. The real proof is one slice on Modal.
- Point 2: which helpers read `PYTHONPATH`. Confirmed from the repo: the driver and the judge runs already set `PYTHONPATH=TOOL` for the helpers they start (`deploy/driver.py`, `deploy/shadow.py`, `deploy/container.py`), so the layer adds no new exposure for them. The value is the repo folder only. The folder holds five top level Python packages (`adapters`, `deploy`, `tests`, `tools`, `umwayi`) that a Python program in the image could import instead of its own module of that name. Of the helper CLIs only Mistral Vibe is Python (`pip install mistral-vibe`). Whether Vibe, or the other CLIs (Node or Go programs, which ignore `PYTHONPATH`), import a module called `tools` or `tests` is unverified. A test pins the five names, so a new top level package is a decision.
- Point 3: the `sys.path.insert` lines in `deploy/modal_projects.py` stay until a real slice has run, with a comment saying so.
- Point 5: pass counts on this branch: `test_g0319_pythonpath` 8 of 8, `test_modal_projects` 10 of 10, `test_g0304_deploy` 21 of 21, `test_g0318_seat_wiring` 44 (2 skipped), `test_g0316_seats` 28 (4 skipped), `test_g0315_probe_routes` 27, `test_g0313_g0314` 33.

**G-0315.** Point 5: the comment in `deploy/snapshot.py` now says the owner said in chat on 2026-12-18 that `.gemini` is Antigravity's folder, and Gemini CLI is not installed in the image (a test reads `imagecmds.py`, `modal_projects.py` and `container.py`). Point 6: `remove_old_scratch` runs first in `probe_routes`. Point 7: the first line of a probe says it is not counted by the budget governor, with the caps it runs under (at most 7 CLIs, 4 model tries each, 60 seconds each: 28 minutes in the worst case). Point 3: the four skips of `tests/test_g0316_seats.py` are listed above.

**Shard seconds (G-0315 point 4, G-0316 point 7, G-0317 point 4).** The seven files that carried the estimate 19.4 now carry the mean of three local runs in this branch: `test_g0304_switch` 0.5, `test_g0311_node_hang` 0.2, `test_g0313_g0314` 4.7, `test_g0315_probe_routes` 0.5, `test_g0316_seats` 0.3, `test_g0318_seat_wiring` 0.6, `test_g0319_pythonpath` 0.1. These are local wall times of a laptop with the interpreter start included, not CI times. The reports of the CI shard jobs are artifacts; reading them means a download that the owner has not allowed, so the next `times` run from real reports replaces these.

**Owner questions.**
1. `deploy/panelstep.py`: the merge step has `run=shadow._agent_run` (line 316). To mark it as code, change it to `run=shadow._code_run`. Until then it takes the safe default.
2. The builders seam (Q-0863): `umwayi/goalrun.py` cannot import `deploy`, so builders are not seated. The one place is the line that starts `umwayi agent run NAME` (`CHILD_PREFIX`, line 88). The owner decides the seam.
