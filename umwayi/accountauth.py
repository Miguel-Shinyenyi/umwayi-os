"""Sign in with Google and sign up (muse try 8, part 2).

Pure code: no network, and no clock except a passed `now`. The host fetches
Google's public keys and reads the client id and the session key from its own
secrets. Tests pass fake keys and an obviously fake session key.

The module holds three things. `verify_id_token` checks a Google OpenID
Connect id token (an RS256 JWT) against caller given keys and returns the
verified identity. `make_session` and `read_session` mint and read HMAC
signed session tokens. `sign_in` turns a verified identity into a user
through the part 1 store, creating the user on first sight (sign up).

A key in `keys` is a dict with `n` and `e` ints (an `(n, e)` pair works
too). The client id is the plain string the owner configured on the host.
The session key is bytes or text. Stamps for tokens are seconds since the
epoch (int or float). The `now` for `sign_in` is the store stamp from part 1.

Every refusal raises AuthRefused with one fixed line and no detail.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import math
import re

from umwayi import accounts
from umwayi import fsutil

__all__ = [
    "SIGNIN_MAX",
    "SIGNIN_RESET_LINE",
    "SIGNIN_CLEAR_COMMAND",
    "clear_signin_lock",
    "SIGNIN_UNKNOWN_MAX",
    "SIGNIN_LOCK_S",
    "SIGNIN_WINDOW_S",
    "check_signin_rate",
    "AuthRefused",
    "AUTH_REFUSED",
    "SESSION_TTL_S",
    "rsa_pkcs1_sha256_verify",
    "verify_id_token",
    "make_session",
    "read_session",
    "sign_in",
]

AUTH_REFUSED = "The sign in could not be verified."
SIGNIN_MAX = 10  # attempts per source in the window, counted whether they succeed or not (G-0306 point 6)
SIGNIN_WINDOW_S = 600
SIGNIN_UNKNOWN_MAX = 30  # the shared bucket of callers with no known source: three times a known source (G-0338 point 1)
SIGNIN_CLEAR_COMMAND = ("python3 -c 'import sys, time; from umwayi import accountauth; "
                        "sys.exit(accountauth.main(sys.argv[1:], now=time.strftime(\"%Y-%m-%dT%H:%M:%SZ\", time.gmtime())))' "
                        "clear-lock --store DIR")  # the owner command, G-0343 point 1 (DIR holds `accounts/`); G-0374: it passes the time for the audit line
SIGNIN_CLEAR_AUDIT = "signin-clear-audit"  # G-0345 point 4: one line per run, `{"at": time, "what": "cleared"|"none"}`, in the store folder
SIGNIN_RESET_LINE = ("The sign in rate record could not be read and was reset. Every sign in is refused for 5 minutes; "
                     "the owner clears this now with: " + SIGNIN_CLEAR_COMMAND)
SIGNIN_LOCK_S = 300  # a corrupt rate record locks every sign in for five minutes (fail closed, G-0338 point 1)
SIGNIN_SOURCES_MAX = 2000  # sources kept in the record; the oldest go first
SESSION_TTL_S = 86400
_IAT_SKEW_S = 60
_ID_RE = re.compile(r"[0-9a-f]{16}")
_GOOGLE_ISSUERS = ("accounts.google.com", "https://accounts.google.com")
_SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


class AuthRefused(Exception):
    """A refusal. The message is always one fixed line with no detail."""


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(part) -> bytes:
    if not isinstance(part, str) or not part:
        raise AuthRefused(AUTH_REFUSED)
    try:
        padded = part + "=" * (-len(part) % 4)
        return base64.b64decode(padded.encode("ascii"), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error, UnicodeEncodeError):
        raise AuthRefused(AUTH_REFUSED)


def _bad_constant(_value):
    raise AuthRefused(AUTH_REFUSED)


def _json_part(part):
    try:
        text = _b64url_decode(part).decode("utf-8")
    except UnicodeDecodeError:
        raise AuthRefused(AUTH_REFUSED)
    try:
        return json.loads(text, parse_constant=_bad_constant)
    except ValueError:
        raise AuthRefused(AUTH_REFUSED)


def _is_stamp(value) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def _key_parts(key):
    if (
        isinstance(key, dict)
        and isinstance(key.get("n"), int)
        and isinstance(key.get("e"), int)
    ):
        return key["n"], key["e"]
    if (
        isinstance(key, (tuple, list))
        and len(key) == 2
        and isinstance(key[0], int)
        and isinstance(key[1], int)
    ):
        return key[0], key[1]
    raise AuthRefused(AUTH_REFUSED)


def rsa_pkcs1_sha256_verify(n, e, message, signature) -> bool:
    """True when `signature` signs `message` under the RSA key (`n`, `e`).

    The check is PKCS1 v1.5 with SHA-256, in pure int arithmetic. Any bad
    shape gives False instead of raising, so the caller refuses its way.
    """
    if (
        not isinstance(n, int)
        or not isinstance(e, int)
        or isinstance(n, bool)
        or isinstance(e, bool)
        or n <= 0
        or e < 3
        or not isinstance(message, (bytes, bytearray))
        or not isinstance(signature, (bytes, bytearray))
    ):
        return False
    message = bytes(message)
    signature = bytes(signature)
    try:
        size = (n.bit_length() + 7) // 8
        if len(signature) != size:
            return False
        value = int.from_bytes(signature, "big")
        if value <= 0 or value >= n:
            return False
        block = pow(value, e, n).to_bytes(size, "big")
    except (ValueError, OverflowError):
        return False
    tail = _SHA256_PREFIX + hashlib.sha256(message).digest()
    # The block is 0x00 0x01 PS 0x00 tail, with PS all 0xFF, at least 8 long.
    if len(block) < len(tail) + 11:
        return False
    if block[0] != 0 or block[1] != 1:
        return False
    end = block.find(b"\x00", 2)
    if end < 10:
        return False
    if block[2:end] != b"\xff" * (end - 2):
        return False
    return hmac.compare_digest(block[end + 1 :], tail)


def verify_id_token(token, keys, client_id, now, verify_signature=None):
    """The verified identity for a Google id token, or a refusal.

    The token must be an RS256 JWT whose header names a kid in `keys`, whose
    signature checks out, whose iss is Google, whose aud equals `client_id`,
    whose exp is after `now`, whose iat is at most 60 s past `now`, and whose
    email_verified is true. The answer is `{"email", "name", "sub"}` with the
    email lowercased and the name falling back to the email local part.
    A passed `verify_signature(key, signing_input, signature)` replaces the
    pure check; anything else stays the same.
    """
    if not isinstance(token, str):
        raise AuthRefused(AUTH_REFUSED)
    if not isinstance(keys, dict) or not keys:
        raise AuthRefused(AUTH_REFUSED)
    if not isinstance(client_id, str) or not client_id:
        raise AuthRefused(AUTH_REFUSED)
    if not _is_stamp(now):
        raise AuthRefused(AUTH_REFUSED)
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthRefused(AUTH_REFUSED)
    header = _json_part(parts[0])
    payload = _json_part(parts[1])
    signature = _b64url_decode(parts[2])
    if not isinstance(header, dict) or not isinstance(payload, dict):
        raise AuthRefused(AUTH_REFUSED)
    if header.get("alg") != "RS256":
        raise AuthRefused(AUTH_REFUSED)
    kid = header.get("kid")
    if not isinstance(kid, str) or kid not in keys:
        raise AuthRefused(AUTH_REFUSED)
    try:
        signing_input = (parts[0] + "." + parts[1]).encode("ascii")
    except UnicodeEncodeError:
        raise AuthRefused(AUTH_REFUSED)
    if verify_signature is not None:
        try:
            ok = verify_signature(keys[kid], signing_input, signature)
        except AuthRefused:
            raise
        except Exception:  # noqa: BLE001  a failing injected check refuses, with no detail
            raise AuthRefused(AUTH_REFUSED)
        if not ok:
            raise AuthRefused(AUTH_REFUSED)
    else:
        n, e = _key_parts(keys[kid])
        if not rsa_pkcs1_sha256_verify(n, e, signing_input, signature):
            raise AuthRefused(AUTH_REFUSED)
    if payload.get("iss") not in _GOOGLE_ISSUERS:
        raise AuthRefused(AUTH_REFUSED)
    if payload.get("aud") != client_id:
        raise AuthRefused(AUTH_REFUSED)
    exp = payload.get("exp")
    if not _is_stamp(exp) or not exp > now:
        raise AuthRefused(AUTH_REFUSED)
    iat = payload.get("iat")
    if not _is_stamp(iat) or not iat <= now + _IAT_SKEW_S:
        raise AuthRefused(AUTH_REFUSED)
    if payload.get("email_verified") is not True:
        raise AuthRefused(AUTH_REFUSED)
    email = payload.get("email")
    if not isinstance(email, str):
        raise AuthRefused(AUTH_REFUSED)
    email = email.strip().lower()
    if not email or "@" not in email or any(ch.isspace() for ch in email):
        raise AuthRefused(AUTH_REFUSED)
    sub = payload.get("sub")
    if not isinstance(sub, str) or not sub:
        raise AuthRefused(AUTH_REFUSED)
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        name = email.partition("@")[0]
    return {"email": email, "name": name, "sub": sub}


def _session_key(key) -> bytes:
    if isinstance(key, str):
        key = key.encode("utf-8")
    if not isinstance(key, bytes) or not key:
        raise AuthRefused(AUTH_REFUSED)
    return key


def make_session(user_id, key, now, ttl_s=86400):
    """A session token for `user_id`: `v1.<payload>.<mac>`, HMAC SHA-256."""
    if not isinstance(user_id, str) or _ID_RE.fullmatch(user_id) is None:
        raise AuthRefused(AUTH_REFUSED)
    raw_key = _session_key(key)
    if not _is_stamp(now) or not _is_stamp(ttl_s) or not ttl_s > 0:
        raise AuthRefused(AUTH_REFUSED)
    try:
        payload = {"uid": user_id, "exp": now + ttl_s}
        body = _b64url_encode(
            json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
        )
    except (TypeError, ValueError):
        raise AuthRefused(AUTH_REFUSED)
    mac = hmac.new(raw_key, ("v1." + body).encode("ascii"), hashlib.sha256).digest()
    return "v1." + body + "." + _b64url_encode(mac)


def read_session(token, key, now):
    """The user id for a session token, or a refusal when expired or altered."""
    if not isinstance(token, str):
        raise AuthRefused(AUTH_REFUSED)
    raw_key = _session_key(key)
    if not _is_stamp(now):
        raise AuthRefused(AUTH_REFUSED)
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != "v1":
        raise AuthRefused(AUTH_REFUSED)
    mac = _b64url_decode(parts[2])
    try:
        signing_input = ("v1." + parts[1]).encode("ascii")
    except UnicodeEncodeError:
        raise AuthRefused(AUTH_REFUSED)
    expected = hmac.new(raw_key, signing_input, hashlib.sha256).digest()
    if not hmac.compare_digest(mac, expected):
        raise AuthRefused(AUTH_REFUSED)
    payload = _json_part(parts[1])
    if not isinstance(payload, dict):
        raise AuthRefused(AUTH_REFUSED)
    uid = payload.get("uid")
    if not isinstance(uid, str) or _ID_RE.fullmatch(uid) is None:
        raise AuthRefused(AUTH_REFUSED)
    exp = payload.get("exp")
    if not _is_stamp(exp) or not exp > now:
        raise AuthRefused(AUTH_REFUSED)
    return uid


def sign_in(store, admin_emails, identity, now):
    """The user for a verified identity, creating it on first sight.

    The email finds the user; a new email signs up through the part 1 store,
    with admin only for an email in `admin_emails` and the display name rules
    of part 1. A second sign in returns the same user. Two threads signing in
    the same new email create one user. The email never goes in a path: the
    store keys users by id and the lookup compares emails in memory.
    """
    if not isinstance(identity, dict):
        raise AuthRefused(AUTH_REFUSED)
    email = identity.get("email")
    name = identity.get("name")
    sub = identity.get("sub")
    if (
        not isinstance(email, str)
        or not email
        or not isinstance(name, str)
        or not name
        or not isinstance(sub, str)
        or not sub
    ):
        raise AuthRefused(AUTH_REFUSED)
    try:
        return accounts.create_user(store, email, name, admin_emails, now)
    except accounts.AccountsError:
        pass
    try:
        with store.locked():
            for existing in store.list():
                if existing["email"] == email.strip().lower():
                    return existing
    except accounts.AccountsError:
        raise AuthRefused(AUTH_REFUSED)
    raise AuthRefused(AUTH_REFUSED)


def _signin_locked(store, tick) -> bool:
    """True while the short lock written after a corrupt rate record is on. An unreadable lock file counts as locked."""
    path = store.counter_path("signin-lock")
    try:
        until = json.loads(fsutil.read_regular(path, 1024).decode("utf-8"))
    except FileNotFoundError:
        return False
    except (OSError, ValueError):
        return True
    if isinstance(until, bool) or not isinstance(until, int):
        return True
    return tick < until


def check_signin_rate(store, source, now, log=None):
    """Count one sign in attempt for this source and refuse the 11th within ten minutes with RATE_LIMITED.

    The source is hashed before it is stored, so the record holds no address. A source that is not a non blank
    string shares one bucket, which allows SIGNIN_UNKNOWN_MAX attempts so that one anonymous caller cannot lock out
    every other (G-0307 point 5). A record that cannot be read or has a bad shape fails CLOSED (G-0338 point 1): the
    record is replaced by an empty one, every sign in is refused with RATE_LIMITED for SIGNIN_LOCK_S seconds, and `log`
    (when callable) gets one fixed line, SIGNIN_RESET_LINE, with no source, hash or record text. Stamps older than the
    window and the oldest sources past SIGNIN_SOURCES_MAX are dropped on every write. It returns None."""
    tick = int(now)
    known = isinstance(source, str) and bool(source.strip())
    key = hashlib.sha256(str(source if known else "unknown").encode("utf-8")).hexdigest()[:16]
    limit = SIGNIN_MAX if known else SIGNIN_UNKNOWN_MAX
    corrupt = False
    path = store.counter_path("signin-rate")
    with store.locked():
        if _signin_locked(store, tick):
            raise accounts.AccountsError(accounts.RATE_LIMITED)
        try:
            data = fsutil.read_regular(path, 256 * 1024)
            record = json.loads(data.decode("utf-8"))
        except FileNotFoundError:
            record = {}
        except (OSError, ValueError):
            record = None
        if record is not None and (not isinstance(record, dict) or any(
                not isinstance(v, list) or any(isinstance(x, bool) or not isinstance(x, int) for x in v)
                for v in record.values())):
            record = None
        if record is None:
            corrupt = True
            record = {}
        if corrupt:
            path.parent.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(path, b"{}\n")
            fsutil.atomic_write(store.counter_path("signin-lock"), (json.dumps(tick + SIGNIN_LOCK_S) + "\n").encode("utf-8"))
        else:
            live = {k: [x for x in v if tick - SIGNIN_WINDOW_S < x <= tick] for k, v in record.items()}
            live = {k: v for k, v in live.items() if v}
            stamps = live.get(key, [])
            if len(stamps) >= limit:
                raise accounts.AccountsError(accounts.RATE_LIMITED)
            live[key] = stamps + [tick]
            if len(live) > SIGNIN_SOURCES_MAX:
                keep = sorted(live, key=lambda k: live[k][-1], reverse=True)[:SIGNIN_SOURCES_MAX]
                live = {k: live[k] for k in keep}
            path.parent.mkdir(parents=True, exist_ok=True)
            fsutil.atomic_write(path, (json.dumps(live, sort_keys=True) + "\n").encode("utf-8"))
    if corrupt:
        if callable(log):
            log(SIGNIN_RESET_LINE)
        raise accounts.AccountsError(accounts.RATE_LIMITED)
    return None


def clear_signin_lock(store) -> bool:
    """G-0343 point 1: the owner's way to end the short sign in lock before its SIGNIN_LOCK_S seconds are over. It removes the
    lock file under the store lock and nothing else (the rate record stays). True when a lock file was there, False when not."""
    path = store.counter_path("signin-lock")
    with store.locked():
        try:
            path.unlink()
        except FileNotFoundError:
            return False
        except OSError:
            raise accounts.AccountsError(accounts.REFUSED)
    return True


def audit_clear(store, cleared, now) -> bool:
    """G-0345 point 4 (G-0374): one audit line each time the owner command runs: the time (the word `unknown` when the caller gave
    none) and the word `cleared` or `none`. Nothing else, no secret. False when the line could not be written."""
    word = "cleared" if cleared else "none"
    stamp = now if isinstance(now, str) and re.fullmatch(r"[0-9T:Z.+-]{1,40}", now) else "unknown"
    try:
        path = store.counter_path(SIGNIN_CLEAR_AUDIT)
        with store.locked():
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps({"at": stamp, "what": word}, sort_keys=True) + "\n")
    except (OSError, accounts.AccountsError):
        return False
    return True


def main(argv, out=None, now=None) -> int:
    """The owner command that clears the sign in lock, run as `SIGNIN_CLEAR_COMMAND` (the shell line passes `sys.argv[1:]`; this
    module imports no `sys`). It opens the file store under DIR (the folder that holds `accounts/`, `/vol/accounts` on Modal),
    needs no web route and no account. `out` is a file like object, the standard output when left out. Exit 0 after it cleared
    a lock or found none, 2 for a usage fault."""

    def say(text):
        print(text, file=out)

    args = list(argv)
    if len(args) != 3 or args[0] != "clear-lock" or args[1] != "--store" or not args[2]:
        say("usage: " + SIGNIN_CLEAR_COMMAND)
        return 2
    try:
        store = accounts.FileStore.open(args[2])
        cleared = clear_signin_lock(store)
    except (accounts.AccountsError, OSError):
        say("The sign in lock could not be cleared.")
        return 2
    say("The sign in lock was cleared." if cleared else "There was no sign in lock.")
    if not audit_clear(store, cleared, now):
        say("The audit line could not be written.")
    return 0
