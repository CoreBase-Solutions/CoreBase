"""Canonical webhook endpoint security policy — §18.2 SSRF posture.

ONE primitive owns every decision about where a webhook may point. It is
applied at registration (``WebhookService`` and, through it, the API schema
validator) and re-applied at DELIVERY time by the Integration runtime
dispatcher (``corebase_integration_runtime.endpoint_delivery``), which adds
DNS RESOLUTION on top of this module's decision — registration-time
validation alone cannot stop DNS rebinding, so the delivery path re-runs
the ENTIRE policy (plus resolution) immediately before any network side
effect.

ARCHITECTURE NOTE (INV-11 / §28): this module deliberately performs NO
networking. The boundary checker bans network-adjacent imports (socket,
urllib) from core, and name resolution is networking. Core owns the PARSED/
CANONICAL policy (URL parsing, IP-literal semantics, metadata refusal);
the module-tier runtime owns resolution because the runtime is the tier
where network clients legally live. The delivery gate composes both.

Policy (default ``webhook_allow_private_networks = False`` — fail closed):

- the URL must parse with the REAL pydantic-core URL parser (the same
  RFC 3986 authority the API layer already trusts) — no manual string
  splitting, no ad-hoc regex IP parser, no ``urllib`` in core;
- only ``https://`` is accepted for external endpoints; loopback HTTP is
  admitted ONLY behind the explicit flag (the development carve-out);
- userinfo (embedded credentials) is refused outright — it can never be a
  bypass (``https://user@127.0.0.1/`` never reaches host inspection);
- fragments are refused; invalid ports are refused by the parser;
- hosts are canonicalized (lowercase, trailing dot stripped) BEFORE the
  policy decision;
- CLOUD METADATA destinations are refused UNCONDITIONALLY — the
  ``webhook_allow_private_networks`` flag NEVER re-enables them (canonical
  IP literal and metadata hostnames alike);
- IP literals must be CANONICAL: the parser canonicalizes non-canonical
  IPv4 spellings (``2130706433``/``0177.0.0.1``/``127.1``/``0x7f.0.0.1``
  ALL parse to ``127.0.0.1`` — pydantic-core normalizes them exactly like
  a browser/libc resolver would), which CLOSES the parser differential by
  construction: the policy decides on the same canonical host the network
  stack would connect to. An IPv6 literal keeps its canonical bracketed
  form; any residual non-canonical IP-LIKE spelling (a host that looks
  like hex/octal/decimal IPv4 but does not canonicalize) is refused as
  ambiguous — fail closed;
- forbidden address classes (flag-gated like every private destination):
  unspecified, loopback, link-local (incl. the metadata range), private-use
  (RFC1918, IPv6 ULA), multicast, reserved, and IPv4-mapped/translated
  IPv6 forms that unwrap into any of the above;
- at REGISTRATION, hostnames are validated structurally/textually but NOT
  resolved: an unresolved name can cause no side effect, and admitting it
  is safe ONLY because DELIVERY re-runs this policy WITH resolution before
  every connection (the §6-compliant registration/delivery split).

DNS rebinding / TOCTOU residual (stated honestly by the runtime): the
dispatcher revalidates (parse + policy + resolution) immediately before
delivering, but the HTTP client performs its own DNS resolution afterwards;
a resolver that flips between the revalidation and the client's connect
could still steer the request (a classic rebinding seam). The connection is
NOT pinned to the validated address — doing so reliably from this stack
would require fragile custom networking. With IP literals, non-canonical
spellings, private-resolving names, and metadata all refused, the practical
private-network access paths are closed; the residual seam is documented,
NOT claimed away. Redirects are never followed (explicit in the
dispatcher's client), so a 30x cannot steer a validated request into a
private network either.
"""

from __future__ import annotations

import ipaddress
import re
from functools import lru_cache

from pydantic import AnyHttpUrl, TypeAdapter
from pydantic_core import PydanticCustomError

from .settings import Settings

__all__ = [
    "EndpointSecurityError",
    "forbidden_address",
    "inspect_endpoint",
    "parse_endpoint",
]

#: Maximum endpoint length (mirrors the registry contract).
_MAX_ENDPOINT = 500

#: Cloud metadata destinations — refused in EVERY mode, flag or not.
_METADATA_HOSTS = frozenset({"169.254.169.254", "metadata.google.internal"})
_METADATA_HOST_SUFFIXES = (".metadata.google.internal",)

#: Loopback hosts admissible behind the explicit development flag.
_LOOPBACK_HTTP_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})

