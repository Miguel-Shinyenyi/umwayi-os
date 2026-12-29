# Research n14: date bomb sweep, slices 2 to 4 of 9 (Q-1890 to Q-1892)

## Purpose

A test that holds a December 2026 date, or compares with the real clock, can fail when the year turns. n13 swept slice 1 (50 modules). n14 makes the clock runner a real file (`tools/runclock.py`) and sweeps the next 150 modules (slices 2, 3 and 4) of the 309 files that match `2026-12-[23][0-9]` in `tests/*.py`, in alphabetical path order, one module at a time.

## Current state

Run: `python3 -m tools.runclock DATE[,DATE...] tests.module`. The runner moves datetime.date.today, datetime.datetime now, today and utcnow, and time.time, gmtime, localtime and strftime before the test module imports. Several dates run in child processes, one after the other. `tests/test_n14_runclock.py` plants a date bomb in a temp module (`assertLess(date.today().isoformat(), "2026-12-31")`): it passes at 2026-12-29 and fails at 2027-02-15.

Clocks run for every module (750 runs, 150 modules, strictly one at a time, `ps -A | wc -l` about 450 before the run, limit 900): 2026-12-29 (today), 2026-12-31, 2027-01-02, 2027-02-15, 2027-07-01.

Result: 142 of 150 modules pass at all five clocks. Eight modules fail at some clock:

| slice | module | clocks failed | cause | change |
|---|---|---|---|---|
| 2 | tests.test_g0441_recheck_loops | 2026-12-29 only | known failure (stale usage limit marker), not a bomb | none |
| 3 | tests.test_g0505_scan_dead | 2027-02-15, 2027-07-01 | runner false alarm: find_stale_goals compares the shifted time.time with a real file mtime; plain unittest passes | none |
| 3 | tests.test_g0563_parallel_tasks | all five | runner false alarm: task lock age is the shifted time.time minus a real mtime (umwayi/goalstate.py line 768); plain unittest passes | none |
| 3 | tests.test_g0568_fix_lock | all five | same lock cause; plain unittest passes | none |
| 3 | tests.test_g0577_parallel_proof | all five | same lock cause; plain unittest passes | none |
| 4 | tests.test_g0657_research | 2027-02-15, 2027-07-01 | REAL BOMB: store() dates items with the real day, the test then asks about the fixed days 2027-01-10 and 2027-02-10. From the real day 2027-01-11 the item is less than 31 days old at 2027-02-10 and the assertTrue fails | test_lookup_and_age asks about real day +5 and +40 |
| 4 | tests.test_g0683_guide_asks | 2026-12-31 and later | runner false alarm: a fresh file (`os.utime(fresh, None)`, real mtime) looks old against the shifted time.time; plain unittest passes | none |
| 4 | tests.test_g0684c_saved_before_removed | all five | same lock cause; plain unittest passes | none |

Bombs found: 1 (tests.test_g0657_research). Fail-first: the old test fails at 2027-02-15 (sweep) and at 2027-01-15; it passes at 2027-01-02 (39 days, the age is still over 30). The new test passes at 2026-12-29, 2027-01-02, 2027-01-15, 2027-02-15 and 2027-07-01. The three lock modules and test_g0505 and test_g0683 were also run with plain `python3 -m unittest` and give OK.

Modules by slice (each ran at all five clocks; results above):

