"""Identity primitives — Argon2id, session tokens (§12, §13)."""

from datetime import timedelta

from corebase_core.identity import (
    hash_password,
    new_session_token,
    session_expiry,
    verify_password,
)


class TestPasswords:
    def test_hash_is_argon2id_and_never_plaintext(self):
        hashed = hash_password("correct-horse-battery-staple")
        assert hashed.startswith("$argon2id$")
        assert "correct-horse" not in hashed

    def test_verify_roundtrip(self):
        hashed = hash_password("s3cret-pass")
        assert verify_password(hashed, "s3cret-pass") is True

    def test_wrong_password_fails(self):
        hashed = hash_password("s3cret-pass")
        assert verify_password(hashed, "wrong-pass") is False

    def test_garbage_hash_fails_safely(self):
        assert verify_password("not-a-hash", "whatever") is False

    def test_salts_are_unique(self):
        assert hash_password("same") != hash_password("same")


class TestSessionTokens:
    def test_token_hash_is_sha256_of_raw(self):
        import hashlib

        raw, token_hash = new_session_token()
        assert token_hash == hashlib.sha256(raw.encode()).hexdigest()

    def test_tokens_are_unique_and_long(self):
        raw_a, hash_a = new_session_token()
        raw_b, hash_b = new_session_token()
        assert raw_a != raw_b
        assert hash_a != hash_b
        assert len(raw_a) >= 32  # 256-bit entropy, urlsafe

    def test_session_expiry_uses_lifetime(self):
        expiry = session_expiry(60)
        now = session_expiry(0)
        delta = expiry - now
        assert timedelta(minutes=59) < delta <= timedelta(minutes=61)