#: Hex/octal/decimal IPv4-LIKE spelling detector — used ONLY to refuse
#: residual ambiguous forms the URL parser did not canonicalize (fail
#: closed against resolver differentials). NOT an IP parser: parsing and
#: canonicalization stay with pydantic-core (§4/§5 of the remediation
#: contract).
_IP_LIKE = re.compile(r"^(?:0[xX][0-9a-fA-F]+|\d+)(?:\.(?:0[xX][0-9a-fA-F]+|\d+)){1,3}$")

#: Empty-authority STRUCTURAL guard: 'scheme://' followed immediately by a
#: path or end. This derives NO authority component (no host/port/userinfo
#: parsing — the real parser below owns all of that); it exists solely
#: because pydantic-core silently reinterprets 'https:///path' as host
#: 'path', and the EMPTY authority itself is the defect §4 refuses.
_EMPTY_AUTHORITY = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.\-]*://(?:/|$)")


class EndpointSecurityError(ValueError):
    """A webhook endpoint violates the platform SSRF policy."""


@lru_cache(maxsize=1)
def _url_adapter() -> TypeAdapter[AnyHttpUrl]:
    """The ONE shared real-URL parser (pydantic-core / RFC 3986 authority).

    ``AnyHttpUrl`` restricts schemes to http/https (unsupported schemes
    refuse at the parser) and canonicalizes: hostname lowercased, IPv6
    brackets/zones normalized, non-canonical IPv4 spellings normalized to
    dotted-quad decimal — the SAME address form a connecting stack uses.
    """
    return TypeAdapter(AnyHttpUrl)


def _normalize_hostname(hostname: str) -> str:
    """Canonical host form: lowercase, trailing dot stripped.

    The parser already lowercases and normalizes IPv6 forms; this closes
    the remaining case games (``consumer.example.``) before every decision.
    """
    return hostname.strip().rstrip(".").lower()


