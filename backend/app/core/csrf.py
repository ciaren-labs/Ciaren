# SPDX-License-Identifier: AGPL-3.0-only
"""Host and origin checks for the API when no API token is configured.

Validate Host even for reads and requests without Origin. Under DNS rebinding
the browser may reach a loopback socket while still using a foreign hostname.
For writes, also validate any browser Origin because a page can send cross-site
requests directly to an allowed Host. Separate allowlists preserve the Vite dev
proxy, which rewrites Host but forwards the browser's Origin.
"""

from __future__ import annotations

import re
from ipaddress import IPv6Address
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

from app.core.config import get_settings

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: Hostnames the backend expects to serve the UI from in the local-first setup.
_LOCAL_HOSTNAMES = frozenset({"localhost", "127.0.0.1", "::1"})

_HOST_LABEL = r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
_HOST_AUTHORITY = re.compile(
    rf"(?:(?P<hostname>{_HOST_LABEL}(?:\.{_HOST_LABEL})*\.?)|\[(?P<ipv6>[0-9a-fA-F:.]+)\])(?::(?P<port>[0-9]+))?"
)


def _host_header_hostname(authority: str) -> str | None:
    match = _HOST_AUTHORITY.fullmatch(authority)
    if match is None:
        return None
    port = (match["port"] or "").lstrip("0")
    if len(port) > 5 or (port and int(port) > 65535):
        return None
    if ipv6 := match["ipv6"]:
        try:
            IPv6Address(ipv6)
        except ValueError:
            return None
        return ipv6.lower()
    return match["hostname"].lower()


def _origin_is_trusted(origin: str, cors_origins: list[str], trusted_hosts: frozenset[str]) -> bool:
    if origin in cors_origins:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False
    return parsed.hostname.lower() in trusted_hosts


def verify_browser_request(request: Request) -> None:
    """Validate the Host and any required Origin at API ingress."""
    settings = get_settings()
    if settings.API_TOKEN:
        return
    trusted_hosts = _LOCAL_HOSTNAMES | {host.lower() for host in settings.TRUSTED_HOSTS}
    hosts = request.headers.getlist("Host")
    if len(hosts) != 1 or _host_header_hostname(hosts[0]) not in trusted_hosts:
        raise HTTPException(
            status_code=403,
            detail="Untrusted or invalid Host header. To allow a hostname, add it to CIAREN_TRUSTED_HOSTS.",
        )
    origin = request.headers.get("Origin")
    if (
        request.method in _UNSAFE_METHODS
        and origin is not None
        and not _origin_is_trusted(origin, settings.CORS_ORIGINS, trusted_hosts)
    ):
        raise HTTPException(
            status_code=403,
            detail=(
                f"Cross-origin request from {origin!r} was refused. If this origin should "
                "be allowed, add it to CIAREN_CORS_ORIGINS; if you access Ciaren by a "
                "non-local hostname, add that host to CIAREN_TRUSTED_HOSTS or set "
                "CIAREN_API_TOKEN."
            ),
        )
