# Guide points G-0328 to G-0347: done or open

## Purpose

The guide has asked since G-0341 for one table. For each guide row G-0328 to G-0347 in the feedback channel, it lists each numbered point and says `done (PR N)` or `open`, with the evidence. Rows after G-0347 that repeat an open point are in the second table. Read on 2026-12-22 against main at `86888366` (pull request 542). The channel file is outside this repository, so a row is named by its id only.

Rules of the table. `done` means the code, test or doc named in the evidence is on main. `open` means it is not built, or only part of it is. `not found` means a search of the code, tests and docs found nothing. A PR number is the pull request that put the evidence on main. `PR not traced` means the evidence is on main and its pull request was not looked up.

Evidence came from `git log -S` on main, `grep` of `umwayi/`, `deploy/`, `tests/` and `docs/`, and the test names in the files named. No test was run for this table, so a `done` row says the test exists, not that it passed today. CI is the check that runs them.

## Current state

Count: 103 points in the first table, 78 done and 25 open. The second table has 14 rows, 8 done and 6 open. The guide's own "table owed" ask, repeated in G-0341, G-0343, G-0344, G-0346 and G-0347, is this file.

Row G-0331 and row G-0332 hold the same four points. Each row is listed with its own count.

### Table 1: guide rows G-0328 to G-0347

