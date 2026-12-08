"""Run umwayi-os tests on a Modal Linux container (G-0170): the first steps toward a long goal in the cloud.

The owner signs in once on the Mac (`python3 -m modal setup`); this file never reads, writes or asks for a token. It is started with
`modal run`, never deployed as a standing app, so nothing keeps running or spending after a run ends.

    modal run deploy/modal_app.py --suite smoke      # a few fast modules: does umwayi import and run on this Linux image
    modal run deploy/modal_app.py --suite goal       # the goal suite: the supervisor end to end with fake helpers, no model
    modal run deploy/modal_app.py --suite landlock   # the Landlock tests: does this container's kernel offer Landlock

Each run is one container with one CPU, 2 GiB and a 30 minute timeout, and no secret is attached. The result (suite, exit code, the
unittest summary line) is written to the Modal Volume `umwayi-os-root` under `results/`, and printed. A real goal with a real helper is
a later step (docs/modal-deploy.md).
"""
from __future__ import annotations

import pathlib

import modal

APP_NAME = "umwayi-os-test"
VOLUME_NAME = "umwayi-os-root"
REMOTE_REPO = "/opt/umwayi-os"
STATE = "/data"
TIMEOUT_S = 1800  # 30 minutes
SUITES = {
    "smoke": ["tests.test_logbook", "tests.goal.test_packet", "tests.goal.test_verdict"],
    "goal": ["discover", "-s", "tests/goal", "-t", "."],
    "landlock": ["tests.test_confine", "tests.test_landlock_probe", "tests.test_bypass_paths"],
}
REPO = pathlib.Path(__file__).resolve().parent.parent

image = (
    modal.Image.debian_slim(python_version="3.12")
    .apt_install("git")
    .add_local_dir(REPO, remote_path=REMOTE_REPO,
                   ignore=[".git", "**/.git", "**/node_modules", "**/__pycache__", ".umwayi", "memory/private"])
)
volume = modal.Volume.from_name(VOLUME_NAME, create_if_missing=True)
app = modal.App(APP_NAME, image=image)


def summary(text: str) -> str:
    """The last `Ran N tests` line and the verdict line of unittest's output, nothing else."""
    lines = [ln.strip() for ln in text.splitlines()]
    ran = [ln for ln in lines if ln.startswith("Ran ")]
    verdict = [ln for ln in lines if ln.startswith(("OK", "FAILED"))]
    return " ".join([ran[-1] if ran else "Ran ?", verdict[-1] if verdict else "no verdict"])


@app.function(volumes={STATE: volume}, timeout=TIMEOUT_S, cpu=1.0, memory=2048)
def run_suite(suite: str) -> dict:
    import datetime
    import json
    import os
    import subprocess

    if suite not in SUITES:
        return {"suite": suite, "exit": 64, "summary": "unknown suite"}
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": "/tmp", "LANG": "C.UTF-8", "PYTHONPATH": REMOTE_REPO}
    git = ["git", "config", "--global"]
    for key, value in (("user.name", "umwayi-os test"), ("user.email", "test@invalid"), ("init.defaultBranch", "main")):
        subprocess.run([*git, key, value], env=env, check=False)
    p = subprocess.run(["python3", "-B", "-m", "unittest", *SUITES[suite]], cwd=REMOTE_REPO, env=env,
                       capture_output=True, text=True, timeout=TIMEOUT_S - 120, check=False)
    result = {"suite": suite, "exit": p.returncode, "summary": summary(p.stdout + "\n" + p.stderr),
              "when": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
              "kernel": os.uname().release}
    os.makedirs(f"{STATE}/results", exist_ok=True)
    with open(f"{STATE}/results/{result['when']}-{suite}.json", "w", encoding="utf-8") as f:
        json.dump(result, f)
    volume.commit()
    return result


@app.local_entrypoint()
def main(suite: str = "smoke"):
    r = run_suite.remote(suite)
    print(f"suite {r['suite']}: exit {r['exit']}, {r['summary']}, kernel {r.get('kernel', '?')}")
