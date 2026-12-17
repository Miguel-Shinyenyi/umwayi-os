"""Muse try 8, part 2: sign in with Google and sign up. Fakes only, stdlib only."""
import ast
import base64
import hashlib
import json
import random
import tempfile
import threading
import unittest
from pathlib import Path

from umwayi import accountauth, accounts

NOW = 1796000000
STORE_NOW = "2026-12-17"
CLIENT_ID = "test-client-1"
SESSION_KEY = "test-only-fake-session-key-do-not-use"
ADMIN_EMAILS = ["owner@example.test"]
KID = "test-kid-1"
ISS = "https://accounts.google.com"
_DIGEST_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def unb64url(text: str) -> bytes:
    return base64.b64decode(text + "=" * (-len(text) % 4), altchars=b"-_", validate=True)


def is_probable_prime(num, rng, rounds=12):
    if num < 2:
        return False
    for small in (2, 3, 5, 7, 11, 13, 17, 19, 23, 29, 31, 37):
        if num % small == 0:
            return num == small
    half = num - 1
    power = 0
    while half % 2 == 0:
        half //= 2
        power += 1
    for _ in range(rounds):
        base = rng.randrange(2, num - 1)
        found = pow(base, half, num)
        if found in (1, num - 1):
            continue
        for _ in range(power - 1):
            found = (found * found) % num
            if found == num - 1:
                break
        else:
            return False
    return True


def gen_prime(bits, rng):
    while True:
        cand = rng.getrandbits(bits) | (1 << (bits - 1)) | 1
        if is_probable_prime(cand, rng):
            return cand


def egcd(aa, bb):
    if bb == 0:
        return (aa, 1, 0)
    gg, xx, yy = egcd(bb, aa % bb)
    return (gg, yy, xx - (aa // bb) * yy)


_TEST_KEY = None


def test_key():
    """One small RSA key pair, built with the standard library only."""
    global _TEST_KEY
    if _TEST_KEY is not None:
        return _TEST_KEY
    rng = random.Random(8179)
    exp = 65537
    while True:
        prime_p = gen_prime(256, rng)
        prime_q = gen_prime(256, rng)
        if prime_p == prime_q:
            continue
        mod = prime_p * prime_q
        phi = (prime_p - 1) * (prime_q - 1)
        gcd, inv, _ = egcd(exp, phi)
        if gcd != 1:
            continue
        _TEST_KEY = {"n": mod, "e": exp, "d": inv % phi}
        return _TEST_KEY


def test_sign(mod, priv, message):
    tail = _DIGEST_PREFIX + hashlib.sha256(message).digest()
    size = (mod.bit_length() + 7) // 8
    pad_len = size - len(tail) - 3
    block = b"\x00\x01" + b"\xff" * pad_len + b"\x00" + tail
    return pow(int.from_bytes(block, "big"), priv, mod).to_bytes(size, "big")


def make_token(header, payload, key=None):
    head = b64url(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    body = b64url(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = (head + "." + body).encode("ascii")
    if key is None:
        sig = b""
    else:
        sig = test_sign(key["n"], key["d"], signing_input)
    return head + "." + body + "." + b64url(sig)


def good_header(**over):
    header = {"alg": "RS256", "kid": KID, "typ": "JWT"}
    header.update(over)
    return header


def good_payload(**over):
    payload = {
        "iss": ISS,
        "aud": CLIENT_ID,
        "exp": NOW + 3600,
        "iat": NOW,
        "email": "New@example.test",
        "email_verified": True,
        "sub": "google-sub-1",
        "name": "New User",
    }
    payload.update(over)
    return payload


def root_of(testcase):
    tmp = tempfile.TemporaryDirectory(prefix="umwayi-auth-")
    testcase.addCleanup(tmp.cleanup)
    return Path(tmp.name)


class Base(unittest.TestCase):
    def keys(self):
        key = test_key()
        return {KID: {"n": key["n"], "e": key["e"]}}

    def refused(self, func, *args, **kwargs):
        with self.assertRaises(accountauth.AuthRefused) as caught:
            func(*args, **kwargs)
        self.assertEqual(str(caught.exception), accountauth.AUTH_REFUSED)
        self.assertEqual(str(caught.exception), "The sign in could not be verified.")


class RsaTests(Base):
    def test_a_signature_from_the_test_key_verifies(self):
        key = test_key()
        message = b"test-kid-1.payload-part"
        sig = test_sign(key["n"], key["d"], message)
        self.assertTrue(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, sig))

    def test_a_tampered_message_or_signature_fails(self):
        key = test_key()
        message = b"test-kid-1.payload-part"
        sig = test_sign(key["n"], key["d"], message)
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], b"other", sig))
        bad = bytearray(sig)
        bad[-1] ^= 1
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, bytes(bad)))

    def test_bad_shapes_fail(self):
        key = test_key()
        message = b"m"
        sig = test_sign(key["n"], key["d"], message)
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, sig[:-1]))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, sig + b"x"))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, b"\x00" * len(sig)))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(0, key["e"], message, sig))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], 1, message, sig))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify("n", key["e"], message, sig))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], "m", sig))
        self.assertFalse(accountauth.rsa_pkcs1_sha256_verify(key["n"], key["e"], message, "s"))


