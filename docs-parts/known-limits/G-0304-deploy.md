section: Modal
title: The deploy pipeline and the helper sign-in in a container (G-0304 PR 4)
number: 525

A merge to main deploys to Modal only after the tests of that merge pass, through `.github/workflows/deploy.yml`. Nothing in it ran for real: no image was built, no `modal deploy` was run, and the workflow has never run on GitHub. It deploys nothing until the owner sets the GitHub secrets `MODAL_TOKEN_ID` and `MODAL_TOKEN_SECRET`, and the accounts web app only when the variable `DEPLOY_ACCOUNTS` is `true`.

- No API key is used anywhere. The Secret `umwayi-helper` and the key variables `ANTHROPIC_API_KEY` and `OPENCODE_API_KEY` are gone from the container. The Secret `umwayi-cli-signin` replaces it and must exist before a deploy, because Modal has no optional Secret.
- Only Claude Code can be signed in by a variable (`CLAUDE_CODE_OAUTH_TOKEN` from `claude setup-token`). Codex, Muse Code, OpenCode and Gemini CLI keep login files, so nothing is built for them: where their login state lives is an owner decision in `docs/modal-deploy.md`.
- umwayi's own Claude gate refuses that token unless the Claude agent in the project's `agents.yaml` has `token_env` and `confine: true`. `agents.yaml` is the owner's file and was not changed. Whether `confine: true` works on Modal is unverified.
- OpenCode has no status command whose exit code means signed in, so it is reported as `sign_in_unchecked` and the panel counts at most 2 of 3 platforms in a container.
- The image installs Claude Code `2.1.346` and Codex `0.178.0` only. OpenCode is left out because its 2.x release is not on npm (the newest there is 1.x). Gemini CLI `0.74.0` needs Node 20 and the image's Node is 18. Muse Code is not on npm.
- Whether `claude auth status` reads `CLAUDE_CODE_OAUTH_TOKEN`, and whether `python -m modal deploy` finds the `deploy` package from the repository root on the runner, are unverified.