| Row | Pt | Point | Status | Evidence |
|---|---|---|---|---|
| G-0328 | 1 | helper session lock fails open | done (PR 510) | `LINE_LOCK_FAULT` in `umwayi/helpersession.py`; `LockFailsClosedTests` in `tests/test_g0341_guide_points_509.py` |
| G-0328 | 2 | probe `ready` rule too wide | done (PR 510) | `answered()` in `umwayi/routeprobe.py`; `ProbeRuleTests` names the false positive |
| G-0328 | 3 | swallowed exceptions: one fault line with the class, counted in the slice summary | open | the fault line with the class is built (`SeatFaultLineTests`). A count in the slice summary: not found |
| G-0328 | 4 | fallback lines name the seat | done (PR 510) | `SeatFaultLineTests.test_a_seat_that_is_known_is_named_by_its_number` |
| G-0328 | 5 | guard ask injection test | done (PR 510) | `GuardAskInjectionTests` |
| G-0328 | 6 | seed exclusion matches whole word parts | done (PR 510) | `SeedNameTests.test_the_state_copy_takes_monkey_and_leaves_api_key`; `docs/modal-seed-and-sync.md` names `monkey.md` and `author.md` |
| G-0328 | 7 | scribe drops long names | done (PR 510) | `ScribeNameTests` |
| G-0328 | 8 | status row per CLI that says unverified | done (PR 510) | `StatusTableTests`; the table in `docs/helper-sessions.md` |
| G-0328 | 9 | two owner functions: limit line and the open pause decision | done (PR 510) | `LimitsTests` |
| G-0329 | 1 | write `docs/ui-workflow.md` first | done (PR 512) | `docs/ui-workflow.md` |
| G-0329 | 2 | kind `ui` on the goal path with an acceptance list at creation | open | the list parser is built (`umwayi/uigoal.py`, `tests/test_g0342_ui_workflow.py`). A goal that starts with `UI:` gets no list at creation: `docs/ui-workflow.md` says "Neither is built" |
| G-0329 | 3 | judges are CLI helpers, not the design tools; local Playwright checks feed them | open | a vote by a tool is refused (`test_vote_by_a_tool_refused`, PR 512). The local checks (Playwright at 360, 768, 1280 and the accessibility scan) are not built |
| G-0329 | 4 | shadow mode: one JSONL record per task, nothing published | open | the record shape and the refusal of `published: true` are built (`umwayi/designrun.py`). No goal uses a tool and nothing writes the record from `deploy/shadow.py` (`docs/KNOWN-LIMITS.md` item 549) |
| G-0329 | 5 | one budget row per tool, refused at the cap | open | not built. The owner replaced it on 2026-12-19: credits are a usage limit, so there are no per tool budget rows (`docs/ui-workflow.md`, Decisions log) |
| G-0329 | 6 | sign in: say plainly which lanes cannot go to Modal | done (PR 512) | `docs/ui-workflow.md` lines 118 to 123. The wording on the Stitch key differs from the row, see Open questions |
| G-0329 | 7 | data rule for third party tools | done (PR 512) | `umwayi/designrun.py` `prompt_for_tool`; `test_personal_files_never_sent`, `test_blocklisted_word_refused_and_not_named` |
| G-0329 | 8 | tests with fakes, KNOWN-LIMITS lines, a status row | open | publish refusal, data rule, record shape and list parse are tested; KNOWN-LIMITS 548 and 549 exist. The budget refusal test is not built because point 5 is not built |
| G-0330 | 1 | guard ask newline handling | done (PR 513) | `ReasonIsOneLineTests` in `tests/test_g0344_guide_points_510.py` |
| G-0330 | 2 | `locals().get("platform")` in fault sites | done (PR 513) | `test_the_source_has_no_locals_call`, `test_pick_seated_fault_with_the_platform_unset` |
| G-0330 | 3 | negative test for a key shaped long name | done (PR 513) | `NameLikeNegativeTests` |
| G-0330 | 4 | guard for more than one owner | done (PR 513) | `single_owner` in the projects module; `SingleOwnerTests` |
| G-0331 | 1 | the CI failure: ten starter files test | done (PR 511) | boot.py starts no process; the driver passes the start in (the guide accepted it in G-0332) |
| G-0331 | 2 | first plan self approval named as an owner decision with `UMWAYI_BOOT=0` | done (PR 513) | `docs/modal-deploy.md` item Q-m6 (line 470) |
| G-0331 | 3 | test with the files under another key | done (PR 513) | `tests/test_g0344b_guide_points_511_512.py`, `test_files_under_another_key_are_not_shown_to_change_no_file` |
| G-0331 | 4 | plain imports in boot.py | done (PR 513) | `test_boot_py_uses_plain_imports` |
| G-0332 | 1 | test through the real `_plan_files` | done (PR 513) | `test_the_driver_does_not_approve_a_plan_with_files_under_another_key` |
| G-0332 | 2 | owner decision text and the switch in `docs/modal-deploy.md` | done (PR 513) | line 470 names `UMWAYI_BOOT=0` |
| G-0332 | 3 | what happens when the Volume is rebuilt | done (PR 513) | line 470: the marker is lost and the start can run twice inside the day cap |
| G-0332 | 4 | `run` is required by `step`; every caller passes it | done (PR 513) | `test_boot_step_has_run_as_a_required_argument`, `test_the_driver_is_the_only_caller_and_it_passes_run` |
| G-0333 | 1 | one sentence on the Stitch key | done (PR 513) | `test_the_stitch_key_sentence_is_there_and_names_no_secret` |
| G-0333 | 2 | publish check: safe actions pass, other forms refuse | done (PR 513) | `test_safe_actions_pass`, `test_publish_actions_in_other_forms_refuse` |
| G-0333 | 3 | text gate test with the real blocklist and data rule | done (PR 513) | `test_a_blocklisted_word_refuses_the_whole_text_and_is_never_named`, `test_a_personal_file_is_never_sent` |
| G-0333 | 4 | state which step wires goal creation and which adds the checks | done (PR 513) | `docs/ui-workflow.md` lines 187 to 189; `test_the_next_two_parts_are_named_in_order` |
| G-0333 | 5 | check vendor numbers and flags and write the page address beside each | open | every number is marked unverified; the last column names the kind of page, not an address. No real call has been made |
| G-0334 | 1 | modal-deploy.md says the driver never writes an approval | done (PR 516) | that sentence is gone from `docs/modal-deploy.md` |
| G-0334 | 2 | Stitch and Q-m6 worded as guide recommendations | done (PR 522) | `docs/ui-workflow.md` line 195; `test_q_m6_and_the_stitch_lane_say_owner_decision_open` |
| G-0334 | 3 | owner check test from the smallest valid row | done (PR 522) | `test_check_refuses_two_owners` builds the smallest row |
| G-0334 | 4 | next build step: the local check runner, then the `UI:` wiring | open | neither is built, see Open questions |
| G-0335 | 1 | one read only test could skip; one test always passed | done (PR 516) | `tests/test_g0345_helper_capabilities.py` line 251 fails and never skips; the design record test compares the stored record |
| G-0335 | 2 | report `configured`, keep `signed in` for a real call | done (PR 516) | `test_a_bearer_env_var_is_configured_not_connected`, `test_agy_enabled_is_configured_only` |
| G-0335 | 3 | design record older than 24 hours shows `old` | done (PR 516) | `test_old_after_24_hours_and_not_before` |
| G-0335 | 4 | qwen sign in; grok output shape | open | qwen is set to unknown (`test_qwen_signin_is_not_the_bare_word`, PR 516). Grok stays unverified; the owner has not run it for a real output |
| G-0335 | 5 | name the starter file that runs the design probe | done (PR 516) | `docs/helper-capabilities.md`, section "The process that runs the design probe (G-0335 p5)" |
| G-0336 | 1 | owner step: list the login folder names | done (PR 516) | `docs/modal-deploy.md` step 7 |
| G-0336 | 2 | whole folder or sign in file only | done (PR not traced) | `docs/modal-deploy.md` line 461: owner said yes (Q-0970), whole folder stays a login path |
| G-0336 | 3 | snapshot test without a `hasattr` fallback | done (PR 515) | `test_a_snapshot_leaves_both_folders_out` in `tests/test_g0346_cursor_grok_logins.py` |
| G-0336 | 4 | install command line, marked unverified | done (PR 536) | `docs/modal-deploy.md` lines 196 and 236: the image installs Cursor, Grok and Hermes; Hermes is pinned. Not seen working on Modal |
| G-0337 | 1 | keep a dated copy of replaced seed files, one line naming them | done (PR 518) | `deploy/seed.py` `_keep_copy`; `tests/test_g0351b_seed_everything.py`. A flaw in it is G-0339 point 1 |
| G-0337 | 2 | one line per workdir rewrite, no path values | done (PR 522) | `test_one_line_per_rewrite_without_the_path` |
| G-0337 | 3 | boot message scrub reuses the scribe filter | done (PR 522) | `test_it_is_the_scribe_filter`, `test_email_and_bearer_and_paths_do_not_reach_the_line` |
| G-0337 | 4 | no vendor script piped into a shell | done (PR 522) | `test_no_doc_pipes_a_vendor_script_into_a_shell` |
| G-0337 | 5 | name the queue rows the ten tasks close | open | a PR body is not in the repository: not found |
| G-0338 | 1 | sign in rate record fails closed; bucket 100 lowered | done (PR 522) | `test_a_corrupt_record_refuses_and_locks_every_source_for_a_short_time`, bucket is 30 |
| G-0338 | 2 | no git hooks with the token in the environment | done (PR 522) | `test_a_token_in_the_environment_comes_with_an_empty_hooks_path` |
| G-0338 | 3 | self view refused for non admin and no cookie; one audit entry per read | done (PR 522) | `test_a_missing_cookie_is_a_401_on_every_route`, `test_each_route_read_by_the_admin_writes_exactly_one_audit_entry`, `test_a_panel_helper_without_the_data_rule_never_receives_the_goal_or_the_chat` |
| G-0338 | 4 | seed keeps a dated copy; how to undo skip-worktree | done (PR 522) | `test_the_dated_copy_and_the_line_exist`, `test_the_doc_says_how_to_undo_skip_worktree` |
| G-0338 | 5 | public helpers in accountboard and accountchat | done (PR 522) | commit "Security lane A ... public helper names" |
| G-0338 | 6 | a local package named `tools` or `tests` must not shadow the real one | open | no test imports each by path and checks the file location: not found |
| G-0338 | 7 | replace the last `hasattr` fallback (`loaded.problems`) | done (PR not traced) | no `hasattr` on `loaded.problems` remains in `tests/` |
| G-0339 | 1 | list only files whose copy succeeded; one fault line per failed copy | open | `deploy/seed.py` line 562 calls `_keep_copy` and adds the file to `changed` whatever it returns |
| G-0339 | 2 | exclude `.seed-backup` from the snapshot or say who can read it; keep the last 5 folders | open | `docs/KNOWN-LIMITS.md` line 4753 says "Nothing prunes the folder". A snapshot exclusion: not found |
| G-0339 | 3 | backup test checks the real path, not a fixed string | open | `test_the_backup_is_not_inside_the_root` still starts with an assertion on `Path("root")`; the real path check follows it |
| G-0339 | 4 | rule: Modal rows keep their letter and the Mac never renumbers them | open | not found in the docs |
| G-0340 | 1 | claim messages readable by repo readers, kept in KNOWN-LIMITS | done (PR 519) | `docs/KNOWN-LIMITS.md` line 4757 |
| G-0340 | 2 | claim encryption is only a refusal, said plainly | done (PR 519) | `docs/KNOWN-LIMITS.md` line 4761; `test_encryption_asked_and_ready_is_still_refused_because_the_note_is_not_built` |
| G-0340 | 3 | goal id helpers run with `G-M0001` | done (PR 519) | `test_every_id_pattern_takes_both_forms` in `tests/test_g0353_goal_side.py` |
| G-0340 | 4 | refuse a claim for a plain G id that exists on the other side | open | `docs/KNOWN-LIMITS.md` line 4759 names the collision for `G-0001`; no rule or test: not found |
| G-0340 | 5 | clock skew test; use the remote commit time | open | `umwayi/goalclaim.py` reads the committer time of local refs; a skewed clock test: not found |
| G-0340 | 6 | run the claim twice from two checkouts on a scratch repo | open | `docs/KNOWN-LIMITS.md` line 4757: "nothing here ran against a real remote" |
| G-0341 | 1 | probes off by default, per route cap, count in the slice summary | done (PR 526) | four switches off unless 1 (`tests/test_g0375_spend_switches.py`); a row is tried twice a day (`test_a_row_is_tried_twice_a_day_and_a_working_row_is_not_probed_again`); Spent line (PR 527) |
| G-0341 | 2 | OpenCode reported as `configured`, not `signed in` | open | `tests/test_g0354_boot_opencode.py` `test_login_files_and_a_good_import_count_it_as_signed_in` still counts it as signed in |
| G-0341 | 3 | Boot retry counter, at most 2 tries a day | open | replaced by the owner order of 2026-12-20: no once a day limit (PR 533), then a ceiling of 6 starts (PR 535). The counter of 2 does not exist |
| G-0341 | 4 | each probe has its own timeout equal to the time left; slow fake CLI test | open | `test_probes_stop_when_a_third_of_the_slice_is_used` stops between CLIs. A per probe timeout test with a slow fake: not found |
| G-0341 | 5 | `in_play_describe` annotation | open | `deploy/boot.py` line 255 still says `-> str | None`; line 269 returns a tuple |
| G-0342 | 1 | measured seconds per shard in the doc; a new test goes on the lightest shard | open | the rule is in `docs/KNOWN-LIMITS.md` line 1373 (`assign-missing`). Real minutes per shard in a doc: not found |
| G-0342 | 2 | test with the real `redact` | done (PR 522) | `test_the_real_redact_returns_the_text_first_and_a_count_second` |
| G-0342 | 3 | exact limit in the scrub test | done (PR 522) | `test_gate_text_uses_that_first_item_and_cuts_at_the_limit` |
| G-0342 | 4 | scrub the agent name in `platform_of` | done (PR 522) | `test_the_agent_name_is_scrubbed_like_the_detail` |
| G-0342 | 5 | security points before new features | done (PR 522) | G-0338 points 1 to 3 and G-0337 points 1 to 3 above |
| G-0343 | 1 | owner command that clears the sign in lock | done (PR 524) | `tests/test_g0369_guide_points_343_344.py`: `test_the_lock_line_names_the_owner_command`, `test_the_lock_expires_after_300_seconds_and_not_before` |
| G-0343 | 2 | real git test for the empty hooks path | done (PR 524) | `test_a_hook_does_not_run_when_the_token_is_present`, `test_the_control_runs_the_hook` |
| G-0343 | 3 | scrub tests for known token prefixes and Bearer with a newline | done (PR 524) | `test_token_shapes_with_known_prefixes_are_replaced`, `test_a_bearer_word_with_a_newline_or_a_tab_takes_the_token_after_it`, `test_shapes_that_are_not_covered_are_pinned_so_the_doc_stays_true` |
| G-0343 | 4 | Q-m6 and Stitch rows say owner decision open | done (PR 524) | `test_q_m6_and_the_stitch_lane_say_owner_decision_open` |
| G-0344 | 1 | session store: who can read it, 50 MiB line, restore test | done (PR 524) | `test_restore_returns_the_session_file_and_not_the_credentials_beside_it`, `test_a_session_file_over_the_cap_is_left_out_and_counted`; `docs/KNOWN-LIMITS.md` line 4797. The queue row id of the owner's yes for the self panel: not found |
| G-0344 | 2 | the trim never drops a file named in the task | done (PR 524) | `test_a_file_named_in_the_goal_text_is_never_dropped` |
| G-0344 | 3 | one status bullet in `docs/goals.md` | done (PR 524) | `test_the_goals_doc_has_one_status_bullet_with_both_texts` |
| G-0344 | 4 | vote count in the slice summary | done (PR 524) | the `Panel: N votes` line (guide G-0345 accepted it) |
| G-0344 | 5 | which plans never go to the panel | done (PR 524) | `test_the_doc_says_which_plans_never_go_to_the_panel` |
| G-0345 | 1 | three spend steps behind their own switches, default off | done (PR 526) | `tests/test_g0375_spend_switches.py`; expected counts in `docs/modal-deploy.md` |
| G-0345 | 2 | cap tries per day even with the `only` flag | open | PR 527 made an only-this run clear the day record and never cap it. The row asks the reverse |
| G-0345 | 3 | goal next child gets only the names it needs | done (PR 526) | `test_goal_next_child_has_none_of_the_other_secret_names` (PR 527) |
| G-0345 | 4 | one audit line each time the lock is cleared | done (PR 526) | G-0347 says it closes this point |
| G-0345 | 5 | never paste a key into a helper chat on Modal | done (PR 526) | `docs/modal-deploy.md` line 425 |
| G-0345 | 6 | keep the next PR small, name the row ids | done (PR 525) | PRs 525 to 527 had 20 to 27 files. PRs 535 and later did not (72, 75, 78 files); see the second table |
| G-0346 | 1 | Agy read only flag or plain text prompt | done (PR 526) | Agy turns carry `--mode plan` and the docs say probes use plain text (`test_the_docs_say_agy_probes_use_plain_text_prompts`) |
| G-0346 | 2 | child env from an allowlist | done (PR 527) | `tests/test_g0376_guide_0347.py`, `test_turn_and_model_listing_children_have_none_of_the_other_secret_names` |
| G-0346 | 3 | `cli_id` out of logs, panel text and the self view | open | no test named for it: not found |
| G-0346 | 4 | each switch default off, request count printed | done (PR 526) | G-0347 says it closes this point |
| G-0346 | 5 | sign in text matching is advisory and never blocks | done (PR 525) | `docs/modal-deploy.md` line 413; `test_an_unknown_answer_or_a_time_out_is_never_signed_in` |
| G-0347 | 1 | seed switch docs say off unless 1 | done (PR 527) | `test_no_doc_says_a_seed_or_probe_step_is_on_by_default` |
| G-0347 | 2 | Agy plan mode is not called read only | done (PR 527) | `test_no_doc_or_limits_text_calls_agy_plan_mode_read_only` |
| G-0347 | 3 | child name lists in the docs, leak tests | done (PR 527) | `test_the_docs_list_the_names_each_child_gets`; file and line table and its test (`test_every_named_file_and_line_holds_the_definition`) came in PR 529 |
| G-0347 | 4 | measured request count per switch in the slice report | done (PR 527) | `test_the_spent_line_has_the_fixed_words`, `test_the_probe_step_counts_every_turn_it_ran` |

