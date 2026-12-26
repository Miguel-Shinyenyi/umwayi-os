"""Q-1341: compare the Bedrock rates of units.yaml with the AWS list price. Pure: no file, no clock, no network.

`units.models` is `{model: {type: Rate}}` (micros of a dollar per 1M tokens). The list price is `bedrockgate.LIST_MICROS_PER_MTOK`. A rate more than
TOLERANCE_PERCENT above or below list gets one fixed line that names the model, the type, the rate, the list price and the corrected value."""
from umwayi import bedrockgate

TOLERANCE_PERCENT = 10
TYPES = ("input", "output")


def drift(models) -> list:
    """The rows `(model, type, rate, list)` of the rates that are more than TOLERANCE_PERCENT from list, sorted. A model with no list price is skipped."""
    out = []
    for model, rates in sorted((models or {}).items()):
        price = bedrockgate.LIST_MICROS_PER_MTOK.get(model)
        if price is None:
            continue
        for i, t in enumerate(TYPES):
            if t not in rates:
                continue
            value, listed = int(rates[t].value), price[i]
            if abs(value - listed) * 100 > TOLERANCE_PERCENT * listed:
                out.append((model, t, value, listed))
    return out


def lines(models) -> list:
    return [f"Bedrock rate: {m} {t} is {v} micros per 1M tokens, list price is {c}, set value: {c}" for m, t, v, c in drift(models)]


def corrected_yaml(models) -> str:
    """The units.yaml text of the drifting rates, for the owner to paste (the checker never edits units.yaml)."""
    rows = {}
    for m, t, _v, c in drift(models):
        rows.setdefault(m, []).append((t, c))
    return "".join(f"  {m}:\n" + "".join(f"    {t}:\n      value: {c}\n" for t, c in sorted(r, key=lambda x: TYPES.index(x[0]))) for m, r in rows.items())