class VerifyTests(Base):
    def test_a_token_signed_by_the_test_key_verifies(self):
        token = make_token(good_header(), good_payload(), test_key())
        identity = accountauth.verify_id_token(token, self.keys(), CLIENT_ID, NOW)
        self.assertEqual(
            identity, {"email": "new@example.test", "name": "New User", "sub": "google-sub-1"}
        )

    def test_the_bare_host_issuer_verifies_too(self):
        token = make_token(good_header(), good_payload(iss="accounts.google.com"), test_key())
        identity = accountauth.verify_id_token(token, self.keys(), CLIENT_ID, NOW)
        self.assertEqual(identity["email"], "new@example.test")

    def test_a_bad_signature_is_refused(self):
        key = test_key()
        token = make_token(good_header(), good_payload(), key)
        head, body, sig = token.split(".")
        raw = bytearray(unb64url(sig))
        raw[0] ^= 1
        tampered = head + "." + body + "." + b64url(bytes(raw))
        self.refused(accountauth.verify_id_token, tampered, self.keys(), CLIENT_ID, NOW)
        other_key = {"n": key["n"], "e": key["e"], "d": key["d"]}
        other = make_token(good_header(), good_payload(email="x@example.test"), other_key)
        ohead, obody, _ = other.split(".")
        mixed = ohead + "." + obody + "." + sig
        self.refused(accountauth.verify_id_token, mixed, self.keys(), CLIENT_ID, NOW)

    def test_a_wrong_audience_is_refused(self):
        token = make_token(good_header(), good_payload(aud="other-client"), test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        token = make_token(good_header(), good_payload(), test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), "other-client", NOW)

    def test_a_wrong_issuer_is_refused(self):
        for bad in ("https://evil.test", "http://accounts.google.com", "", None, 7):
            with self.subTest(bad=repr(bad)[:30]):
                token = make_token(good_header(), good_payload(iss=bad), test_key())
                self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_an_expired_token_is_refused(self):
        for exp in (NOW, NOW - 1, NOW - 3600):
            with self.subTest(exp=exp):
                token = make_token(good_header(), good_payload(exp=exp), test_key())
                self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_an_unverified_email_is_refused(self):
        for bad in (False, None, 0, "true", 1):
            with self.subTest(bad=repr(bad)[:20]):
                payload = good_payload()
                payload["email_verified"] = bad
                token = make_token(good_header(), payload, test_key())
                self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_alg_none_and_alg_hs256_are_refused(self):
        payload = good_payload()
        for alg in ("none", "None", "HS256", "RS384", "", None):
            with self.subTest(alg=repr(alg)[:20]):
                header = good_header()
                header["alg"] = alg
                token = make_token(header, payload, None)
                self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        header = good_header()
        del header["alg"]
        token = make_token(header, payload, test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_a_kid_not_in_keys_is_refused(self):
        token = make_token(good_header(kid="unknown-kid"), good_payload(), test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        header = good_header()
        del header["kid"]
        token = make_token(header, good_payload(), test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        token = make_token(good_header(), good_payload(), test_key())
        self.refused(accountauth.verify_id_token, token, {}, CLIENT_ID, NOW)
        self.refused(accountauth.verify_id_token, token, {KID: {"n": 1}}, CLIENT_ID, NOW)

    def test_an_iat_too_far_in_the_future_is_refused(self):
        token = make_token(good_header(), good_payload(iat=NOW + 61), test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        token = make_token(good_header(), good_payload(iat=NOW + 60), test_key())
        identity = accountauth.verify_id_token(token, self.keys(), CLIENT_ID, NOW)
        self.assertEqual(identity["sub"], "google-sub-1")
        payload = good_payload()
        del payload["iat"]
        token = make_token(good_header(), payload, test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_malformed_tokens_are_refused(self):
        token = make_token(good_header(), good_payload(), test_key())
        bads = [
            "",
            "only-one-part",
            "two.parts",
            "four.parts.are.here",
            token + ".extra",
            "***.***.***",
            token.split(".")[0] + ".%%%." + token.split(".")[2],
            b64url(b"not json") + "." + token.split(".")[1] + "." + token.split(".")[2],
            token.split(".")[0] + "." + b64url(b"[1,2]") + "." + token.split(".")[2],
            b64url(b"\"str\"") + "." + token.split(".")[1] + "." + token.split(".")[2],
        ]
        for bad in bads:
            with self.subTest(bad=bad[:30]):
                self.refused(accountauth.verify_id_token, bad, self.keys(), CLIENT_ID, NOW)
        for bad in (None, 7, b"bytes", ["list"]):
            with self.subTest(bad=repr(bad)[:20]):
                self.refused(accountauth.verify_id_token, bad, self.keys(), CLIENT_ID, NOW)
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, "now")
        self.refused(accountauth.verify_id_token, token, self.keys(), "", NOW)
        self.refused(accountauth.verify_id_token, token, "keys", CLIENT_ID, NOW)

    def test_a_missing_email_or_sub_is_refused(self):
        for field in ("email", "sub"):
            with self.subTest(field=field):
                payload = good_payload()
                del payload[field]
                token = make_token(good_header(), payload, test_key())
                self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)
        payload = good_payload(email="not-an-email")
        token = make_token(good_header(), payload, test_key())
        self.refused(accountauth.verify_id_token, token, self.keys(), CLIENT_ID, NOW)

    def test_a_blank_name_falls_back_to_the_local_part(self):
        for name in ("", "   ", None):
            with self.subTest(name=repr(name)[:20]):
                payload = good_payload(name=name)
                token = make_token(good_header(), payload, test_key())
                identity = accountauth.verify_id_token(token, self.keys(), CLIENT_ID, NOW)
                self.assertEqual(identity["name"], "new")

    def test_an_injected_check_replaces_the_pure_one(self):
        token = make_token(good_header(), good_payload(), test_key())
        seen = {}

        def fake_check(key, signing_input, signature):
            seen["key"] = key
            seen["input"] = signing_input
            seen["sig"] = signature
            return True

        keys = self.keys()
        identity = accountauth.verify_id_token(token, keys, CLIENT_ID, NOW, fake_check)
        self.assertEqual(identity["email"], "new@example.test")
        self.assertEqual(seen["key"], keys[KID])
        self.assertEqual(seen["input"], (token.split(".")[0] + "." + token.split(".")[1]).encode("ascii"))
        self.assertEqual(seen["sig"], unb64url(token.split(".")[2]))
        self.refused(accountauth.verify_id_token, token, keys, CLIENT_ID, NOW, lambda *a: False)

        def boom(*args):
            raise RuntimeError("host blew up")

        self.refused(accountauth.verify_id_token, token, keys, CLIENT_ID, NOW, boom)

    def test_tuple_keys_work_too(self):
        key = test_key()
        keys = {KID: (key["n"], key["e"])}
        token = make_token(good_header(), good_payload(), key)
        identity = accountauth.verify_id_token(token, keys, CLIENT_ID, NOW)
        self.assertEqual(identity["sub"], "google-sub-1")


class SessionTests(Base):
    def test_a_session_round_trip_returns_the_user_id(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, STORE_NOW)
        token = accountauth.make_session(user["id"], SESSION_KEY, NOW)
        self.assertEqual(accountauth.read_session(token, SESSION_KEY, NOW), user["id"])
        self.assertEqual(accountauth.read_session(token, SESSION_KEY.encode("utf-8"), NOW), user["id"])
        self.assertTrue(token.startswith("v1."))
        short = accountauth.make_session(user["id"], SESSION_KEY, NOW, ttl_s=10)
        self.assertEqual(accountauth.read_session(short, SESSION_KEY, NOW + 9), user["id"])

    def test_tamper_is_refused(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, STORE_NOW)
        token = accountauth.make_session(user["id"], SESSION_KEY, NOW)
        ver, body, mac = token.split(".")
        raw = bytearray(unb64url(body))
        raw[10] ^= 1
        self.refused(accountauth.read_session, ver + "." + b64url(bytes(raw)) + "." + mac,
                     SESSION_KEY, NOW)
        raw = bytearray(unb64url(mac))
        raw[0] ^= 1
        self.refused(accountauth.read_session, ver + "." + body + "." + b64url(bytes(raw)),
                     SESSION_KEY, NOW)
        other = accountauth.make_session(user["id"], SESSION_KEY, NOW + 5)
        mixed = ver + "." + other.split(".")[1] + "." + mac
        self.refused(accountauth.read_session, mixed, SESSION_KEY, NOW)

    def test_expiry_and_a_wrong_key_are_refused(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, STORE_NOW)
        token = accountauth.make_session(user["id"], SESSION_KEY, NOW, ttl_s=10)
        self.refused(accountauth.read_session, token, SESSION_KEY, NOW + 10)
        self.refused(accountauth.read_session, token, SESSION_KEY, NOW + 11)
        self.refused(accountauth.read_session, token, "another-fake-session-key", NOW)

    def test_malformed_sessions_are_refused(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accounts.create_user(store, "a@example.test", "User A", ADMIN_EMAILS, STORE_NOW)
        token = accountauth.make_session(user["id"], SESSION_KEY, NOW)
        for bad in ("", "v1.only", "v2." + ".".join(token.split(".")[1:]),
                    "v1.***." + token.split(".")[2], "v1." + token.split(".")[1] + ".***",
                    None, 7):
            with self.subTest(bad=repr(bad)[:30]):
                self.refused(accountauth.read_session, bad, SESSION_KEY, NOW)
        self.refused(accountauth.read_session, token, "", NOW)
        self.refused(accountauth.read_session, token, None, NOW)
        self.refused(accountauth.read_session, token, SESSION_KEY, "now")

    def test_bad_make_inputs_are_refused(self):
        for bad in ("..", "owner@example.test", "", None, 7, "ABCDEF0123456789"):
            with self.subTest(bad=repr(bad)[:30]):
                self.refused(accountauth.make_session, bad, SESSION_KEY, NOW)
        uid = "0" * 16
        self.refused(accountauth.make_session, uid, "", NOW)
        self.refused(accountauth.make_session, uid, None, NOW)
        self.refused(accountauth.make_session, uid, SESSION_KEY, "now")
        self.refused(accountauth.make_session, uid, SESSION_KEY, NOW, ttl_s=0)
        self.refused(accountauth.make_session, uid, SESSION_KEY, NOW, ttl_s=-5)


class SignInTests(Base):
    def identity(self, email="New@example.test", name="New User", sub="google-sub-1"):
        return {"email": email, "name": name, "sub": sub}

    def test_sign_up_creates_the_user_once(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        first = accountauth.sign_in(store, ADMIN_EMAILS, self.identity(), STORE_NOW)
        self.assertEqual(first["email"], "new@example.test")
        self.assertEqual(first["role"], "user")
        second = accountauth.sign_in(store, ADMIN_EMAILS, self.identity(), STORE_NOW)
        self.assertEqual(second["id"], first["id"])
        self.assertEqual(len(store.list()), 1)

    def test_sign_in_from_a_verified_token(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        token = make_token(good_header(), good_payload(), test_key())
        identity = accountauth.verify_id_token(token, self.keys(), CLIENT_ID, NOW)
        user = accountauth.sign_in(store, ADMIN_EMAILS, identity, STORE_NOW)
        self.assertEqual(user["email"], "new@example.test")
        again = accountauth.sign_in(store, ADMIN_EMAILS, identity, STORE_NOW)
        self.assertEqual(again["id"], user["id"])

    def test_admin_only_for_the_listed_email(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        owner = accountauth.sign_in(store, ADMIN_EMAILS, self.identity("Owner@example.test", "Owner", "s-1"),
                                    STORE_NOW)
        other = accountauth.sign_in(store, ADMIN_EMAILS, self.identity("a@example.test", "A", "s-2"),
                                    STORE_NOW)
        self.assertEqual(owner["role"], "admin")
        self.assertEqual(other["role"], "user")
        owner2 = accountauth.sign_in(store, [], self.identity("Owner@example.test", "Owner", "s-1"),
                                     STORE_NOW)
        self.assertEqual((owner2["id"], owner2["role"]), (owner["id"], "admin"))

    def test_two_threads_signing_in_the_same_new_email_create_one_user(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        ids = []
        errors = []

        def sign(num):
            try:
                user = accountauth.sign_in(
                    store, ADMIN_EMAILS,
                    self.identity("new@example.test", f"New {num}", f"sub-{num}"), STORE_NOW)
                ids.append(user["id"])
            except Exception as exc:  # noqa: BLE001 - surfaced below, never hidden
                errors.append(exc)

        threads = [threading.Thread(target=sign, args=(num,)) for num in range(2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=60)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, [])
        self.assertEqual(len(ids), 2)
        self.assertEqual(ids[0], ids[1])
        self.assertEqual(len(store.list()), 1)

    def test_a_bad_identity_is_refused(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        for bad in (None, {}, {"email": "a@example.test"}, {"email": "", "name": "N", "sub": "s"},
                    {"email": "a@example.test", "name": "", "sub": "s"},
                    {"email": "a@example.test", "name": "N", "sub": ""},
                    {"email": None, "name": "N", "sub": "s"}, "identity"):
            with self.subTest(bad=repr(bad)[:30]):
                self.refused(accountauth.sign_in, store, ADMIN_EMAILS, bad, STORE_NOW)
        self.assertEqual(store.list(), [])

    def test_a_corrupt_store_fails_closed(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        user = accountauth.sign_in(store, ADMIN_EMAILS, self.identity(), STORE_NOW)
        path = root / "accounts" / user["id"] / "user.json"
        path.write_text("{ not json", encoding="utf-8")
        self.refused(accountauth.sign_in, store, ADMIN_EMAILS, self.identity(), STORE_NOW)

    def test_never_an_email_in_a_path(self):
        root = root_of(self)
        store = accounts.FileStore.open(root)
        accountauth.sign_in(store, ADMIN_EMAILS, self.identity(), STORE_NOW)
        accountauth.sign_in(store, ADMIN_EMAILS, self.identity("a@example.test", "A", "s-2"), STORE_NOW)
        for path in sorted(root.rglob("*")):
            for part in path.relative_to(root).parts:
                self.assertNotIn("@", part, part)
                self.assertNotIn("example", part, part)


class GuardTests(Base):
    SHAPES = (
        ".apps.googleusercontent.com",
        "GOCSPX-",
        "-----BEGIN PRIVATE KEY-----",
        "-----BEGIN RSA PRIVATE KEY-----",
        "-----BEGIN EC PRIVATE KEY-----",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
        "-----BEGIN PUBLIC KEY-----",
    )

    def test_no_secret_shaped_string_lives_under_umwayi(self):
        package = Path(accountauth.__file__).resolve().parent
        hits = []
        for path in sorted(package.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            try:
                text = path.read_bytes().decode("utf-8")
            except (ValueError, OSError):
                continue
            for shape in self.SHAPES:
                if shape in text:
                    hits.append(f"{path.name}: {shape}")
        self.assertEqual(hits, [])

    def test_the_auth_module_holds_no_begin_block_at_all(self):
        text = Path(accountauth.__file__).read_text(encoding="utf-8")
        for shape in self.SHAPES + ("-----BEGIN",):
            self.assertNotIn(shape, text, shape)


class BoundaryTests(Base):
    def test_the_module_imports_no_network_no_clock_no_subprocess(self):
        tree = ast.parse(Path(accountauth.__file__).read_text(encoding="utf-8"))
        roots = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                roots.update(part.name.split(".")[0] for part in node.names)
            elif isinstance(node, ast.ImportFrom):
                roots.add((node.module or "").split(".")[0])
        self.assertEqual(roots, {"__future__", "base64", "binascii", "hashlib", "hmac",
                                 "json", "math", "re", "sys", "umwayi"})  # sys: the fixed reset line goes to stderr (G-0307 point 5)
        text = Path(accountauth.__file__).read_text(encoding="utf-8")
        for word in ("socket", "urllib", "requests", "subprocess", "datetime",
                     "import time", "from time"):
            self.assertNotIn(word, text, word)


if __name__ == "__main__":
    unittest.main()
