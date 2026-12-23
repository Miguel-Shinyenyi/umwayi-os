# Amazon Bedrock route

## Purpose

Run umwayi-os helpers on Amazon Bedrock models through the AWS CLI v2. The route is one more route platform (`bedrock`, program `aws`), like Droid or Vibe, so an agent row of agents.yaml can name it as a judge, guide or tester. It is text only: one Converse call, no tools, so it never builds. It is a paid route (`free: false` in the route table) and public work only.

## Current state

Built in G-0548 (guide row G-0376, owner order 2026-12-23). Not run against a real account: every test uses a fake `aws` script. The first real call waits for the owner's recorded yes.

- Route: `umwayi/routetable.py` entry `bedrock`; platform words in `umwayi/routeplatform.py` (a TRIAL route, so a failure is logged and the seat shuffles). The route is off until the owner enables it (`DEFAULT_OFF` in `umwayi/clienable.py`).
- Argument list, built by `routeplatform.bedrock_argv`, with `PATH` standing for the temp file of the run:

```
aws bedrock-runtime converse --model-id MODEL --messages file://PATH/messages.json --inference-config maxTokens=4096 --region REGION --output json --no-cli-pager
```

  The prompt sits in `messages.json` (`[{"role":"user","content":[{"text":PROMPT}]}]`) inside a private folder (mode 0700, the file mode 0600) that goes away when the run ends. The list holds no prompt and no secret. The child environment is the route environment: `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_SESSION_TOKEN` and `AWS_BEARER_TOKEN_BEDROCK` are removed from it, and no new name is added.
- Model ids come from `models:` of the agent row, first id first. A usage limit moves a run to the next id (`umwayi/modelturn.py`, as for the other route CLIs). No id is written in code.
- Region: `providers.bedrock.region` of units.yaml, else `us-east-1`. It is an argument, never an environment word.
- Reply: the `text` blocks of `output.message.content[]` are joined; `toolUse` and `reasoningContent` blocks are skipped. Tokens: `usage.inputTokens` and `usage.outputTokens` are priced at `models.NAME.input` and `models.NAME.output` of units.yaml with `platforms.bedrock.reading: tokens`. A call that printed nothing failed and counts zero tokens.
- Limits: `ThrottlingException`, `ServiceQuotaExceededException` and `Too many requests` are a usage limit. The helper is out for one hour (`limitwindows.WINDOWS`) and the seat swaps by the same `UMWAYI_SEATS` rule as every other route. `ExpiredTokenException`, `AccessDeniedException` and `Unable to locate credentials` read as `no_login`.
- Refusals, each one fixed line: an Anthropic model id (`anthropic` or `claude` in it) gives `Bedrock: Anthropic models are not used on this route (Marketplace agreement)`; an agent with `writes: true` is refused (text only); no AWS login file gives `Bedrock: no AWS login found, route off`; a root that is not marked `public: true` or has no `bedrock` provider in units.yaml is refused before any call.
- Redaction: `scribe.scrub_message` and `deploy.container.scrub_head` remove an access key id, a 40 character secret key and a Bearer or `AWS_BEARER_TOKEN_BEDROCK=` pair.
- Image: `deploy/imagecmds.py` `AWSCLI_COMMANDS` is a checked download. The version (2.44.7) and the sha256 were read on 2026-12-23 after the owner allowed the download; the PGP signature was not verified (no gpg on the machine). `tests/test_g0548_bedrock.py` fails while either is a placeholder, so the image cannot ship with them.
- Not wired on purpose: the slice probe, the session probe, the judge probe and the sign in status command. Each would send a model call or an AWS call by itself, and the owner's rule is no automatic call.

## Set the credentials and turn the route on

The owner does this by hand. umwayi never creates, reads, prints or logs a key.

1. Open the login shell of the Modal app and run `export HOME=/logins`.
2. Run `aws configure`. Enter the access key id, the secret key, the region (`us-east-1`) and `json`. Enter a region, so both files are written. The files `~/.aws/credentials` and `~/.aws/config` land on the logins Volume like the files of other CLIs.
3. Put the text under Owner text below into agents.yaml and units.yaml (the owner's files). Fill the model prices from the AWS price page.
4. Enable the CLI: `python3 -m deploy.container cli PROJECT enable bedrock`.
5. Say yes in writing for the first real call (the credit rules below). Only then type `accept bedrock` in `.umwayi/routes-accepted.txt` if the route may take a seat in the shuffle. Without that line an agent row still runs when named.

With no file under `.aws` the gate check `sign in` fails with `Bedrock: no AWS login found, route off`.

## Credit rules (owner, 2026-12-23)

- Public umwayi-os work only. The run is refused in a root without `public: true`.
- Credits total US$120 (US$100 Free Tier, US$20 Bedrock playground). Stop all Bedrock runs when 5 percent of the credits is left: take the `cap_uu` of the provider as the credits left and lower it by hand.
- A UU cap per task: start a goal task with `--cap-uu N`.
- One small test call first, then wait for the billing check. If the card is charged, stop every Bedrock call and tell the owner.
- No Anthropic model on this route: the first call to one creates an AWS Marketplace agreement that can bill outside the credits.

## Owner text

For agents.yaml (illustrative ids; the owner chooses the roles and ids). `workdir` is a real folder outside the root:

```yaml
agents:
  - name: u-bedrock
    platform: bedrock
    command: aws
    workdir: /absolute/path/to/a/work/folder
    models:
      - openai.gpt-oss-120b-1:0
      - moonshot.kimi-k2-thinking
```

For units.yaml. The prices are the owner's; the rate block is a template with no number in it:

```yaml
platforms:
  bedrock:
    reading: tokens
providers:
  bedrock:
    cost_kind: paid
    region: us-east-1
    limit:
      cap_uu: 1000
# TODO owner: one block per model id of the agent row, micros of a dollar per million tokens, from the AWS price page.
# models:
#   openai.gpt-oss-120b-1:0:
#     input:
#       value: PRICE
#       date: YYYY-MM-DD
#       source: https://aws.amazon.com/bedrock/pricing/
#     output:
#       value: PRICE
#       date: YYYY-MM-DD
#       source: https://aws.amazon.com/bedrock/pricing/
```

A model id with no rate makes the run settle at the unknown worst case (`limits.unknown_worst_case`), so fill the block before the first run.

## Decisions log

| Date | Decision | Reason |
| --- | --- | --- |
| 2026-12-23 | The route is text only and refuses `writes: true` | A Converse call here has no tools, so a builder would write nothing and still spend credits. |
| 2026-12-23 | The prompt goes through a private file, `file://`, never the command line | A command line is visible to every process; the owner's rule is no secret and no prompt in argv. |
| 2026-12-23 | The route is off by default and has no probe, no session probe and no status command | Each is an automatic call; the owner's rule is no automatic call and a recorded yes first. |
| 2026-12-23 | No `AWS_*` name is added to the child environment; the login is the files under `~/.aws` | Like every other CLI sign in: files on the logins Volume. |
| 2026-12-23 | An Anthropic id is refused in code and in the agents.yaml check | A Marketplace agreement can bill outside the credits (guide G-0376). |

## Open questions

- The PGP signature of the AWS CLI zip (only the sha256 is pinned in `deploy/imagecmds.py`).
- Whether a builder role on Bedrock is wanted: it needs a tool loop that this route does not have.
- Whether the stop at 5 percent of the credits should read a `credits.yaml` reading like Muse does, in place of a hand lowered `cap_uu`.
- `maxTokens` is fixed at 4096 in code (`routeplatform.BEDROCK_MAX_TOKENS`); the owner may want it in units.yaml.
