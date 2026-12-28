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
  Cursor     the `.sha256` file that Cursor publishes next to the tarball of one build
             (`https://downloads.cursor.com/lab/2026.12.15-99da7c2/linux/x64/agent-cli-package.tar.gz.sha256`), the build and
             the path its own install script (`https://cursor.com/install`) uses, read 2026-12-21. Same host as the file.
  Grok       `npm install --global @xai-official/grok@1.0.116` is in `deploy/modal_projects.py` (EXTRA_HELPERS), not here.
Muse Code is the one named exception to the pin rule, by the owner's decision of 2026-12-17: its launcher follows a moving
channel and publishes no checksum we can pin. The line downloads the installer script to a file (no pipe), checks the
script against a pinned sha256 (G-0310 point 1), runs it as an unprivileged user, and records its sha256 and the version
it installed in `BUILD_INFO`. The launcher and the program the script fetches stay unpinned (see MUSE_COMMANDS below).
Hermes Agent is the second named exception, by the owner's yes of 2026-12-21 (G-0403): its installer script is checked against a
pinned sha256 and the checkout is pinned to one git commit, but the tools and Python packages the script fetches are not pinned.
Cursor and Hermes are new and unproven in a build, so each chain is wrapped by `guarded`: a failure at any step (a changed
checksum, a moved download, a program that will not start) removes what it installed, writes `NAME not installed at build` to
`BUILD_INFO`, and the image still builds. The slice then reports the program missing. Nothing else in the image is wrapped.
"""
from __future__ import annotations

import re
import shlex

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
# G-0677u (e2e 32: the Helpers line left out cursor and grok): the helpers whose program has another name than the helper word, or that the
# image installs beside the ten of `container.HELPER_COMMANDS`. (helper word, command). Cursor installs `agent` (CURSOR_UNPACK links it);
# Grok is the npm program `grok`; Hermes is the wrapper `hermes`. The helpers of ALWAYS_LISTED are named in the line even when missing.
EXTRA_VERSION_COMMANDS = (("cursor", "agent"), ("grok", "grok"), ("hermes", "hermes"))
ALWAYS_LISTED = ("cursor", "grok")  # hermes only when it is installed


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

# G-0403 (owner's yes 2026-12-21): Cursor Agent and Hermes Agent. Both are wrapped by `guarded` so a bad download or a changed
# script leaves the program absent and cannot fail the image build.
CURSOR_VERSION = "2026.12.15-99da7c2"  # the build that https://cursor.com/install pins, read 2026-12-21
CURSOR_FILE = "agent-cli-package.tar.gz"
CURSOR_URL = f"https://downloads.cursor.com/lab/{CURSOR_VERSION}/linux/x64/{CURSOR_FILE}"
CURSOR_SHA256 = "af67770ce88e20bd9271acf9f72f2b734aa8a1b4d2d3b557691358ced1c46343"  # the .sha256 file of that URL, same host
# The install script runs `tar --strip-components=1` and links `cursor-agent` as `agent` (the primary name) and `cursor-agent`.
CURSOR_UNPACK = ("mkdir -p /opt/cursor-agent && tar --strip-components=1 -xzf {file} -C /opt/cursor-agent && "
                 "test -x /opt/cursor-agent/cursor-agent && "
                 "ln -sf /opt/cursor-agent/cursor-agent /usr/local/bin/agent && "
                 "ln -sf /opt/cursor-agent/cursor-agent /usr/local/bin/cursor-agent && agent --version > /dev/null")
CURSOR_CLEANUP = "rm -rf /opt/cursor-agent /tmp/" + CURSOR_FILE + "; rm -f /usr/local/bin/agent /usr/local/bin/cursor-agent"

HERMES_INSTALLER_URL = "https://hermes-agent.nousresearch.com/install.sh"  # the second unpinned installer, named by URL
HERMES_INSTALLER_SHA256 = "3ed57075cda8a8301b3f39347852db0dbaad6fdd9c2f3c92c8719fd7b93cb084"  # install.sh as read 2026-12-25 (74213 bytes; the 2026-12-21 copy was 4ce214a9...; G-0680 reviewed: no eval, no base64, uv pinned by hash, the flags below still exist)
# The commit of the git tag v1.0.6 (peeled), the version the owner's Mac runs. `git ls-remote` read 2026-12-21. The pyproject
# at tag v1.0.8 says 1.0.6 and at v1.0.6 says 0.0.0, so the tag names and the files disagree: the commit is the pin, not the name.
HERMES_COMMIT = "bfc3c81caa2837c53baa6930c3c9a458b1c0acc0"
HERMES_USER = "hermesinst"
HERMES_DIR = "/opt/hermes"
_AS_HERMES = f"runuser -u {HERMES_USER} -- env HOME={HERMES_DIR} HERMES_HOME={HERMES_DIR}/home"
# Flags read in the script's own parser and --help on 2026-12-21: --commit, --dir, --hermes-home, --non-interactive,
# --skip-browser (no Chromium), --skip-computer-use, --no-gateway-service. The shell profile edits land in HOME=/opt/hermes.
# G-0404 (owner's yes 2026-12-21, option A): Hermes keeps its dependency state per data root (`<HERMES_HOME>/installs`,
# `<HERMES_HOME>/tools`) and refuses a tree owned by another uid. So the program lives in ONE data root,
# `/opt/hermes/home`, the wrapper below always uses it, and a slice hands `/opt/hermes` to the project user before anything
# starts (`deploy/container.py`, `hermes_handoff`). `HERMES_DISABLE_LAZY_INSTALLS=1` (read in hermes_cli/venv_sync.py at
# commit bfc3c81c) skips the dependency sync and the ownership check. `--version` and `--help` return before either, so they
# prove nothing: the build check is `hermes auth list`, which imports the config module (the one that needs `ruamel`).
HERMES_HOME_DIR = f"{HERMES_DIR}/home"
HERMES_WRAPPER = "/usr/local/bin/hermes"
HERMES_CHECK = "auth list"  # a real command; UNVERIFIED that it exits 0 with no credentials (read in the vendor source only)
_AS_NOBODY = f"runuser -u nobody -- env HOME=/tmp {HERMES_WRAPPER}"
# G-0666c (e2e31 F7): when the installer's sha256 is not the pinned one, the build prints the expected and the real hash (fixed words, no secret),
# writes `hermes installer sha256 changed` to the build info (the slice reads it: `Hermes: not installed (installer hash changed)`), and the
# chain fails, so `guarded` removes it. The pin is NOT changed here: a changed hash is read by the owner or a next run, then re-pinned on proof.
HERMES_HASH_MARK = "hermes installer sha256 changed"
HERMES_HASH_FAILED = (f"{{ real=\"$(sha256sum /tmp/hermes-install.sh | cut -d' ' -f1)\"; "
                      f"echo \"{HERMES_HASH_MARK}: expected {HERMES_INSTALLER_SHA256}, real $real\"; "
                      f"echo \"{HERMES_HASH_MARK}: expected {HERMES_INSTALLER_SHA256}, real $real\" >> {BUILD_INFO}; false; }}")
_HERMES_CHAIN = (
    f"useradd --system --no-create-home --home-dir {HERMES_DIR} --shell /usr/sbin/nologin {HERMES_USER} && "
    f"mkdir -p {HERMES_DIR} && chown -R {HERMES_USER} {HERMES_DIR} && "
    f"curl -fsSLo /tmp/hermes-install.sh {HERMES_INSTALLER_URL} && "
    f'{{ echo "{HERMES_INSTALLER_SHA256}  /tmp/hermes-install.sh" | sha256sum -c - && chmod a+r /tmp/hermes-install.sh || {HERMES_HASH_FAILED}; }} && '
    f"sha256sum /tmp/hermes-install.sh >> {BUILD_INFO} && "
    f"{_AS_HERMES} bash /tmp/hermes-install.sh --commit {HERMES_COMMIT} --dir {HERMES_DIR}/hermes-agent "
    f"--hermes-home {HERMES_HOME_DIR} --non-interactive --skip-browser --skip-computer-use --no-gateway-service && "
    f"bin=\"$(find {HERMES_DIR} -type f -path '*/bin/hermes' | head -n 1)\" && test -n \"$bin\" && "
    f"printf '#!/bin/sh\\nHERMES_HOME={HERMES_HOME_DIR} HERMES_DISABLE_LAZY_INSTALLS=1 exec %s \"$@\"\\n' \"$bin\" > {HERMES_WRAPPER} && "
    f"chmod 0755 {HERMES_WRAPPER} && chmod -R a+rX {HERMES_DIR} && "
    f"{_AS_HERMES} {HERMES_WRAPPER} {HERMES_CHECK} >> {BUILD_INFO} 2>&1 && "
    f"chown -R nobody {HERMES_DIR} && {_AS_NOBODY} {HERMES_CHECK} >> {BUILD_INFO} 2>&1 && "
    f"{_AS_NOBODY} --version >> {BUILD_INFO} 2>&1 && chown -R {HERMES_USER} {HERMES_DIR} && rm -f /tmp/hermes-install.sh"
)
HERMES_CLEANUP = f"rm -rf {HERMES_DIR} /tmp/hermes-install.sh; rm -f {HERMES_WRAPPER}"


def guarded(name: str, chain: str, cleanup: str, info: str = BUILD_INFO) -> str:
    """One shell line that cannot fail: run `chain`; on any failure run `cleanup` and write `NAME not installed at build` to
    `info`. `info` is a parameter so a test can run the line on a temporary file."""
    folder = info.rsplit("/", 1)[0]
    return f"mkdir -p {folder}; ( {chain} ) || ( {cleanup}; echo '{name} not installed at build' >> {info} ); true"


CURSOR_COMMANDS = (guarded("cursor", checked_download(CURSOR_URL, CURSOR_SHA256, CURSOR_FILE, CURSOR_UNPACK), CURSOR_CLEANUP),)
HERMES_COMMANDS = (guarded("hermes", _HERMES_CHAIN, HERMES_CLEANUP),)

# G-0548 (Amazon Bedrock): the AWS CLI v2 for Linux x86_64, the zip that AWS publishes (docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html,
# read 2026-12-23): `unzip`, then `aws/install -i DIR -b DIR`. A versioned file name is `awscli-exe-linux-x86_64-VERSION.zip`.
# The pin is real (G-0553 states what happened). Version 2.44.7 was read on 2026-12-23 from CHANGELOG.rst of aws/aws-cli, branch v2
# (raw.githubusercontent.com). Claude Code, the owner's builder session, downloaded the x86_64 zip over HTTPS from
# https://awscli.amazonaws.com/awscli-exe-linux-x86_64-2.44.7.zip with the owner's permission on 2026-12-23 and computed its sha256 with
# `shasum -a 256` (80820711 bytes). The unversioned latest zip of that day gave the same hash. The PGP signature was NOT verified (no gpg on
# that machine); AWS publishes a .sig and the key fingerprint FB5D B77F D5C1 18B8 0511 ADA8 A631 0ACC 4672 475C, but no checksum.
# The tests still refuse a placeholder value.
AWSCLI_VERSION = "2.44.7"  # read 2026-12-23 from the changelog of aws/aws-cli (branch v2); the zip of this version is the same file as the unversioned latest zip of that day
AWSCLI_FILE = f"awscli-exe-linux-x86_64-{AWSCLI_VERSION}.zip"
AWSCLI_URL = f"https://awscli.amazonaws.com/{AWSCLI_FILE}"
AWSCLI_SHA256 = "814ff4b326b77832924082ce5b23a562795d56972db977a6fe0a64ff683c7129"  # sha256 of the x86_64 zip, computed 2026-12-23 after a download over HTTPS; AWS publishes only a PGP signature, which was not verified (no gpg on that machine)
AWSCLI_UNPACK = ("unzip -q {file} -d /tmp/awscli-unpack && /tmp/awscli-unpack/aws/install -i /usr/local/aws-cli -b /usr/local/bin && "
                 "aws --version > /dev/null && rm -rf /tmp/awscli-unpack")
AWSCLI_COMMANDS = (checked_download(AWSCLI_URL, AWSCLI_SHA256, AWSCLI_FILE, AWSCLI_UNPACK),)

# G-0380 (Aider half, owner order 2026-12-24): Aider for the Bedrock route, in its own virtual environment so its exact pins (litellm and
# the rest) cannot touch any other tool. aider-chat 0.86.2 (PyPI, released 2026-02-12) needs Python >=3.10,<3.13; the image is
# `debian_slim(python_version="3.12")`, so `python3` is 3.12 (the line stops if it is not). boto3 is NOT a dependency of aider-chat: without it Aider
# asks to `pip install` it and hangs, so it is in the hashed set. `deploy/bedrock-aider-requirements.txt` holds 112 packages at exact versions with the
# sha256 of every fitting wheel (how it was made is in its header); `pip install --require-hashes --only-binary=:all: --no-deps` takes nothing else.
# The file itself is checked against AIDER_REQUIREMENTS_SHA256 first. The line is `guarded`: a failure leaves Aider absent and the image still builds.
# Not proven: no image was built, so no step of this line has run. A tool is not run at build except `aider --version`.
AIDER_VERSION = "0.86.2"
AIDER_DIR = "/opt/bedrock-aider"
AIDER_REQUIREMENTS = f"{AIDER_DIR}/requirements.txt"  # copied into the image by deploy/modal_projects.py from deploy/bedrock-aider-requirements.txt
AIDER_REQUIREMENTS_SHA256 = "a3cd5d4c4b04362ab48764a8414c5c7f2e65f52f20844252682da2379ad35aa6"  # sha256 of that repo file; a test recomputes it
AIDER_WHEEL_SHA256 = "64f6a0c66c9f4633ad9f479bca3e64ebcba02b9da03c6b604b74a44736b2416e"  # the aider_chat-0.86.2-py3-none-any.whl line of that file (PyPI digests, read 2026-12-24)
_AIDER_CHAIN = (f"python3 -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else 1)' && mkdir -p {AIDER_DIR} && "
                f'echo "{AIDER_REQUIREMENTS_SHA256}  {AIDER_REQUIREMENTS}" | sha256sum -c - && '
                f"python3 -m venv {AIDER_DIR}/venv && "
                f"{AIDER_DIR}/venv/bin/pip install --no-cache-dir --only-binary=:all: --require-hashes --no-deps -r {AIDER_REQUIREMENTS} && "
                f"{AIDER_DIR}/venv/bin/aider --version > /dev/null && ln -sf {AIDER_DIR}/venv/bin/aider /usr/local/bin/aider && test -x /usr/local/bin/aider")
AIDER_CLEANUP = f"rm -rf {AIDER_DIR}/venv; rm -f /usr/local/bin/aider"
AIDER_COMMANDS = (guarded("aider", _AIDER_CHAIN, AIDER_CLEANUP),)


# G-M0171: a checker for the pin rule at the top of this file. Like `pip install --require-hashes`, it refuses an install that names no
# exact version and no hash. A test runs it on every `*_COMMANDS` tuple above.
_SPLIT = re.compile(r"&&|\|\||;|\||\n")
_NPM_VERBS = ("install", "i", "add")
_PIP_VALUE_FLAGS = ("-i", "--index-url", "--extra-index-url", "-t", "--target", "--prefix", "-c", "--constraint", "--root", "-f", "--find-links")
_NPM_EXACT = re.compile(r"^(@[A-Za-z0-9._~-]+/)?[A-Za-z0-9._~-]+@\d+\.\d+\.\d+([-+][0-9A-Za-z.+-]+)?$")
_PIP_EXACT = re.compile(r"^[A-Za-z0-9._-]+(\[[A-Za-z0-9,._-]+\])?==\d[0-9A-Za-z.+!_-]*$")


def _words(part: str) -> list[str]:
    try:
        return shlex.split(part)
    except ValueError:
        return part.split()


def bare_installs(line: str) -> list[str]:
    """The `npm install` and `pip install` parts of one shell line that name no exact version and no hash. An empty list means none."""
    found: list[str] = []
    for part in _SPLIT.split(line):
        words = _words(part)
        for i, word in enumerate(words):
            base = word.rsplit("/", 1)[-1]
            if base == "npm" and i + 1 < len(words) and words[i + 1] in _NPM_VERBS:
                args = [w for w in words[i + 2:] if not w.startswith("-")]
                bad = [a for a in args if not _NPM_EXACT.match(a)] or ([] if args else ["(no package named)"])
                found.extend(f"npm install {b}" for b in bad)
            elif base in ("pip", "pip3") and i + 1 < len(words) and words[i + 1] == "install" or (
                    word == "pip" and i > 0 and words[i - 1] == "-m" and i + 1 < len(words) and words[i + 1] == "install"):
                rest = words[i + 2:]
                if "--require-hashes" in rest:
                    continue
                skip = False
                for w in rest:
                    if skip:
                        skip = False
                    elif w in ("-r", "--requirement", "-e", "--editable") or w in _PIP_VALUE_FLAGS:
                        skip = True
                        if w in ("-r", "--requirement", "-e", "--editable"):
                            found.append(f"pip install {w} (no --require-hashes)")
                    elif not w.startswith("-") and not _PIP_EXACT.match(w):
                        found.append(f"pip install {w}")
                # Exact version specifications are allowed without --require-hashes
                # (no extra checks needed)
                if not [w for w in rest if not w.startswith("-") and w not in ["-r", "--requirement", "-e", "--editable"]] and not any(f.startswith("pip install -") for f in found):
                    found.append("pip install (no package named)")
    return found


def all_image_commands() -> dict[str, tuple[str, ...]]:
    """Every module level `*_COMMANDS` tuple of this file, by name."""
    return {k: v for k, v in sorted(globals().items()) if k.endswith("_COMMANDS") and isinstance(v, tuple) and all(isinstance(x, str) for x in v)}
