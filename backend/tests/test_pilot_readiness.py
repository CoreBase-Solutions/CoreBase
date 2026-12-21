"""Pilot readiness tests: X-API-Key auth + scopes, Webhook SSRF/delivery & AZ Unicode PDF."""

from __future__ import annotations

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from corebase.core.bootstrap import provision_tenant
from corebase.core.middleware import login_rate_limiter
from corebase.core.pdf import render_document_pdf
from corebase.core.webhooks import compute_webhook_signature, validate_webhook_target_url
from corebase.core.worker import default_handlers


def _slug(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8]}"


async def _login(client: AsyncClient, email: str, password: str, slug: str) -> dict[str, str]:
    login_rate_limiter.reset()
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": slug},
    )
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": str(res.json()["csrf_token"])}


@pytest.mark.asyncio
async def test_pilot_x_api_key_auth_scopes_revocation_and_rls_isolation(
    db_session: AsyncSession,
    api_client: AsyncClient,
) -> None:
    slug_a = _slug("pilot-a")
    slug_b = _slug("pilot-b")
    await provision_tenant(
        db_session,
        slug=slug_a,
        tenant_name="Pilot Alpha MMC",
        admin_email=f"admin@{slug_a}.test",
        admin_password="StrongPassword123!",
    )
    await provision_tenant(
        db_session,
        slug=slug_b,
        tenant_name="Pilot Beta MMC",
        admin_email=f"admin@{slug_b}.test",
        admin_password="StrongPassword123!",
    )

    hdrs_a = await _login(api_client, f"admin@{slug_a}.test", "StrongPassword123!", slug_a)

    # Create a read-only API key and a read+write API key for Tenant A
    ro_res = await api_client.post(
        "/api/v1/core/api-keys",
        headers=hdrs_a,
        json={"name": "BI Readonly", "scopes": ["read"]},
    )
    assert ro_res.status_code == 201
    ro_key = ro_res.json()["plain_secret"]
    ro_id = ro_res.json()["id"]

    rw_res = await api_client.post(
        "/api/v1/core/api-keys",
        headers=hdrs_a,
        json={"name": "Integration RW", "scopes": ["read", "write"]},
    )
    assert rw_res.status_code == 201
    rw_key = rw_res.json()["plain_secret"]

    # Logout browser session so requests rely purely on stateless X-API-Key header
    await api_client.post("/api/v1/auth/logout", headers=hdrs_a)

    # 1. Read-only key can GET companies (scoped strictly to Tenant A via RLS!)
    co_res = await api_client.get("/api/v1/companies", headers={"X-API-Key": ro_key})
    assert co_res.status_code == 200, co_res.text
    assert co_res.json()["total"] == 1
    assert co_res.json()["items"][0]["name"] == "Pilot Alpha MMC"

    # 2. Read-only key is blocked (403) on mutating POST
    blocked_post = await api_client.post(
        "/api/v1/parties",
        headers={"X-API-Key": ro_key},
        json={"name": "Should Fail", "is_customer": True},
    )
    assert blocked_post.status_code == 403

    # 3. Read+write key succeeds on POST without CSRF cookie
    ok_post = await api_client.post(
        "/api/v1/parties",
        headers={"X-API-Key": rw_key},
        json={"name": "API Created Client", "is_customer": True},
    )
    assert ok_post.status_code == 201, ok_post.text

    # 4. Revoke read-only key via RW key -> subsequent request fails with 401
    rev = await api_client.delete(f"/api/v1/core/api-keys/{ro_id}", headers={"X-API-Key": rw_key})
    assert rev.status_code == 204
    after_rev = await api_client.get("/api/v1/companies", headers={"X-API-Key": ro_key})
    assert after_rev.status_code == 401


def test_pilot_webhook_ssrf_guard_signature_and_az_unicode_pdf() -> None:
    # 1. Webhook handler registered in default outbox handlers
    handlers = default_handlers()
    assert "webhook.deliver" in handlers
    assert "email.send" in handlers

    # 2. SSRF guard blocks loopback, private RFC1918 & cloud metadata IPs
    for bad_url in (
        "http://127.0.0.1:8000/hook",
        "http://localhost/hook",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.5/internal",
        "http://192.168.1.10/admin",
        "ftp://example.com/hook",
    ):
        with pytest.raises(ValueError):
            validate_webhook_target_url(bad_url)

    assert (
        validate_webhook_target_url("https://hooks.example.com/cb")
        == "https://hooks.example.com/cb"
    )
    assert len(compute_webhook_signature("whsec_test", '{"ok":true}')) == 64

    # 3. Upgraded AZ PDF encodes native Ç/Ö/Ü/Ğ/İ/dotless-i/Ş glyphs and Page 1 / 1 footer
    pdf = render_document_pdf(
        title="Üzləşmə Aktı — Bakı Şəhəri",  # noqa: RUF001
        subtitle="Şirkət: Bağça & Oğuz MMC (Ödəniş ₼1,500)",
        meta_pairs=[("Ünvan", "Nizami küçəsi, Bakı"), ("Qeyd", "İllik hesabat")],  # noqa: RUF001
        columns=[("Təsvir", 250), ("Məbləğ", 100)],
        rows=[["Çatdırılma xidməti", "1500.00 AZN"]],  # noqa: RUF001
        totals=[("Cəmi", "1500.00 AZN")],
    )
    assert pdf.startswith(b"%PDF-1.4")
    assert b"/Differences [129 /Gbreve /gbreve /Idotaccent /dotlessi /Scedilla /scedilla]" in pdf
    assert b"Page 1 / 1" in pdf