### Table 2: later rows that repeat an open point

| Row | Pt | Point | Status | Evidence |
|---|---|---|---|---|
| G-0348 p2, G-0350 p4, G-0351 p3, G-0352 p4, G-0353 p5 | | who started Modal runs 2 to 7, did the owner say go, the Spent numbers | done (channel B-0534) | answered in channel row B-0534 and B-0535, not in a PR. `tests/test_g0379_guide_points.py` pins the status text for the third run |
| G-0356 p7, G-0357 p7, G-0358 p7, G-0359 p4, G-0360 p6, G-0361 p8, G-0362 p8, G-0363 p8, G-0364 p8 | | the same question for runs 8 to 10, Spent per run | open | runs 8 to 10: not found in the docs |
| G-0353 | 1 | who wrote the accept lines in `routes-accepted.txt` | open | answered in B-0534; the guard row is queued as Q-1115 and is not built |
| G-0354 | 2 | a hard ceiling on Boot starts a day | done (PR 535) | ceiling of 6 (PR 535), hard stop of 12 (PR 536, PR 540) |
| G-0354 | 4 | `DAY_LIMIT` how to turn it back on, test fails if changed without the docs | done (PR 533) | `tests/test_g0384_boot_no_day_limit.py`; `docs/KNOWN-LIMITS.md` line 4821 |
| G-0354 | 5 | one line that says what "the loop works" means | open | not found |
| G-0355 | 3 | a judge is never the builder | done (PR 536) | `tests/test_g0399_judge_not_builder.py`; `tests/test_g0458_judge_not_builder.py` (PR 540) |
| G-0360 | 2 | a skipped deploy ends visibly | done (PR 539) | G-0361 states the deploy workflow now fails when it skips |
| G-0360 | 3 | main tests slower than PR tests; shard 3 | open | repeated in G-0362 point 6; no shard timeout or split found in the docs |
| G-0361 | 3 | the owner writes the Yes for the plan class in `rules.yaml` | open | owner step; repeated in G-0364 |
| G-0361 | 5 | session text is unscrubbed, in KNOWN-LIMITS | done (PR 540) | `tests/test_g0460_session_text.py`; `docs/KNOWN-LIMITS.md` line 4723 |
| G-0361 | 7 | end to end test of `replan_data` | done (PR 540) | `tests/test_g0461_replan_data_e2e.py` |
| G-0362 | 3 and 4 | return times with real limit text; never words in past tense and plural | done (PR 542) | `tests/test_g0470_limit_texts.py`; G-0364 states points 2, 3, 4 and 7 are answered |
| G-0363 | 2, 3, 6 | where 624 UU went; the garbled check 2; who calls `merge_commit` | open | repeated in G-0364 point 8; not found in the docs |

