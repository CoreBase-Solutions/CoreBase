"""Endpoint security policy — the SSRF permanent regression matrix.

Unit-level and deterministic (NO network): every hostile URL form from the
independent QA reproduction (QA-F-MED-1) must be REFUSED at registration,
flag semantics must be preserved (loopback HTTP behind the explicit flag;
metadata refused in EVERY mode). DNS delivery-time semantics are proven in
the runtime package (``corebase_integration_runtime`` — the gate that owns
resolution, INV-11) and in the pg harness integration suite; this module's
registration decision is resolution-free BY DESIGN (the §6 split).
"""

from __future__ import annotations

import ipaddress

import pytest

from corebase_core.endpoint_security import EndpointSecurityError, inspect_endpoint
from corebase_core.settings import Settings

DEFAULT_SETTINGS = Settings(
    database_url="postgresql://u:p@h/db",
    database_migrator_url="postgresql://u:p@h/db",
    env="test",
)


def _flagged() -> Settings:
    return DEFAULT_SETTINGS.model_copy(update={"webhook_allow_private_networks": True})


#: (url, expected refusal substring) — registration-time refusals.
HOSTILE_REGISTRATION = [
    ("https://127.0.0.1/h", "private/loopback"),
    ("https://127.0.0.1:443/h", "private/loopback"),
    ("https://[::1]/h", "private/loopback"),
    ("https://10.1.2.3/h", "private/loopback"),
    ("https://172.16.0.9/h", "private/loopback"),
    ("https://172.31.255.255/h", "private/loopback"),
    ("https://192.168.1.1/h", "private/loopback"),
    ("https://0.0.0.0/h", "private/loopback"),
    ("https://169.254.169.254/latest/meta-data/", "refused network location"),
    ("https://169.254.169.254:443/", "refused network location"),
    ("https://metadata.google.internal/h", "refused network location"),
    ("https://x.metadata.google.internal/h", "refused network location"),
    ("https://[fd00::1]/h", "private/loopback"),
    ("https://[fc00::1]/h", "private/loopback"),
    ("https://[fe80::1]/h", "private/loopback"),
    ("https://[::ffff:127.0.0.1]/h", "private/loopback"),
    ("https://[::ffff:10.0.0.1]/h", "private/loopback"),
    # the mapped form CONTAINS the metadata literal text: refused via the
    # unconditional metadata path (message below) — refused either way.
    ("https://[::ffff:169.254.169.254]/h", "refused network location"),
    ("https://user@127.0.0.1/h", "credentials"),
    ("https://user:pass@10.0.0.1/h", "credentials"),
    ("https://2130706433/h", "private/loopback"),
    ("https://0177.0.0.1/h", "private/loopback"),
    ("https://127.1/h", "private/loopback"),
    ("https://0x7f.0.0.1/h", "private/loopback"),
    ("https://LOCALHOST/h", "private/loopback"),
    ("https://LOCALHOST./h", "private/loopback"),
    ("http://consumer.example/h", "https://"),
    ("ftp://consumer.example/h", "https://"),
    ("https://host/#frag", "fragment"),
    ("https://[::1]:99999/h", "URL"),
    ("", "non-empty"),
]


@pytest.mark.parametrize(("url", "fragment"), HOSTILE_REGISTRATION)
def test_hostile_forms_refused_at_registration(url: str, fragment: str) -> None:
    with pytest.raises(EndpointSecurityError, match=fragment):
        inspect_endpoint(url, settings=DEFAULT_SETTINGS)


def test_metadata_host_refused_even_behind_flag() -> None:
    """The private-network flag NEVER re-enables metadata (unconditional)."""
    with pytest.raises(EndpointSecurityError, match="refused network location"):
        inspect_endpoint("https://metadata.google.internal/h", settings=_flagged())
    with pytest.raises(EndpointSecurityError, match="refused network location"):
        inspect_endpoint("https://169.254.169.254/h", settings=_flagged())


def test_trailing_dot_and_case_canonicalized_before_decision() -> None:
    """consumer.example. with uppercase letters is a NORMAL external host —
    canonicalization must not corrupt it (the hostile case games are the
    loopback/private literals, which stay refused)."""
    url = inspect_endpoint("https://Consumer.Example./hook", settings=DEFAULT_SETTINGS)
    assert url == "https://Consumer.Example./hook"


