"""The shell lines that put helper programs into the Modal image, apart from `npm install` or `pip install` of one exact version (G-0304 PR 4).

Each line here is a download that is checked before anything runs: the file goes to disk, `sha256sum -c` or `sha512sum -c`
compares it with a checksum written in this file, and only then is it unpacked. The one exception is Muse Code (below).
Never `curl ... | sh`, never `| bash`, never `latest`, never a range. A version and its checksum change together, in a
pull request, with the source of the checksum named next to it. No `modal` here, so a test can read it. Standard library
only.

Sources, read on 2026-12-17 and not rebuilt since (no image was built):
  Node.js    the `SHASUMS256.txt` of https://nodejs.org/dist/v24.24.0/ (the line of `node-v24.24.0-linux-x64.tar.xz`).
             It replaces the apt Node 18, because Kimi Code needs Node 24.15 or later.
  OpenCode   the `digest` field that GitHub shows for the release asset `opencode-linux-x64.tar.gz` of v2.3.0
             (the version `opencode --version` printed on the owner's Mac).
  Droid      the `.sha256` file that Factory publishes next to the binary of one version
             (`https://downloads.factory.ai/factory-cli/releases/1.36.0/linux/x64/droid.sha256`), the version and the
             path Factory's own install script uses. The checksum comes from the same host as the file, which proves the
             file was not damaged in transit, not that Factory is honest.
  Antigravity the manifest that Antigravity's own install script reads
             (`.../manifests/linux_amd64.json`): a versioned URL and its `sha512`. The Mac has 1.5.32, the manifest
             of Linux served 1.6.0 on 2026-12-17, so the image is one release ahead of the Mac.
Muse Code is the one named exception to the pin rule, by the owner's decision of 2026-12-17: its launcher follows a moving
channel and publishes no checksum we can pin. The line downloads the installer script to a file (no pipe), checks the
script against a pinned sha256 (G-0310 point 1), runs it as an unprivileged user, and records its sha256 and the version
it installed in `BUILD_INFO`. The launcher and the program the script fetches stay unpinned (see MUSE_COMMANDS below).
Left out, and why, is in docs-parts/known-limits/G-0304-deploy.md (Hermes Agent).
"""
from __future__ import annotations

NODE_VERSION = "24.24.0"
NODE_FILE = f"node-v{NODE_VERSION}-linux-x64.tar.xz"
NODE_URL = f"https://nodejs.org/dist/v{NODE_VERSION}/{NODE_FILE}"
NODE_SHA256 = "e18f625c59096773a08eabc889e41a9b44a265478ca3ad36441b66f8216dde17"

OPENCODE_VERSION = "2.3.0"
OPENCODE_FILE = "opencode-linux-x64.tar.gz"
OPENCODE_URL = f"https://github.com/anomalyco/opencode/releases/download/v{OPENCODE_VERSION}/{OPENCODE_FILE}"
OPENCODE_SHA256 = "fc0f81522aceeabac47693d88389efa2bc517ce74c2c38fd6967819fcc6e4d3b"


DROID_VERSION = "1.36.0"  # what `droid --version` printed on the owner's Mac
DROID_URL = f"https://downloads.factory.ai/factory-cli/releases/{DROID_VERSION}/linux/x64/droid"
DROID_SHA256 = "1b2fd5ee775d5795b592688a24efd7c67775324b68d5637910c5229a41bd913b"  # the .sha256 file of that path

AGY_VERSION = "1.6.0"
AGY_FILE = "cli_linux_x64.tar.gz"
AGY_URL = f"https://storage.googleapis.com/antigravity-public/antigravity-cli/{AGY_VERSION}-6289397793030144/linux-x64/{AGY_FILE}"
AGY_SHA512 = ("213ec4765c6d34a570a65755ab67ffb3f64888be7481e2359873aaaa828a99bda23e8b982375a560d05026b52fa12a4750e791b129"
              "b78659a35a4fc0669ca843")

MUSE_INSTALLER_URL = "https://dev.meta.ai/install.sh"  # the one unpinned installer, named by URL in the test and the docs
BUILD_INFO = "/opt/umwayi-os/build-info.txt"


def checked_download(url: str, checksum: str, filename: str, then: str) -> str:
    """One shell line: download `url` to a file, check its checksum (sha256 of 64 hex digits, sha512 of 128), run `then`
    on it, delete it."""
    path = f"/tmp/{filename}"
    tool = "sha512sum" if len(checksum) == 128 else "sha256sum"
    return " && ".join([f"curl -fsSLo {path} {url}", f'echo "{checksum}  {path}" | {tool} -c -', then.format(file=path),
                        f"rm -f {path}"])


