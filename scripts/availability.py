#!/usr/bin/env python3
"""Probe BSB readiness endpoints without allowing private-network targets."""

from __future__ import annotations

import errno
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit

TIMEOUT_SECONDS = 8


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

    host_header = f"[{host}]" if ":" in host else host
    if port != 443:
        host_header = f"{host_header}:{port}"
    last_error = "connection failed"
    all_v6_unreachable = True
    for address in addresses:
        is_v6 = ipaddress.ip_address(address).version == 6
        connection = PinnedHTTPSConnection(host, port, address)
        try:
            connection.request(
                "GET",
                "/api/ready",
                headers={
                    "Host": host_header,
                    "User-Agent": "BilibiliSponsorBlock-server-list/1.0",
                    "Accept": "text/plain, application/json",
                    "Connection": "close",
                },
            )
            response = connection.getresponse()
            status = response.status
            response.read(1024)
            response.close()
            if 200 <= status < 300:
                return True, f"HTTP {status}"
            all_v6_unreachable = False
            last_error = f"HTTP {status}"
        except OSError as error:
            if not (is_v6 and error.errno in (errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EAFNOSUPPORT)):
                all_v6_unreachable = False
            last_error = type(error).__name__
        except (ssl.SSLError, http.client.HTTPException, TimeoutError) as error:
            all_v6_unreachable = False
            last_error = type(error).__name__
        finally:
            connection.close()
    if all_v6_unreachable and all(ipaddress.ip_address(addr).version == 6 for addr in addresses):
        return False, "IPv6-only endpoint unreachable from this runner (no IPv6 route)"
    return False, last_error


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
