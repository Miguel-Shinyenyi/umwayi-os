section: Config audit (try 07)
title: Short generic config keys match broadly, so their used verdict is weak
number: 502

The Opt-12 audit counts a key as used when its string appears as a dict key
or attribute read anywhere under umwayi, deploy or tools. For distinctive
keys such as `credits_uu` or `jobs_file` that is a real proof of use. For
short generic keys such as `name`, `at`, `run`, `day` or `type` the same
match fires on unrelated code, so `used` only means no reader was proven
absent. The ratchet test still fails when any key loses every match, which
is the case that matters: a key nobody reads at all. A stricter match (the
config's own validator module first) would strengthen the verdict for the
generic keys.