def test_empty_hostname_refused() -> None:
    # An EMPTY AUTHORITY ('https:///path') must never be re-interpreted by
    # any downstream consumer as the first path segment: refuse it, and
    # refuse relative/other non-URL garbage with it.
    with pytest.raises(EndpointSecurityError):
        inspect_endpoint("https:///path", settings=DEFAULT_SETTINGS)
    with pytest.raises(EndpointSecurityError):
        inspect_endpoint("not a url at all", settings=DEFAULT_SETTINGS)
    with pytest.raises(EndpointSecurityError):
        inspect_endpoint("https://host:99999/h", settings=DEFAULT_SETTINGS)


# ---------------------------------------------------------------------------
# Flag semantics: loopback HTTP / loopback HTTPS behind the explicit flag
# ---------------------------------------------------------------------------
def test_loopback_http_admitted_only_behind_flag() -> None:
    for url in ("http://127.0.0.1:9100/sink", "http://[::1]:9100/sink", "http://localhost:9100/s"):
        with pytest.raises(EndpointSecurityError):
            inspect_endpoint(url, settings=DEFAULT_SETTINGS)
        assert inspect_endpoint(url, settings=_flagged()) == url


def test_loopback_https_admitted_only_behind_flag() -> None:
    with pytest.raises(EndpointSecurityError):
        inspect_endpoint("https://127.0.0.1/h", settings=DEFAULT_SETTINGS)
    assert inspect_endpoint("https://127.0.0.1/h", settings=_flagged()) == "https://127.0.0.1/h"


# ---------------------------------------------------------------------------
# Address-class authority: the stdlib parser decides forbidden-ness
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "0.0.0.0",
        "10.0.0.1",
        "172.16.0.1",
        "172.31.255.255",
        "192.168.0.1",
        "169.254.169.254",
        "::1",
        "fc00::1",
        "fd00::1",
        "fe80::1",
        "::ffff:127.0.0.1",
        "::ffff:10.0.0.1",
        "::ffff:169.254.169.254",
    ],
)
def test_forbidden_address_classes(address: str) -> None:
    from corebase_core.endpoint_security import forbidden_address

    assert forbidden_address(ipaddress.ip_address(address)), address


@pytest.mark.parametrize(
    "address", ["93.184.216.34", "8.8.8.8", "2606:2800:220:1:248:1893:25c8:1946"]
)
def test_public_addresses_allowed(address: str) -> None:
    from corebase_core.endpoint_security import forbidden_address

    assert not forbidden_address(ipaddress.ip_address(address)), address


@pytest.mark.parametrize("host", ["2130706433", "0177.0.0.1", "127.1", "0x7f.0.0.1"])
def test_non_canonical_ip_like_hosts_canonicalize_to_forbidden_or_refused(host: str) -> None:
    """The parser closes the differential BY CANONICALIZATION: every
    browser/libc IPv4 spelling parses (pydantic-core normalizes it exactly
    like a connecting stack would) and the canonical form — 127.0.0.1 for
    all four — is then REFUSED by the address-class policy. No spelling
    can smuggle a private destination past a textual validator."""
    import ipaddress as _ip

    from pydantic import AnyHttpUrl, TypeAdapter

    parsed = TypeAdapter(AnyHttpUrl).validate_python(f"https://{host}/h")
    assert parsed.unicode_host() == "127.0.0.1", host
    assert str(_ip.ip_address("127.0.0.1")) == "127.0.0.1"
    with pytest.raises(EndpointSecurityError, match="private/loopback"):
        inspect_endpoint(f"https://{host}/h", settings=DEFAULT_SETTINGS)


@pytest.mark.parametrize(
    "host",
    [
        "1.2.3.4",
        "2130706433",
        "0177.0.0.1",
        "127.1",
        "0x7f.0.0.1",
        "10.0.0.1",
        "0x0a.0.0.1",
    ],
)
def test_parser_canonicalization_is_total_for_ip_like_spellings(host: str) -> None:
    """Every IP-like spelling canonicalizes to a dotted-quad address — the
    policy decides on the SAME form the network stack connects to (no
    validator-vs-resolver differential survives parsing)."""
    from pydantic import AnyHttpUrl, TypeAdapter

    parsed = TypeAdapter(AnyHttpUrl).validate_python(f"https://{host}/h")
    import ipaddress as _ip

    _ip.ip_address(parsed.unicode_host() or "")  # must parse as an address