### The five that matter most

Chosen on 2026-12-23 (G-0485, guide row G-0366 point 3) from the open points about spend, secrets and gates, after reading the table and the code. Each has one owner.

1. **G-0345 p2, spend, owner.** An only-this run is never capped by the day record. The owner's go is then the only cap, so the owner must say in the doc that this is the rule or ask for the cap.
2. **G-0341 p4, spend, umwayi.** A probe has no timeout of its own equal to the time left, so one slow helper can use the rest of a slice. A test with a slow fake CLI is missing.
3. **G-0339 p2, secrets, umwayi.** The `.seed-backup` folder holds dated copies of seed files, nothing prunes it and the snapshot does not leave it out, so old copies pile up where a snapshot reader can see them.
4. **G-0346 p3, secrets, umwayi.** No test shows that `cli_id` stays out of logs, panel text and the self view, so a later change could leak it unseen.
5. **G-0361 p3, gate, owner.** The panel approves plans alone only after the owner writes the Yes for the plan class in `rules.yaml`. Until then every plan waits for the owner.

## Decisions log

- 2026-12-22 (G-0475): the table covers G-0328 to G-0347 in full and the later rows only for the points that were repeated. The guide's "table owed" lines in the later rows are one ask, answered by this file.
- 2026-12-22 (G-0475): the UI check runner is not built. The guide rows name it in one line ("Playwright at 360, 768, 1280 plus accessibility scan"). That line leaves out the scanner, the output shape, the page the runner opens, where Playwright is installed and how the judges get the screenshots. It is also code and a new dependency, which is an owner stop. The missing parts are listed under Open questions.
- 2026-12-22 (G-0475): a point whose evidence is a doc sentence or a test name counts as done. No test was run for this file.

