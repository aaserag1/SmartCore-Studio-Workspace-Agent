"""Browser data locations and URL validation."""

from __future__ import annotations

import asyncio
import ipaddress
import os
from pathlib import Path
import re
import socket
from urllib.parse import urlparse


PROJECT_ROOT = Path(__file__).resolve().parent.parent

_BLOCKED_HOSTS = {
    "metadata.google.internal",
    "metadata.goog",
    "169.254.169.254",
}

_AGENT_BLOCKED_HOSTS = _BLOCKED_HOSTS | {
    "localhost",
    "localhost.localdomain",
    "ip6-localhost",
    "ip6-loopback",
}

_IPV4_COMPAT_NET = ipaddress.IPv6Network("::/96")
_NAT64_WELL_KNOWN = ipaddress.IPv6Network("64:ff9b::/96")
_NAT64_LOCAL = ipaddress.IPv6Network("64:ff9b:1::/48")


def get_browser_media_dir(base_dir: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    target = root / ".smartcore" / "media" / "browser"
    target.mkdir(parents=True, exist_ok=True)
    return target


def get_browser_profile_dir(base_dir: Path | None = None) -> Path:
    data_dir = os.environ.get("SMARTCORE_DATA_DIR", "").strip()
    root = base_dir or (Path(data_dir) if data_dir else PROJECT_ROOT)
    target = root / ".smartcore" / "browser-profile"
    target.mkdir(parents=True, exist_ok=True)
    return target


def _raw_authority(candidate_with_scheme: str) -> str:
    after_scheme = candidate_with_scheme.split("://", 1)[1]
    return re.split(r"[/?#]", after_scheme, maxsplit=1)[0]


def validate_browser_url(raw_url: str) -> str:
    """Validate and normalize a user/LLM-supplied browser URL safely."""
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F for ch in raw_url):
        raise ValueError("URL contains invalid control characters.")
    candidate = raw_url.strip()
    if not candidate:
        raise ValueError("URL cannot be empty.")
    if re.match(
        r"^(javascript|data|vbscript|file|about|chrome|edge|blob):",
        candidate,
        re.IGNORECASE,
    ):
        scheme = candidate.split(":", 1)[0]
        raise ValueError(f"Unsupported URL scheme {scheme!r}. Only http/https are allowed.")
    if "://" not in candidate:
        candidate = f"https://{candidate}"

    raw_auth = _raw_authority(candidate)
    if "\\" in raw_auth or any(ch.isspace() for ch in raw_auth):
        raise ValueError("URL authority cannot contain backslashes or whitespace.")

    parsed = urlparse(candidate)
    if parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme {parsed.scheme!r}. Only http/https are allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise ValueError("URL must include a hostname.")
    if host in _BLOCKED_HOSTS:
        raise ValueError(f"Access to metadata host {host!r} is blocked.")

    try:
        ip = ipaddress.ip_address(host)
        if ip.is_link_local:
            raise ValueError("Access to link-local IP addresses is blocked.")
    except ValueError as exc:
        if "link-local" in str(exc):
            raise

    return candidate


def _parse_ipv4_number(part: str) -> int | None:
    """Parse one WHATWG IPv4 component (decimal, octal `0...`, or hex `0x...`)."""
    if not part or not part.isascii():
        return None
    low = part.lower()
    if low.startswith("0x"):
        digits = low[2:]
        if digits == "":
            return 0
        if all(ch in "0123456789abcdef" for ch in digits):
            return int(digits, 16)
        return None
    if low.startswith("0") and len(low) > 1:
        if all(ch in "01234567" for ch in low):
            return int(low, 8)
        return None
    if low.isdigit():
        return int(low, 10)
    return None


def _parse_whatwg_ipv4(host: str) -> ipaddress.IPv4Address | None:
    """Decode canonical and non-canonical WHATWG IPv4 literals before DNS lookup."""
    parts = host.split(".")
    if not parts or any(part == "" for part in parts):
        return None
    last_num = _parse_ipv4_number(parts[-1])
    if last_num is None:
        return None
    if len(parts) > 4:
        raise ValueError(f"Invalid IPv4 literal {host!r}.")
    nums: list[int] = []
    for part in parts[:-1]:
        val = _parse_ipv4_number(part)
        if val is None or val < 0 or val > 255:
            raise ValueError(f"Invalid IPv4 literal {host!r}.")
        nums.append(val)
    max_last = 256 ** (5 - len(parts))
    if last_num < 0 or last_num >= max_last:
        raise ValueError(f"Invalid IPv4 literal {host!r}.")
    addr_int = sum(val * (256 ** (3 - idx)) for idx, val in enumerate(nums)) + last_num
    return ipaddress.IPv4Address(addr_int)


