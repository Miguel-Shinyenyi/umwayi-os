"""G-0551: the automatic stop of the Bedrock route when 5 percent of the credits is left (owner, 2026-12-23).

`credits.yaml` holds the owner's reading, in UU (one UU is one US cent):

    credits:
      bedrock:
        total_uu: 12000     # the credits in all (US$120)
        left_uu: 12000      # optional: the credits left when the billing page was read (default: total_uu)
        read: 2026-12-23    # the day the owner read the billing page

The credits left are `left_uu` (or `total_uu`) minus the Bedrock spend of the ledger from the day `read` on. The ledger knows days, not hours, so a
run of the day of the reading counts again (the safe side). A run with no settle counts at its reservation, a run of a model with no rate block
settles at the unknown worst case, and both are in the ledger already. At or under 5 percent of `total_uu` every Bedrock run is refused. A
missing, unreadable or future dated entry refuses with its own line. This module reads the values it is given: no file, no network, no AWS call.
"""
from __future__ import annotations

from datetime import date

STOP_PERCENT = 5
PLATFORM = "bedrock"
PLATFORMS = ("bedrock", "bedrock-aider")  # G-0380: the platforms that spend the Bedrock credits; the Aider route draws from the same credits.yaml reading
HARNESS_PLATFORM = "opencode"  # G-0557: OpenCode books its spend under its own platform, whatever the provider, so the ledger row alone cannot tell a Bedrock run
HARNESS_PROVIDER = "amazon-bedrock"  # from a free one: the rows of agents.yaml with this provider say which agent names are Bedrock runs
NO_READING = "Bedrock: no credit reading in credits.yaml, route off"
BYTES_PER_TOKEN = 4  # G-0566: the proxy sees bytes, not tokens; four bytes a token, so JSON framing makes the count high (the safe side)
WORST_MICROS_PER_MTOK = 2_500_000  # G-0566: the owner's price rule of the builder models (output at most US$2.50 per 1M), the floor of the unknown price


def stop_line(left: int, total: int) -> str:
    return f"Bedrock: stop, {STOP_PERCENT} percent of the credits is left (left {left} UU of {total})"


def harness_agents(agents) -> frozenset:
    """G-0557: the names of the agent rows that run OpenCode on Bedrock (platform `opencode`, provider `amazon-bedrock`). `agents` is the list that
    `agents.load` gives, or any objects with `name`, `platform` and `provider`. The Aider route has its own platform word and needs no name."""
    return frozenset(a.name for a in agents or () if getattr(a, "platform", None) == HARNESS_PLATFORM and getattr(a, "provider", None) == HARNESS_PROVIDER)


def spent_uu_since(ledger, read: str, harness_names=()) -> int:
    """The Bedrock UU of the ledger reserved on `read` or later: the settled micros, or the reservation when there is no settle. A run counts when its
    platform is one of PLATFORMS, or when it is an `opencode` run whose row names the provider `amazon-bedrock` (G-0561), or of an agent in `harness_names` (G-0557: an older row without a provider; both harness routes spend the same credits)."""
    micros = 0
    for run, r in ledger.reserves.items():
        by_provider = getattr(r, "provider", "") == HARNESS_PROVIDER  # G-0561: the row itself names the provider, so a renamed or removed agent row changes nothing
        if r.date < read or not (r.platform in PLATFORMS or (r.platform == HARNESS_PLATFORM and (by_provider or r.agent in harness_names))):
            continue
        s = ledger.settles.get(run)
        micros += s.micros if s is not None else r.micros
    return -(-micros // 10_000)  # units.MICROS_PER_UU, rounded up so a cent is never lost


def proxy_uu(by_model, models) -> int:
    """G-0566: the UU the credential proxy measured in a slice. `by_model` is `{model: (calls, bytes in, bytes out)}` (the usage file), `models` is
    `units.models` (`{model: {type: Rate}}`). Tokens are bytes // 4. A model, or a token type, with no rate is priced at the worst case: the larger of
    WORST_MICROS_PER_MTOK and the highest rate of that type in `models`. Rounded up to whole UU."""
    worst = {t: max([WORST_MICROS_PER_MTOK] + [r[t].value for r in (models or {}).values() if t in r]) for t in ("input", "output")}
    scaled = 0  # micros times one million
    for model, (_calls, n_in, n_out) in (by_model or {}).items():
        rates = (models or {}).get(model, {})
        price = {t: rates[t].value if t in rates else worst[t] for t in worst}
        scaled += (n_in // BYTES_PER_TOKEN) * price["input"] + (n_out // BYTES_PER_TOKEN) * price["output"]
    micros = -(-scaled // 1_000_000)
    return -(-micros // 10_000)  # micros rounded up, then UU rounded up


def extra_uu(spent_uu: int, baseline_uu: int, proxy: int) -> int:
    """G-0566: the proxy spend that the ledger does not show yet, so spend is never counted twice. `spent_uu` is the ledger spend now, `baseline_uu`
    the ledger spend when the slice began, `proxy` the proxy spend of the slice. The slice spend is the LARGER of the ledger's and the proxy's:
    the extra is `max(0, proxy - ledger spend of the slice)`."""
    return max(0, int(proxy) - max(0, spent_uu - baseline_uu))


def status(readings, ledger, today: str, harness_names=(), proxy: int = 0, baseline_uu: int = 0):
    """`(left_uu, total_uu)` of the credits, or None when there is no usable reading. `readings` is None when the file could not be read.
    G-0566: `proxy` (UU, see `proxy_uu`) and `baseline_uu` (the ledger spend at the start of the slice) add what the proxy measured and the ledger
    does not hold (`extra_uu`); 0 for both changes nothing."""
    r = (readings or {}).get(PLATFORM)
    if r is None or r.total_uu is None or date.fromisoformat(r.read) > date.fromisoformat(today):
        return None
    spent = spent_uu_since(ledger, r.read, harness_names)
    return max(0, r.left_uu - spent - extra_uu(spent, baseline_uu, proxy)), r.total_uu


def check(readings, ledger, today: str, harness_names=(), proxy: int = 0, baseline_uu: int = 0) -> str | None:
    """None when a Bedrock run may go on, else the fixed refusal line. G-0566: `proxy` and `baseline_uu` as in `status`; the `_reserve` check of
    agents.py passes neither (the proxy is not running yet), the stop watcher of the container passes both."""
    got = status(readings, ledger, today, harness_names, proxy, baseline_uu)
    if got is None:
        return NO_READING
    left, total = got
    if left * 100 <= total * STOP_PERCENT:
        return stop_line(left, total)
    return None


def line(readings, ledger, today: str, harness_names=()) -> list:
    """The `budget status` lines of the Bedrock credits: the reading, the credits left, and the stop when it applies."""
    if not (readings or {}).get(PLATFORM) and not ledger.reserves:
        return []
    got = status(readings, ledger, today, harness_names)
    if got is None:
        return [NO_READING]
    r = readings[PLATFORM]
    left, total = got
    out = [f"credits bedrock: {left} UU left of {total} (read {r.read}: {r.left_uu} UU, then the Bedrock spend of the ledger from that day on); "
           "billing can lag by up to an hour"]
    stop = check(readings, ledger, today, harness_names)
    if stop:
        out.append(stop)
    return out
