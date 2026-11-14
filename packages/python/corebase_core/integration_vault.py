"""Credential vault — §18.2 "credential vaulting", §30 Inventory+Integration v1 row.

Phase 6 introduces the platform's FIRST credential store: webhook signing
secrets. The §30 row names the credential vault as part of Integration
platform v1; the Phase 0 integration contracts (``corebase_integration_
contracts.CredentialRef``) fix the doctrine — plaintext secrets never enter
domain contracts, only vault references.

Storage model (ADR-0003 role discipline, migration 0002 pgcrypto posture):

- one encrypted blob per (tenant, subscription): the pgcrypto functions
  created by migration 0002 are called directly — ``pgp_sym_encrypt`` and
  ``pgp_sym_decrypt`` receive the message, the passphrase, and the cipher
  options (AES-256) as three separate bind parameters; pgcrypto's PGP
  envelope carries integrity protection in its MDC packet (tampering
  fails the decrypt with a controlled :class:`VaultError`);
- the envelope key NEVER lives in the database: it arrives per statement as a
  bind parameter from ``COREBASE_VAULT_KEY`` (Base64, 32 raw bytes when
  decoded) — the database is compromised, the ciphertext is inert; the
  process is compromised, a re-key restores confidentiality forward;
- the runtime role both stores and resolves vault material (§18.2: access
  "via connector runtime with audit" — the Integration v1 delivery runtime
  is the designed consumer). Confidentiality rests on at-rest AES-256 with
  the envelope key held OUTSIDE the database, FORCED RLS (another tenant's
  ciphertext is never visible), and the registry audit trail — not on
  function-level denial (authenticity beyond DB-credential trust stays a
  Phase 4.5 deferred item; it is NOT silently promoted here);
- row-level security is forced with the canonical tenant_isolation predicate;
  the composite (id, tenant_id) UNIQUE mirrors the ADR-0020 family so future
  children can composite-FK to the vault.

The vault stores only opaque bytes — it never interprets credential
semantics. Consumers (e.g. the Integration v1 webhook dispatcher) resolve a
vault reference to plaintext only inside the delivery path, and every
resolution is logged server-side without material.
"""

from __future__ import annotations

import base64
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from .settings import Settings

#: Encrypted-at-rest credential vault table (migration 0010).
VAULT_TABLE = "integration_vault"

#: pgcrypto options: AES-256 (§18.2 "encrypted at rest"). Exactly one
#: option string — quoted once, here. pgcrypto separates options with
#: SEMICOLONS, and its PGP envelope provides INTEGRITY PROTECTION via the
#: built-in MDC (modification detection code) packet — there is no
#: separate pad-hmac option (passing one raises "Illegal argument to
#: function"). The key NEVER lives in the database; it arrives per
#: statement as a bind parameter.
_PGCRYPTO_OPTIONS = "cipher-algo=aes256"


def _key_hex(key: bytes) -> str:
    """The pgcrypto passphrase for the envelope key: its lowercase hex.

    ``pgp_sym_encrypt/decrypt`` take a TEXT passphrase; the validated 32 raw
    bytes (``vault_key_bytes`` enforces canonical-Base64 → 32 bytes) are
    hex-encoded into a deterministic, valid-UTF-8 passphrase that
    round-trips exactly between put_secret and get_secret. Binding it as a
    text parameter avoids the psycopg bytes→bytea inference failure. NOT an
    injection surface: the alphabet is ``[0-9a-f]`` by construction, and
    the hex encoding is injective.
    """
    if not isinstance(key, bytes | bytearray) or len(key) != 32:
        raise VaultKeyError("vault key must be exactly 32 raw bytes")
    return key.hex()


class VaultError(ValueError):
    """A vault operation violates the credential-storage contract."""


class VaultKeyError(VaultError):
    """The configured vault key is missing/malformed (fail closed)."""


def vault_key_bytes(settings: Settings) -> bytes:
    """Decode and validate the configured envelope key (Base64 → 32 bytes).

    Fails closed: a missing, non-canonical, or wrong-length key raises
    :class:`VaultKeyError` — the vault NEVER falls back to a derived or
    empty key.
    """
    raw = settings.vault_key.get_secret_value()
    try:
        key = base64.b64decode(raw, validate=True)
    except Exception as exc:  # binascii.Error subclasses ValueError
        raise VaultKeyError("vault key must be canonical Base64") from exc
    if len(key) != 32:
        raise VaultKeyError("vault key must decode to exactly 32 bytes")
    return key


async def put_secret(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    secret: str,
    key: bytes,
    secret_id: UUID | None = None,
) -> UUID:
    """Encrypt ``secret`` and store it; returns the vault row id (a vault
    reference consumers may hold — never the secret itself)."""
    if not secret:
        raise VaultError("secret must be non-empty")
    key_hex = _key_hex(key)
    secret_id = secret_id or uuid4()
    await session.execute(
        text(
            "INSERT INTO integration_vault (id, tenant_id, secret_encrypted)"
            " VALUES (:id, :tid, pgp_sym_encrypt("
            " :secret, :key, CAST(:options AS text)))"
        ),
        {
            "id": str(secret_id),
            "tid": str(tenant_id),
            "secret": secret,
            "key": key_hex,
            "options": _PGCRYPTO_OPTIONS,
        },
    )
    return secret_id


async def get_secret(
    session: AsyncSession,
    *,
    tenant_id: UUID,
    secret_id: UUID,
    key: bytes,
) -> str:
    """Decrypt one vault row inside the caller's transaction.

    RLS scopes the row to the tenant; the composite (id, tenant_id) key makes
    a cross-tenant reference structurally unsatisfiable even under RLS
    misconfiguration. Raises :class:`VaultError` when the row is absent or
    undecryptable (wrong key, tampered bytes) — never returns material for
    the wrong tenant.
    """
    key_hex = _key_hex(key)
    try:
        row = (
            await session.execute(
                text(
                    "SELECT pgp_sym_decrypt(secret_encrypted, :key,"
                    " CAST(:options AS text)) FROM integration_vault"
                    " WHERE id = :sid AND tenant_id = :tid"
                ),
                {
                    "sid": str(secret_id),
                    "tid": str(tenant_id),
                    "key": key_hex,
                    "options": _PGCRYPTO_OPTIONS,
                },
            )
        ).first()
    except Exception as exc:
        # A wrong key or tampered ciphertext raises INSIDE pgcrypto; surface
        # it as the controlled vault error — never a raw DB exception.
        raise VaultError("credential not readable from vault (wrong key or tampered data)") from exc
    if row is None or row[0] is None:
        raise VaultError("credential not found in vault (wrong key or tampered data)")
    material = row[0]
    if not isinstance(material, str) or not material:
        raise VaultError("vault returned no usable credential material")
    return material


__all__ = [
    "VAULT_TABLE",
    "VaultError",
    "VaultKeyError",
    "get_secret",
    "put_secret",
    "vault_key_bytes",
]