NODE_COMMANDS = (
    checked_download(NODE_URL, NODE_SHA256, NODE_FILE,
                     "tar -xJf {file} -C /usr/local --strip-components=1 && " + f'test "$(node --version)" = "v{NODE_VERSION}"'),
)
# What is done with a downloaded archive. These are named so a test can run them on a fake archive in a temporary
# folder (`tests/test_g0313_g0314.py`). `{file}` is the checked download. Each line ends with the program's own
# `--version`, so a build that installed something that cannot start fails there and not in a slice (G-0313 point 3).
OPENCODE_UNPACK = ("mkdir -p /opt/opencode && tar -xzf {file} -C /opt/opencode && "
                   "bin=\"$(find /opt/opencode -type f -name opencode | head -n 1)\" && test -n \"$bin\" && "
                   "install -m 0755 \"$bin\" /usr/local/bin/opencode && test -x /usr/local/bin/opencode && "
                   "opencode --version > /dev/null")
OPENCODE_COMMANDS = (checked_download(OPENCODE_URL, OPENCODE_SHA256, OPENCODE_FILE, OPENCODE_UNPACK),)
DROID_UNPACK = "install -m 0755 {file} /usr/local/bin/droid && droid --version > /dev/null"
DROID_COMMANDS = (checked_download(DROID_URL, DROID_SHA256, "droid", DROID_UNPACK),)
# Antigravity: the archive holds one program. Its name is `antigravity` on the owner's Mac (the Homebrew package) and `agy`
# is the wrapper name this image gives it. No archive of this release was listed (nothing is downloaded outside a build),
# so either name is accepted, but exactly ONE file may match: none or two fails the build, so the choice never depends on
# the order of a folder. The wrapper bakes in the path found at build time and turns off the program's own updates.
AGY_UNPACK = ("mkdir -p /opt/agy && tar -xzf {file} -C /opt/agy && "
              "found=\"$(find /opt/agy -type f \\( -name antigravity -o -name agy \\))\" && "
              "test \"$(printf '%s\\n' \"$found\" | grep -c .)\" = 1 && bin=\"$found\" && "
              "chmod 0755 \"$bin\" && "
              "printf '#!/bin/sh\\nAGY_CLI_DISABLE_AUTO_UPDATE=true exec %s \"$@\"\\n' \"$bin\" > /usr/local/bin/agy && "
              "chmod 0755 /usr/local/bin/agy && test -x /usr/local/bin/agy && agy --version > /dev/null")
AGY_COMMANDS = (checked_download(AGY_URL, AGY_SHA512, AGY_FILE, AGY_UNPACK),)
# Muse Code: the file is downloaded, never piped. `install.sh` puts only the launcher in MUSE_INSTALL_DIR; the launcher
# fetches the program into the same folder (`MUSE_LAUNCHER_INSTALL=1`), and may need a sign in to do that. So the line
# tries it at build time and records the outcome in BUILD_INFO either way. A wrapper in /usr/local/bin starts the
# launcher with MUSE_NO_AUTO_UPDATE=1, so a slice never tries to write into the root-owned folder. If the program was not
# fetched at build, `muse` says so and the sign in check reads it as not signed in (unverified; no image was built).
MUSE_DIR = "/opt/muse/bin"
MUSE_USER = "museinst"
MUSE_INSTALLER_SHA256 = "5196d820127a241211c96cf38f0b2e30cff8506a82e9da9508cd5f826632a0ca"  # install.sh as read 2026-12-17
_AS_MUSE = f"runuser -u {MUSE_USER} -- env HOME=/opt/muse MUSE_INSTALL_DIR={MUSE_DIR} MUSE_NO_MODIFY_PATH=1"
MUSE_COMMANDS = (
    f"mkdir -p /opt/umwayi-os && useradd --system --no-create-home --home-dir /opt/muse --shell /usr/sbin/nologin {MUSE_USER} && "
    f"mkdir -p {MUSE_DIR} && chown -R {MUSE_USER} /opt/muse && "
    f"curl -fsSLo /tmp/muse-install.sh {MUSE_INSTALLER_URL} && "
    f'echo "{MUSE_INSTALLER_SHA256}  /tmp/muse-install.sh" | sha256sum -c - && '
    f"sha256sum /tmp/muse-install.sh > {BUILD_INFO} && {_AS_MUSE} bash /tmp/muse-install.sh && "
    f"({_AS_MUSE} MUSE_LAUNCHER_INSTALL=1 {MUSE_DIR}/muse >> {BUILD_INFO} 2>&1 || "
    f"echo 'muse program not fetched at build' >> {BUILD_INFO}) && "
    f"({_AS_MUSE} {MUSE_DIR}/muse --version >> {BUILD_INFO} 2>&1 || true) && "
    f"printf '#!/bin/sh\\nMUSE_NO_AUTO_UPDATE=1 exec {MUSE_DIR}/muse \"$@\"\\n' > /usr/local/bin/muse && "
    "chmod 0755 /usr/local/bin/muse && chmod -R a+rX /opt/muse && rm -f /tmp/muse-install.sh && test -x /usr/local/bin/muse",
)
