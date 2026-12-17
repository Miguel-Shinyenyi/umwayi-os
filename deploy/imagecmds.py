"""The shell lines that put helper programs into the Modal image, apart from `npm install` of one exact version (G-0304 PR 4).

Each line here is a download that is checked before anything runs: the file goes to disk, `sha256sum -c` compares it with
a checksum written in this file, and only then is it unpacked. Never `curl ... | sh`, never `latest`, never a range. A
version and its checksum change together, in a pull request, with the source of the checksum named next to it.
No `modal` here, so a test can read it. Standard library only.

Sources, read on 2026-12-17 and not rebuilt since (no image was built):
  Node.js   the `SHASUMS256.txt` of https://nodejs.org/dist/v22.24.0/ (the line of `node-v22.24.0-linux-x64.tar.xz`).
            It replaces the apt Node 18, because Gemini CLI needs Node 20 or later.
  OpenCode  the `digest` field that GitHub shows for the release asset `opencode-linux-x64.tar.gz` of v2.3.0
            (the version `opencode --version` printed on the owner's Mac).
  Kiro CLI  the `index.json` of https://prod.download.cli.kiro.dev/stable/ (the `sha256` of the package
            `3.3.0/kirocli-x86_64-linux.zip`), read the way Kiro's own install script reads it. The zip carries its own
            `install.sh`, which runs only after the checksum passed (the standalone, global install of that script).
Left out, and why: Muse Code. Its own launcher (`https://api.meta.ai/muse-launcher.sh`) downloads the program after a
sign in and follows a moving channel (`muse-stable`) with its own updates, so no version of it can be pinned with a
checksum of ours at image build.
"""
from __future__ import annotations

NODE_VERSION = "22.24.0"
NODE_FILE = f"node-v{NODE_VERSION}-linux-x64.tar.xz"
NODE_URL = f"https://nodejs.org/dist/v{NODE_VERSION}/{NODE_FILE}"
NODE_SHA256 = "d97f6cf3dcda8aac8401ffc168b0e6b6debb387a10816752e40e4bc88de33fa2"

KIRO_VERSION = "3.3.0"  # what `kiro-cli --version` printed on the owner's Mac
KIRO_FILE = "kirocli-x86_64-linux.zip"
KIRO_URL = f"https://prod.download.cli.kiro.dev/stable/{KIRO_VERSION}/{KIRO_FILE}"
KIRO_SHA256 = "018e7d19124ebf5088bc33b12dcafa5c7e8de745ae491df024afebcd19f36b62"

OPENCODE_VERSION = "2.3.0"
OPENCODE_FILE = "opencode-linux-x64.tar.gz"
OPENCODE_URL = f"https://github.com/anomalyco/opencode/releases/download/v{OPENCODE_VERSION}/{OPENCODE_FILE}"
OPENCODE_SHA256 = "fc0f81522aceeabac47693d88389efa2bc517ce74c2c38fd6967819fcc6e4d3b"


def checked_download(url: str, sha256: str, filename: str, then: str) -> str:
    """One shell line: download `url` to a file, check its sha256, run `then` on it, delete it."""
    path = f"/tmp/{filename}"
    return " && ".join([f"curl -fsSLo {path} {url}", f'echo "{sha256}  {path}" | sha256sum -c -', then.format(file=path),
                        f"rm -f {path}"])


NODE_COMMANDS = (
    checked_download(NODE_URL, NODE_SHA256, NODE_FILE,
                     "tar -xJf {file} -C /usr/local --strip-components=1 && " + f'test "$(node --version)" = "v{NODE_VERSION}"'),
)
OPENCODE_COMMANDS = (
    checked_download(OPENCODE_URL, OPENCODE_SHA256, OPENCODE_FILE, "tar -xzf {file} -C /usr/local/bin opencode"),
)
KIRO_COMMANDS = (
    checked_download(KIRO_URL, KIRO_SHA256, KIRO_FILE,
                     "unzip -q {file} -d /tmp/kirocli-x && KIRO_CLI_SKIP_SETUP=1 KIRO_CLI_NO_MODIFY_PATH=1 "
                     "KIRO_CLI_INSTALL_GLOBAL=1 /tmp/kirocli-x/kirocli/install.sh && rm -rf /tmp/kirocli-x"),
)