- Slice 2: test_g0396_limits_paused, test_g0397_plan_failure_lines, test_g0398_cli_session_ids, test_g0399_run8_reasons, test_g0400_failure_context, test_g0402_modal_claude_token, test_g0403_cursor_grok_hermes_image, test_g0404_hermes_handoff, test_g0405_probe_cap_codex_sessions, test_g0406_cursor_path_grok_model, test_g0407_reason_lines, test_g0408_hermes_state, test_g0409_vibe_sessions_reasons, test_g0410_lost_session_hermes_state, test_g0411_hermes_resume, test_g0412_writeback_reasons, test_g0416_task_slice, test_g0417_judge_probe, test_g0418_shadow_window, test_g0419_seed_shadow_rows, test_g0420_approval_template_panel, test_g0420_old_plans_fault, test_g0421_grow_limits_paused, test_g0422_approval_template, test_g0424_paused_clis, test_g0426_spent_and_orient_order, test_g0427_cli_switch, test_g0428_acp_and_judge_exit, test_g0430_e2e4_fixes, test_g0434_publish_missing_worktree, test_g0437_panel_answers_needs_you, test_g0437b_role_rotation, test_g0440_replans_no_silent_judge, test_g0441_recheck_loops, test_g0443_pending_rows, test_g0444_model_switch, test_g0445_droid_usage_limit, test_g0446_silent_judges, test_g0447_all_role_rotation, test_g0448_model_rotation_all, test_g0449_limits_session_muse, test_g0450_session_holding, test_g0451_pins_warm, test_g0456_return_times, test_g0459_auto_hard_stop, test_g0464_diligence, test_g0466_limit_marks_agent, test_g0467_hermes_not_read_only, test_g0470_limit_texts, test_g0471_judge_reason
- Slice 3: test_g0472_refusal, test_g0473_guide_review_g0364, test_g0477_copilot_repair, test_g0485_guide_g0366, test_g0488_git_cap, test_g0495_gap_feed, test_g0503_goal_creation_rounds, test_g0504_role_draw, test_g0505_scan_dead, test_g0506_rounds_complete, test_g0508_ci_reason_count_log, test_g0509_task_uu, test_g0516_stale_start_rows, test_g0527_handled_gaps, test_g0533_owner_reasons, test_g0534_test_mode, test_g0537_hard_stop_line, test_g0538_plan_skip, test_g0544_close_by_merge, test_g0546_headroom, test_g0548_bedrock, test_g0550_bedrock_bench, test_g0551_bedrock_stop, test_g0552_bedrock_usage, test_g0553_bedrock_followup, test_g0554_bedrock_opencode, test_g0556_gap_waits, test_g0557_harness_gaps, test_g0558_logs, test_g0561_gaps, test_g0563_parallel_tasks, test_g0565_review, test_g0566_proxy_caps, test_g0568_fix_lock, test_g0576_bedrock_roles, test_g0577_parallel_proof, test_g0583_bedrock_draw, test_g0590_bedrock_report, test_g0593_daily_cap, test_g0595_test_mode_proof, test_g0595_vibe_builder_redraw, test_g0596_signin_assist, test_g0597_task_cap_open_mode, test_g0598_helper_tail, test_g0604_ruled_record, test_g0613_store_and_call_log, test_g0618_panel_flow, test_g0620_builder_write_rules, test_g0621_panel_never_list, test_g0623_bedrock_tokens_report
- Slice 4: test_g0624_cli_shapes, test_g0626_helper_denied, test_g0629_opencode_other_tools, test_g0631_shadow_backups, test_g0633_story_analogy, test_g0638_plan_error_text, test_g0639_ci_rerun, test_g0646_shadow_no_user, test_g0648_panel_write_table, test_g0648_task_cap, test_g0654_panel_judges, test_g0657_research, test_g0658_research_plan, test_g0659_agent_results, test_g0661_probe_usage, test_g0663_research_parse, test_g0664_tests_in_mind, test_g0665_websearch, test_g0666a_loop_budget_stop, test_g0666b_shadow_wording, test_g0667_rest, test_g0669_standin, test_g0670h_research, test_g0672n_roles, test_g0672o_order, test_g0672p_driver, test_g0672q_flow, test_g0672r_helpers, test_g0673s_dup, test_g0674c_store, test_g0676v_worst, test_g0676w_asks, test_g0677q2_leftover_age, test_g0677r_shadow, test_g0677s_creation, test_g0678_wire, test_g0679a_close, test_g0680f_close, test_g0681b_owner, test_g0681c_gaps, test_g0681d_judges, test_g0681e_image, test_g0681f_budget, test_g0682a_module, test_g0682b_growresearch, test_g0682c_chat, test_g0682d_goalpr, test_g0683_guide_asks, test_g0684b_budget_abstain, test_g0684c_saved_before_removed

Slices 5 to 9 remain (modules after tests/test_g0684c_saved_before_removed.py in the same order).

## Decisions log

- The runner is stdlib only and lives in tools/ (tools/ routes to a full CI run, so tools/ci_map.json needed no change beyond the regenerated reads).
- A runner false alarm class exists: code that compares time.time() with a file mtime. The runner shifts the first and not the second. The docstring of tools/runclock.py says so. Rule for the next slices: a module that fails only at shifted clocks is checked with plain unittest first; if that passes and the cause is an mtime compare, it is not a bomb.
- The one bomb is fixed in the test, not in umwayi/. No source file changed.
- Not covered: a child process the test starts has the real clock.
- Flow place: tests and CI shards, outside the goal flow. No step becomes automatic. The runner is the proof tool for slices 5 to 9.

## Open questions

- Should the runner also shift file mtimes it can see (os.utime on temp files)? Recommendation: no. It would grow the runner and hide real mtime logic. Keep the plain unittest check instead.
- Slices 5 to 9 (about 159 modules). Recommendation: run them with the same five clocks; the sweep took about 100 minutes for 150 modules on this Mac.

## Sources

- libfaketime, fetched 2026-12-29, https://github.com/wolfcw/libfaketime : "changes the date and time an application sees without changing the system clock", by loading into the process through the dynamic linker preload. Emulated: the same idea (the program sees a moved clock, the system clock stays), done in process for Python. Not emulated: the preload reaches child processes and C code, ours does not.
- FreezeGun (used in n13), https://github.com/spulec/freezegun : calls to date.today() and time.time() return the frozen time. Emulated: the replace before import idea, with a shifted clock.
