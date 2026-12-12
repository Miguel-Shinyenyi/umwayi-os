"""A stand-in for `umwayi goal loop all` in tests/test_deploy_driver.py. The mode is read from the file named by FAKE_LOOP.

Each start takes the first line of that file and removes it:
  exit N      print one line and exit with N
  restart     print the restart line of `goal loop` and exit 3
  drain       run until SIGUSR1, then print the drain line and exit 0
  deaf        ignore SIGUSR1 and SIGTERM and run on
"""
import os
import signal
import sys
import time

import fcntl

path = os.environ["FAKE_LOOP"]
with open(path, "r+", encoding="utf-8") as f:  # two stand-ins may start at once: each takes its own line
    fcntl.flock(f, fcntl.LOCK_EX)
    lines = f.read().split("\n")
    mode = lines[0] if lines and lines[0] else "exit 0"
    f.seek(0)
    f.truncate()
    f.write("\n".join(lines[1:]))
print(f"fake loop: {mode}; root {sys.argv[sys.argv.index('--root') + 1] if '--root' in sys.argv else '?'}", flush=True)
if mode.startswith("exit"):
    sys.exit(int(mode.split()[1]))
if mode == "restart":
    print("Loop: main was fast-forwarded to origin/main. Start the loop again to run the new code.")
    print("Start it with: umwayi goal loop all --wait-seconds 60", flush=True)
    sys.exit(3)
asked = []
if mode == "drain":
    signal.signal(signal.SIGUSR1, lambda *_a: asked.append(1))
else:
    signal.signal(signal.SIGUSR1, signal.SIG_IGN)
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
print("ready", flush=True)
while not asked:
    time.sleep(0.01)
print("Loop: asked to end after the work in hand (SIGUSR1). The goal loop ends. Nothing more starts.", flush=True)
sys.exit(0)