def validate_public_ip(ip: ipaddress.IPv4Address | ipaddress.IPv6Address) -> None:
    """Reject loopback, private, link-local, multicast, reserved, unspecified, or tunnelled IPs."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            validate_public_ip(ip.ipv4_mapped)
            return
        if ip.sixtofour is not None:
            validate_public_ip(ip.sixtofour)
        if ip.teredo is not None:
            validate_public_ip(ip.teredo[0])
            validate_public_ip(ip.teredo[1])
        if ip in _NAT64_LOCAL:
            raise ValueError(f"Access to NAT64 local IP address {str(ip)!r} is blocked for agent browser tools.")
        if ip in _NAT64_WELL_KNOWN:
            validate_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
            return
        if ip in _IPV4_COMPAT_NET:
            if ip.is_unspecified or ip.is_loopback:
                raise ValueError(f"Access to non-public IP address {str(ip)!r} is blocked for agent browser tools.")
            validate_public_ip(ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF))
            return
    if (
        ip.is_loopback
        or ip.is_private
        or ip.is_link_local
        or ip.is_multicast
        or ip.is_reserved
        or ip.is_unspecified
        or not ip.is_global
    ):
        raise ValueError(f"Access to non-public IP address {str(ip)!r} is blocked for agent browser tools.")


def resolve_agent_browser_url(raw_url: str) -> tuple[str, str, tuple[str, ...]]:
    """Validate an agent URL and return `(normalized_url, host, validated_public_ips)`."""
    candidate = validate_browser_url(raw_url)
    raw_auth = _raw_authority(candidate)
    parsed = urlparse(candidate)
    if parsed.username is not None or parsed.password is not None or "@" in raw_auth:
        raise ValueError("Userinfo (@) is not allowed in agent browser URLs.")
    port = parsed.port  # Validates port range cleanly.
    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host:
        raise ValueError("URL must include a hostname.")
    if host in _AGENT_BLOCKED_HOSTS or host.endswith((".localhost", ".local", ".internal")):
        raise ValueError(f"Access to local or internal host {host!r} is blocked for agent browser tools.")

    bare_host = host.split("%", 1)[0]
    literal_ip: ipaddress.IPv4Address | ipaddress.IPv6Address | None = None
    try:
        literal_ip = ipaddress.ip_address(bare_host)
    except ValueError:
        literal_ip = _parse_whatwg_ipv4(bare_host)

    if literal_ip is not None:
        validate_public_ip(literal_ip)
        return candidate, bare_host, (str(literal_ip),)

    target_port = port or (443 if parsed.scheme.lower() == "https" else 80)
    try:
        infos = socket.getaddrinfo(host, target_port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError(f"Could not resolve hostname {host!r}: {exc}") from exc

    if not infos:
        raise ValueError(f"Could not resolve hostname {host!r}.")

    validated_ips: list[str] = []
    for _family, _socktype, _proto, _canonname, sockaddr in infos:
        ip_text = str(sockaddr[0]).split("%", 1)[0]
        try:
            resolved_ip = ipaddress.ip_address(ip_text)
        except ValueError as exc:
            raise ValueError(f"Invalid resolved IP address {ip_text!r} for {host!r}.") from exc
        validate_public_ip(resolved_ip)
        ip_str = str(resolved_ip)
        if ip_str not in validated_ips:
            validated_ips.append(ip_str)

    return candidate, bare_host, tuple(validated_ips)


def validate_agent_browser_url(raw_url: str) -> str:
    """Validate an agent-supplied URL and verify its hostname/resolved IPs are public (SSRF-safe)."""
    return resolve_agent_browser_url(raw_url)[0]


async def aresolve_agent_browser_url(raw_url: str) -> tuple[str, str, tuple[str, ...]]:
    """Async-safe wrapper around ``resolve_agent_browser_url`` running DNS in a worker thread."""
    return await asyncio.to_thread(resolve_agent_browser_url, raw_url)


async def avalidate_agent_browser_url(raw_url: str) -> str:
    """Async-safe wrapper around ``validate_agent_browser_url`` running DNS resolution in a worker thread."""
    return await asyncio.to_thread(validate_agent_browser_url, raw_url)
