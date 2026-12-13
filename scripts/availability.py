#!/usr/bin/env python3
"""Probe BSB readiness and capabilities endpoints without allowing private-network targets."""

from __future__ import annotations

import errno
import http.client
import ipaddress
import json
import socket
import ssl
import time
from urllib.parse import urlsplit

TIMEOUT_SECONDS = 8
IPV6_UNREACHABLE_REASON = "IPv6-only endpoint unreachable from this runner (no IPv6 route)"
USER_AGENT = "BilibiliSponsorBlock-server-list/1.0"
_PREFERRED_ADDRESS_CACHE: dict[tuple[str, int], str] = {}


class PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connect to a previously resolved public IP while preserving TLS SNI."""

    def __init__(self, host: str, port: int, address: str):
        super().__init__(host, port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context())
        self.address = address

    def connect(self) -> None:
        raw_socket = socket.create_connection((self.address, self.port), timeout=self.timeout)
        try:
            self.sock = self._context.wrap_socket(raw_socket, server_hostname=self.host)
        except Exception:
            raw_socket.close()
            raise


def public_addresses(host: str, port: int) -> list[str]:
    try:
        literal = ipaddress.ip_address(host)
        if not literal.is_global:
            raise ValueError("host resolves to a non-public IP address")
        return [str(literal)]
    except ValueError as error:
        if str(error) == "host resolves to a non-public IP address":
            raise

    try:
        records = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise ValueError("host did not resolve") from error
    addresses = sorted({record[4][0].split("%", 1)[0] for record in records})
    if not addresses:
        raise ValueError("host did not resolve")
    if any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise ValueError("host resolves to a non-public IP address")
    return addresses


def check_ip_stack(addresses: list[str], ip_stack: str) -> str | None:
    if not ip_stack:
        return None
    has_v4 = any(ipaddress.ip_address(addr).version == 4 for addr in addresses)
    has_v6 = any(ipaddress.ip_address(addr).version == 6 for addr in addresses)
    if ip_stack == "IPv4" and (not has_v4 or has_v6):
        return f"ipStack is 'IPv4' but DNS returned IPv4={has_v4}, IPv6={has_v6}"
    if ip_stack == "IPv6" and (not has_v6 or has_v4):
        return f"ipStack is 'IPv6' but DNS returned IPv4={has_v4}, IPv6={has_v6}"
    if ip_stack == "All" and not (has_v4 and has_v6):
        return f"ipStack is 'All' but DNS returned IPv4={has_v4}, IPv6={has_v6}"
    return None


def is_ipv6_unreachable_error(message: str) -> bool:
    return IPV6_UNREACHABLE_REASON in message


def _read_bounded(response: http.client.HTTPResponse, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    remaining = max_bytes + 1
    while remaining > 0:
        chunk = response.read(min(65536, remaining))
        if not chunk:
            break
        chunks.append(chunk)
        remaining -= len(chunk)
    body = b"".join(chunks)
    if len(body) > max_bytes:
        raise ValueError(f"response exceeded {max_bytes} bytes")
    return body


def _order_addresses(host: str, port: int, addresses: list[str]) -> list[str]:
    v4 = [addr for addr in addresses if ipaddress.ip_address(addr).version == 4]
    v6 = [addr for addr in addresses if ipaddress.ip_address(addr).version == 6]
    interleaved: list[str] = []
    for index in range(max(len(v4), len(v6))):
        if index < len(v4):
            interleaved.append(v4[index])
        if index < len(v6):
            interleaved.append(v6[index])
    preferred = _PREFERRED_ADDRESS_CACHE.get((host, port))
    if preferred and preferred in interleaved:
        interleaved.remove(preferred)
        interleaved.insert(0, preferred)
    return interleaved


def pinned_https_get(
    origin: str,
    path: str,
    addresses: list[str] | None = None,
    accept: str = "application/json, text/plain",
    max_bytes: int = 2 * 1024 * 1024,
    retries: int = 1,
) -> tuple[int | None, bytes, str]:
    """Perform an HTTPS GET pinned to public IP addresses with bounded retry."""
    parsed = urlsplit(origin)
    host = parsed.hostname
    if parsed.scheme != "https" or not host:
        return None, b"", "expected an HTTPS origin"
    try:
        port = parsed.port or 443
        resolved = addresses if addresses is not None else public_addresses(host, port)
    except (ValueError, OSError) as error:
        return None, b"", str(error)

    ordered = _order_addresses(host, port, resolved)
    host_header = f"[{host}]" if ":" in host else host
    if port != 443:
        host_header = f"{host_header}:{port}"

    last_status: int | None = None
    last_body = b""
    last_error = "connection failed"
    all_v6_only = all(ipaddress.ip_address(addr).version == 6 for addr in ordered)

    for attempt in range(retries + 1):
        all_v6_unreachable = True
        for address in ordered:
            is_v6 = ipaddress.ip_address(address).version == 6
            connection = PinnedHTTPSConnection(host, port, address)
            try:
                connection.request(
                    "GET",
                    path,
                    headers={
                        "Host": host_header,
                        "User-Agent": USER_AGENT,
                        "Accept": accept,
                        "Connection": "close",
                    },
                )
                response = connection.getresponse()
                status = response.status
                body = _read_bounded(response, max_bytes)
                response.close()
                _PREFERRED_ADDRESS_CACHE[(host, port)] = address
                if status < 500:
                    return status, body, ""
                all_v6_unreachable = False
                last_status = status
                last_body = body
                last_error = f"HTTP {status}"
            except ValueError as error:
                return None, b"", str(error)
            except OSError as error:
                if not (is_v6 and error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EAFNOSUPPORT)):
                    all_v6_unreachable = False
                last_error = type(error).__name__
            except (ssl.SSLError, http.client.HTTPException, TimeoutError) as error:
                all_v6_unreachable = False
                last_error = type(error).__name__
            finally:
                connection.close()

        if all_v6_unreachable and all_v6_only:
            return None, b"", IPV6_UNREACHABLE_REASON
        if attempt < retries:
            time.sleep(0.5)

    if last_status is not None:
        return last_status, last_body, ""
    return None, b"", last_error


def probe_ready(origin: str, ip_stack: str = "") -> tuple[bool, str]:
    parsed = urlsplit(origin)
    host = parsed.hostname
    if parsed.scheme != "https" or not host:
        return False, "expected an HTTPS origin"
    try:
        port = parsed.port or 443
        addresses = public_addresses(host, port)
    except (ValueError, OSError) as error:
        return False, str(error)

    stack_error = check_ip_stack(addresses, ip_stack)
    if stack_error:
        return False, stack_error

    status, _, error = pinned_https_get(
        origin,
        "/api/ready",
        addresses=addresses,
        accept="text/plain, application/json",
        max_bytes=4096,
    )
    if status is None:
        return False, error
    if 200 <= status < 300:
        return True, f"HTTP {status}"
    return False, f"HTTP {status}"


def fetch_capabilities_json(origin: str) -> tuple[bool, dict | None, str]:
    status, body, error = pinned_https_get(origin, "/api/capabilities", max_bytes=65536)
    if status is None:
        return False, None, error
    if not 200 <= status < 300:
        return False, None, f"HTTP {status}"
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, None, "invalid JSON from /api/capabilities"
    if not isinstance(payload, dict):
        return False, None, "/api/capabilities did not return a JSON object"
    return True, payload, ""


def evaluate_capabilities(
    payload: object,
    role: str,
    owner: str,
    organization_owner: str = "BilibiliSponsorBlock",
    reference_capabilities: dict | None = None,
) -> tuple[bool, str]:
    """Validate /api/capabilities response against the cataloged node role and owner."""
    if not isinstance(payload, dict):
        return False, "/api/capabilities did not return a JSON object"

    if role == "mirror" or owner.casefold() != organization_owner.casefold():
        if reference_capabilities is not None and payload == reference_capabilities:
            return True, "transparent reverse proxy (matches official /api/capabilities)"
        if payload.get("role") == "primary":
            return False, "/api/capabilities reports role='primary'; independent primary servers are not accepted as mirrors"
        if payload.get("dataSource") == "authoritative":
            return False, "/api/capabilities reports dataSource='authoritative'"
        if payload.get("writePolicy") == "local":
            return False, "/api/capabilities reports writePolicy='local'; mirrors must not use independent local-only writes"
        if payload.get("upstreamConfigured") is False:
            return False, "/api/capabilities reports upstreamConfigured=false"

    return (
        True,
        f"role={payload.get('role')}, writePolicy={payload.get('writePolicy')}, dataSource={payload.get('dataSource')}",
    )


def probe_capabilities(
    origin: str,
    role: str,
    owner: str,
    organization_owner: str = "BilibiliSponsorBlock",
    reference_capabilities: dict | None = None,
) -> tuple[bool, str]:
    status, body, error = pinned_https_get(origin, "/api/capabilities", max_bytes=65536)
    if status is None:
        return False, error
    if status == 404:
        return True, "not implemented (HTTP 404)"
    if not 200 <= status < 300:
        return False, f"HTTP {status}"
    try:
        payload = json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return False, "invalid JSON from /api/capabilities"
    return evaluate_capabilities(
        payload,
        role,
        owner,
        organization_owner,
        reference_capabilities=reference_capabilities,
    )


def check_catalog_availability(catalog: dict) -> list[str]:
    errors = []
    for server in catalog.get("servers", []):
        ip_stack = server.get("ipStack", "") if isinstance(server.get("ipStack"), str) else ""
        ok, result = probe_ready(server["url"], ip_stack)
        if not ok:
            errors.append(f"{server['url']} is unavailable at GET /api/ready: {result}")
        else:
            print(f"{server['url']}: GET /api/ready {result}")
    return errors
