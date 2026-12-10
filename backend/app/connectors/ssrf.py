# SPDX-License-Identifier: AGPL-3.0-only
"""Optional SSRF guard for connector hosts and endpoints.

User-controlled connection fields — a SQL/Mongo ``host`` or an S3/Azure
``endpoint_url`` — otherwise let the server open a socket to *anywhere*, including
internal infrastructure and the cloud metadata endpoint (``169.254.169.254``).
When ``CONNECTOR_BLOCK_PRIVATE_HOSTS`` is enabled, every connector validates its
host through :func:`guard_host` / :func:`guard_endpoint` before connecting and
refuses any name that resolves to a loopback, link-local, private, or otherwise
non-global address.

Off by default: the common local-first setup legitimately talks to ``localhost``
or a private-network database, so this is opt-in for shared/untrusted deployments.

When enabled the guard refuses ambiguous values before looking up a host in DNS.
Drivers can interpret an encoded host, seed list or malformed authority
differently and dial an address the guard never checked.

Limitation: the guard resolves DNS once, then the driver resolves again — a
determined DNS-rebinding attacker could still race the two lookups. This is a
baseline control, not a substitute for network egress policy.
"""

from __future__ import annotations

import ipaddress
import re
import socket
from urllib.parse import urlsplit

from app.connectors.base import ConnectorError


def _enabled() -> bool:
    from app.core.config import get_settings

    return get_settings().CONNECTOR_BLOCK_PRIVATE_HOSTS


# RFC 6052 NAT64 well-known prefix: 64:ff9b::a9fe:a9fe reports is_global=True but
# NAT64-translates to 169.254.169.254 in DNS64/NAT64 environments.
_NAT64_PREFIX = ipaddress.ip_network("64:ff9b::/96")

# Characters a driver could interpret as a multi-host seed list, a URI, or
# credentials-in-host (libpq comma lists, ``mongodb://`` URIs, ``user@host``).
_HOST_METACHARS = (",", "/", "@", "?", "#", "%", "\\")
# Match one host and optional port. urlsplit alone accepts suffixes after a
# bracketed IPv6 address that an HTTP client can interpret differently.
_ENDPOINT_HOST_PORT = re.compile(r"(?:\[[0-9a-fA-F:.]+\]|[^:\[\]]+)(?::[0-9]+)?")


def _is_blocked(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> bool:
    """Block non-global, reserved and multicast addresses, including IPv6
    addresses that embed a blocked IPv4 address (NAT64 or IPv4-mapped)."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip in _NAT64_PREFIX:
            return True
        mapped = ip.ipv4_mapped
        if mapped is not None and _is_blocked(mapped):
            return True
    return not ip.is_global or ip.is_reserved or ip.is_multicast


def _resolve(host: str) -> list[ipaddress.IPv4Address | ipaddress.IPv6Address]:
    """Resolve ``host`` to the set of IPs it maps to. An IP literal returns itself.
    A name that cannot be resolved returns ``[]`` (the driver will surface the real
    DNS error; we don't want the guard to mask it as a security block)."""
    stripped = host.strip().strip("[]")  # tolerate bracketed IPv6 literals
    try:
        return [ipaddress.ip_address(stripped)]
    except ValueError:
        pass
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return []
    ips: set[ipaddress.IPv4Address | ipaddress.IPv6Address] = set()
    for info in infos:
        sockaddr = info[4]
        try:
            ips.add(ipaddress.ip_address(sockaddr[0]))
        except ValueError:  # pragma: no cover - getaddrinfo always yields valid IPs
            continue
    return list(ips)


def _is_ambiguous(host: str) -> bool:
    """Whether a driver could read ``host`` as something other than a single
    hostname/IP: a ``scheme://`` URI, multi-host/URI metacharacters, or embedded
    whitespace."""
    return not host.isascii() or any(ch in host for ch in _HOST_METACHARS) or any(ord(ch) <= 32 for ch in host)


def guard_host(host: str | None) -> None:
    """Refuse a host that resolves to an internal address — but only when the
    SSRF guard is enabled. A falsy host (file-based DB, no custom endpoint) is a
    no-op.

    Fails closed on values a driver could dial differently than the guard read
    them, including code points a driver could unescape or treat as delimiters."""
    if not host or not _enabled():
        return
    if _is_ambiguous(host):
        raise ConnectorError(
            f"Connection to {host!r} is blocked: the host contains characters a "
            "driver could interpret as multiple hosts or a URI, so it cannot be "
            "safely validated. Provide a single plain hostname or IP address."
        )
    if blocked := next((ip for ip in _resolve(host) if _is_blocked(ip)), None):
        raise ConnectorError(
            f"Connection to {host!r} is blocked: it resolves to a private/internal "
            f"address ({blocked}). Set CIAREN_CONNECTOR_BLOCK_PRIVATE_HOSTS=false "
            "to allow internal hosts."
        )


def guard_endpoint(url: str | None) -> None:
    """Like :func:`guard_host` but for a full endpoint URL (S3/Azure)."""
    if not url or not _enabled():
        return
    # Plugins can pass a bare host or host:port. Give those values an authority
    # so bracketed IPv6 follows the same validation as in an endpoint URL.
    candidate = url if "://" in url or url.startswith("//") else f"//{url}"
    try:
        if any(ch in candidate for ch in "\t\r\n\\"):
            raise ValueError
        parsed = urlsplit(candidate)
        # Accessing port validates its numeric range. Preserve an explicit zero.
        _ = parsed.port
        userinfo, separator, host_port = parsed.netloc.rpartition("@")
        if (
            "@" in userinfo
            or separator
            and not userinfo
            or not _ENDPOINT_HOST_PORT.fullmatch(host_port)
            or not parsed.hostname
        ):
            raise ValueError
    except ValueError:
        raise ConnectorError("Connection blocked: the endpoint host cannot be safely validated.") from None
    guard_host(parsed.hostname)