def forbidden_address(address: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """True for every address class a webhook must never connect to.

    The ONE canonical address-class predicate (§9): core owns it, the
    runtime delivery gate evaluates RESOLVED addresses through it — one
    policy, applied at every security boundary. Metadata is checked first
    (unconditional); the class checks cover unspecified, loopback,
    link-local, private-use, multicast, and reserved ranges;
    IPv4-mapped/translated IPv6 unwraps to its IPv4 truth before deciding.
    """
    if str(address) == "169.254.169.254":
        return True
    if address.is_unspecified or address.is_loopback or address.is_link_local:
        return True
    if address.is_private or address.is_multicast or address.is_reserved:
        return True
    if isinstance(address, ipaddress.IPv6Address):
        mapped = address.ipv4_mapped
        if mapped is not None:
            return forbidden_address(mapped)
        sixtofour = address.sixtofour
        if sixtofour is not None:
            return forbidden_address(sixtofour)
        teredo = address.teredo
        if teredo is not None:
            server, client = teredo
            return forbidden_address(server) or forbidden_address(client)
    return False


def _parse(url: str, settings: Settings) -> tuple[str, str]:
    """Parse + structural validation. Returns (scheme, canonical host).

    Raises :class:`EndpointSecurityError` on any structural violation —
    non-HTTPS scheme (outside the flag-gated loopback carve-out), userinfo,
    fragments, malformed authority, empty hostname, invalid ports. All flag
    decisions read the PASSED settings (never ambient state — the policy
    must stay deterministic for callers that construct explicit Settings).
    """
    if not url or not url.strip():
        raise EndpointSecurityError("endpoint_url must be a non-empty string")
    if len(url) > _MAX_ENDPOINT:
        raise EndpointSecurityError(f"endpoint_url exceeds {_MAX_ENDPOINT} characters")
    # Empty-authority guard (§4: empty hostname / malformed authority): a
    # real URL parser must decide, but pydantic-core silently reinterprets
    # 'https:///path' as host 'path' — the EMPTY authority itself is the
    # defect and is refused structurally before parsing (the parser still
    # owns all substantive authority parsing below).
    if _EMPTY_AUTHORITY.match(url.strip()):
        raise EndpointSecurityError("endpoint_url must include a hostname")
    # Unconditional metadata substrings (catch obfuscated/case-game forms
    # BEFORE any parsing decision could be tricked).
    lowered = url.lower()
    if any(fragment in lowered for fragment in _METADATA_HOSTS):
        raise EndpointSecurityError("endpoint_url targets a refused network location")
    try:
        parsed: AnyHttpUrl = _url_adapter().validate_python(url)
    except PydanticCustomError as exc:
        raise EndpointSecurityError(f"endpoint_url is not a valid URL: {exc}") from exc
    except ValueError as exc:
        raise EndpointSecurityError(f"endpoint_url is not a valid URL: {exc}") from exc

    scheme = parsed.scheme.lower()
    # pydantic's unicode_host() returns IPv6 WITH brackets ('[::1]') —
    # strip them so ipaddress can parse the literal and the canonical-
    # literal check below compares like for like. (An IPv6 zone suffix,
    # e.g. [fe80::1%25eth0], is refused: it cannot be a webhook host.)
    host_raw = (parsed.unicode_host() or "").strip("[]")
    if "%" in host_raw:
        raise EndpointSecurityError("endpoint_url host must not carry a zone identifier")
    host = _normalize_hostname(host_raw)
    if not host:
        raise EndpointSecurityError("endpoint_url must include a hostname")
    if parsed.username is not None or parsed.password is not None:
        raise EndpointSecurityError("endpoint_url must not embed credentials (userinfo)")
    if parsed.fragment:
        raise EndpointSecurityError("endpoint_url must not carry a fragment")
    port = parsed.port
    if port is not None and not 0 < port <= 65535:
        raise EndpointSecurityError("endpoint_url has an invalid port")

    if scheme == "http":
        # Development carve-out: loopback HTTP only behind the explicit
        # flag (read from the PASSED settings — no ambient state).
        if not (host in _LOOPBACK_HTTP_HOSTS and settings.webhook_allow_private_networks):
            raise EndpointSecurityError("endpoint_url must be an https:// URL")
    elif scheme != "https":
        raise EndpointSecurityError("endpoint_url must be an https:// URL")
    return scheme, host


def _check_host(host: str, *, settings: Settings) -> None:
    """Host semantics: metadata refusal, canonical IP-literal policy,
    private-range refusal (flag-gated), ambiguity refusal.

    DNS RESOLUTION is deliberately NOT here (INV-11: core does no
    networking) — the module-tier delivery gate resolves and re-runs the
    full decision before every connection.
    """
    if host in _METADATA_HOSTS or host.endswith(_METADATA_HOST_SUFFIXES):
        raise EndpointSecurityError("endpoint_url targets a refused network location")
    try:
        addr: ipaddress.IPv4Address | ipaddress.IPv6Address | None = ipaddress.ip_address(host)
    except ValueError:
        addr = None
    if addr is not None:
        # SEMANTIC decision on the parsed address (never the spelling):
        # pydantic-core already canonicalized the host text, and unwrapping
        # (IPv4-mapped/translated IPv6) happens on the ADDRESS, so a mapped
        # loopback is refused for WHAT IT IS (private/loopback), not for a
        # textual aesthetic. No validator-vs-resolver differential remains:
        # the deciding input is the address any connecting stack would use.
        if forbidden_address(addr) and not settings.webhook_allow_private_networks:
            raise EndpointSecurityError("endpoint_url targets a private/loopback network address")
        return
    # Residual ambiguity (§5): an IP-LIKE spelling that the URL parser did
    # NOT canonicalize into an address could still be resolved as one by
    # some resolver stack (parser differential) — refuse, fail closed.
    # These are never legitimate webhook hostnames.
    if _IP_LIKE.match(host):
        raise EndpointSecurityError("endpoint_url host is a non-canonical IP-like literal")
    if host == "localhost" and not settings.webhook_allow_private_networks:
        raise EndpointSecurityError("endpoint_url targets a private/loopback network address")


def parse_endpoint(url: str, *, settings: Settings) -> tuple[str, str]:
    """Parse + validate + canonicalize. Returns (scheme, canonical host).

    The resolution-free seam the runtime delivery gate composes with DNS
    (INV-11: core parses and decides; the runtime resolves). Raises
    :class:`EndpointSecurityError` on violation.
    """
    scheme, host = _parse(url, settings)
    _check_host(host, settings=settings)
    return scheme, host


def inspect_endpoint(url: str, *, settings: Settings) -> str:
    """Registration-time policy: structural + textual host validation
    (NO DNS resolution — see the module docstring for why delivery-time
    resolution makes that safe). Returns the URL; raises
    :class:`EndpointSecurityError` on violation.

    Used by ``WebhookService`` (and, through it, the API schema boundary).
    """
    parse_endpoint(url, settings=settings)
    return url