## Open questions

Points that stay open (25 in the first table, 6 in the second): G-0328 p3, G-0329 p2, p3, p4, p5, p8, G-0333 p5, G-0334 p4, G-0335 p4, G-0337 p5, G-0338 p6, G-0339 p1 to p4, G-0340 p4 to p6, G-0341 p2 to p5, G-0342 p1, G-0345 p2, G-0346 p3. The second table lists its own open points.

Points where the channel text and the code or docs disagree:

- **G-0329 p5 and p6 against `docs/ui-workflow.md`.** The row asks for one budget row per tool and for the Stitch key to go into a Modal Secret. The doc says there are no per tool budget rows (owner, 2026-12-19) and that the key stays in the owner's own shell with no Secret. Which text stays? Recommendation: keep the doc, and tell the guide so the row stops being asked.
- **G-0341 p3 against PR 533 and PR 535.** The row asks for at most 2 Boot tries a day. The owner order of 2026-12-20 removed the once a day limit, and PR 535 set a ceiling of 6 starts. `docs/modal-deploy.md` line 470 (Q-m6) still says "once a day". Recommendation: change that sentence to match the code.
- **G-0345 p2 against PR 527.** The row asks to cap tries per day even with the `only` flag. PR 527 made an only-this run clear the day record and never cap it, and G-0348 point 4 asks only that nothing can set the flag by default. Recommendation: say in the doc that the owner's go is the cap for an only-this run.
- **G-0341 p2 against `tests/test_g0354_boot_opencode.py`.** The row asks OpenCode to read as `configured`. The test says login files and a good import count it as signed in. Recommendation: either change the count word or tell the guide the owner accepted it.
- **G-0341 p5 against `deploy/boot.py`.** The annotation says `str | None` and the function returns a tuple or None.
- **G-0339 p1 against `deploy/seed.py` line 562.** The result of `_keep_copy` is not read, so the printed line can name a backup that does not exist.

Parts of the UI check runner the guide rows leave vague (so it is not built):

- Which accessibility scanner (the rows say "an accessibility scan" and name none).
- What the runner opens: a file path, a served page, or a goal's build output.
- The form of its output, since the judges read it as data.
- How the dark and light views are switched.
- Where Playwright is installed and where it runs (Mac, CI or Modal). No file in the repository uses it today.
- How screenshots reach the CLI judges, which take text.
- The pass line for contrast, labels and tab order.

Recommendation: the guide names these seven, then a builder task builds the runner. It is an owner stop.

Points not yet closed that depend on the owner: the plan class Yes in `rules.yaml` (G-0361 p3), the Stitch decision (G-0329), the Q-m6 decision, and runs 8 to 10 Spent numbers.
