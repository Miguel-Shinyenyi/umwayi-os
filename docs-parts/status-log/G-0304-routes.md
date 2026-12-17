date: 2026-12-17
pr: 487
what: G-0304 part 1, the free CLI route table and the probe command
tests: python3 -m unittest tests.test_g0304_routes

The owner asked for every free command line helper to be added, with a switch between platforms when one runs out. This first change adds only the data and the test, not the switch. A new table lists eleven routes: Gemini, Antigravity, Codex, Copilot, Mistral Vibe, Kimi, Hermes, Amp, Droid, and Ollama on the laptop and on Modal. Each has its command, its non interactive flag, its roles, its limit message, its reset rule and its data use. All of them are disabled. A new command, `umwayi agent probe NAME`, sends one tiny read only prompt to a route in an empty scratch folder and records what happened: the exit code, the shape of the output, whether it needed a terminal and whether the sign in was enough. It prints and stores no key and no output text. A route turns on only with a recorded probe and the owner's own line of acceptance.

Think of a row of new tools on a shelf in a workshop. Each has a tag with what it claims to do, and a lock on the shelf. The probe is a test cut on scrap wood. The owner holds the key and turns it only after reading the result. The picture stops being true on one point: the tags were written from a plan, and a tag can be wrong until a real cut proves it.

The probe also has a sweep mode, `umwayi agent probe NAME --sweep`. It walks a short list of candidate models for a route, cheapest first, at medium effort, and records the first that answers. The table now holds each CLI's own model and effort flags. Whether a model is free stays `unknown` until the owner says so.

This change does not switch between routes, does not hand notes over, does not deploy to Modal, and does not run any real command line helper.
