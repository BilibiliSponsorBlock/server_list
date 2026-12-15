#!/usr/bin/env python3
"""Validate the canonical JSON server catalog."""

from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "data" / "servers.json"
SCHEMA_URL = "https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/schema/server-list.schema.json"
ORGANIZATION_OWNER = "BilibiliSponsorBlock"
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,37}$")
SERVER_KEYS = {"owner", "url", "upstreamUrl", "role", "region", "mode", "provider"}
OPTIONAL_SERVER_KEYS = {"ipStack"}
SERVER_ROLES = {"primary", "mirror"}
SERVER_MODES = {"", "read-write", "upstream-first", "read-only"}
SERVER_IP_STACKS = {"", "IPv4", "IPv6", "All"}


def canonical_url(value: str) -> str:
    raw = value.strip() if isinstance(value, str) else ""
    if not raw:
        return ""
    try:
        parsed = urlsplit(raw)
        port = parsed.port
    except ValueError:
        return raw.rstrip("/")
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if not scheme or not host:
        return raw.rstrip("/")
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    default_port = (scheme == "https" and port == 443) or (scheme == "http" and port == 80)
    netloc = host if port is None or default_port else f"{host}:{port}"
    return f"{scheme}://{netloc}{parsed.path.rstrip('/')}"


def validate_url(value: object, field: str, allow_empty: bool = False) -> list[str]:
    if allow_empty and value == "":
        return []
    if not isinstance(value, str):
        return [f"{field}: expected a URL string"]
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return [f"{field}: malformed URL"]
    errors = []
    if parsed.scheme != "https":
        errors.append(f"{field}: URL must use HTTPS")
    if not parsed.hostname:
        errors.append(f"{field}: URL must include a hostname")
    if parsed.username is not None or parsed.password is not None:
        errors.append(f"{field}: credentials must not be embedded in URLs")
    if parsed.query or parsed.fragment:
        errors.append(f"{field}: query strings and fragments are not allowed")
    if parsed.path != "":
        errors.append(f"{field}: use the server origin without trailing slash or API path")
    return errors


def validate_provider_url(value: object, field: str) -> list[str]:
    if value == "":
        return []
    if not isinstance(value, str):
        return [f"{field}: expected an HTTPS URL or an empty string"]
    try:
        parsed = urlsplit(value)
        _ = parsed.port
    except ValueError:
        return [f"{field}: malformed URL"]
    errors = []
    if parsed.scheme != "https" or not parsed.hostname:
        errors.append(f"{field}: provider links must be absolute HTTPS URLs")
    if parsed.username is not None or parsed.password is not None:
        errors.append(f"{field}: credentials must not be embedded in URLs")
    if parsed.query or parsed.fragment:
        errors.append(f"{field}: query strings and fragments are not allowed")
    return errors


def validate(catalog: object) -> list[str]:
    errors: list[str] = []
    if not isinstance(catalog, dict):
        return ["catalog must be a JSON object"]
    if set(catalog) != {"$schema", "schemaVersion", "updatedAt", "servers"}:
        errors.append("catalog must contain exactly $schema, schemaVersion, updatedAt, servers")
    if catalog.get("$schema") != SCHEMA_URL:
        errors.append(f"$schema must be {SCHEMA_URL}")
    if catalog.get("schemaVersion") != 4:
        errors.append("schemaVersion must be 4")
    try:
        date.fromisoformat(catalog.get("updatedAt", ""))
    except (TypeError, ValueError):
        errors.append("updatedAt must be an ISO 8601 date (YYYY-MM-DD)")
    servers = catalog.get("servers")
    if not isinstance(servers, list):
        errors.append("servers must be an array")
        return errors
    seen_urls: set[str] = set()
    for index, server in enumerate(servers):
        label = f"servers[{index}]"
        if not isinstance(server, dict):
            errors.append(f"{label} must be an object")
            continue
        keys = set(server)
        missing_keys = SERVER_KEYS - keys
        extra_keys = keys - SERVER_KEYS - OPTIONAL_SERVER_KEYS
        if missing_keys or extra_keys:
            errors.append(
                f"{label} must contain {', '.join(sorted(SERVER_KEYS))} (optional: {', '.join(sorted(OPTIONAL_SERVER_KEYS))})"
            )
        owner = server.get("owner")
        if not isinstance(owner, str) or not OWNER_RE.fullmatch(owner):
            errors.append(f"{label}.owner must be a valid GitHub username")
        url = server.get("url")
        errors.extend(f"{label}.{message}" for message in validate_url(url, "url"))
        if isinstance(url, str):
            canonical = canonical_url(url)
            if canonical and canonical in seen_urls:
                errors.append(f"{label}.url duplicates {url!r}")
            if canonical:
                seen_urls.add(canonical)
        upstream = server.get("upstreamUrl")
        errors.extend(f"{label}.{message}" for message in validate_url(upstream, "upstreamUrl", allow_empty=True))
        role = server.get("role")
        if not isinstance(role, str) or role not in SERVER_ROLES:
            errors.append(f"{label}.role must be one of: {', '.join(sorted(SERVER_ROLES))}")
        if role == "primary" and isinstance(owner, str) and owner.casefold() != ORGANIZATION_OWNER.casefold():
            errors.append(f"{label}.role='primary' is restricted to {ORGANIZATION_OWNER}")
        if (
            role == "mirror"
            and isinstance(url, str)
            and isinstance(upstream, str)
            and upstream
            and canonical_url(url) == canonical_url(upstream)
        ):
            errors.append(f"{label}.upstreamUrl must not point to the server's own url")
        region = server.get("region")
        if not isinstance(region, str) or len(region) > 32:
            errors.append(f"{label}.region must be a string of at most 32 characters")
        mode = server.get("mode")
        if not isinstance(mode, str) or mode not in SERVER_MODES:
            errors.append(f"{label}.mode must be one of: {', '.join(repr(item) for item in sorted(SERVER_MODES))}")
        if "ipStack" in server:
            ip_stack = server.get("ipStack")
            if not isinstance(ip_stack, str) or ip_stack not in SERVER_IP_STACKS:
                errors.append(f"{label}.ipStack must be one of: {', '.join(repr(item) for item in sorted(SERVER_IP_STACKS))}")
        provider = server.get("provider")
        if not isinstance(provider, dict) or set(provider) != {"name", "url"}:
            errors.append(f"{label}.provider must contain exactly name and url; both may be empty strings")
        else:
            if not isinstance(provider["name"], str) or len(provider["name"]) > 80:
                errors.append(f"{label}.provider.name must be a string of at most 80 characters")
            errors.extend(f"{label}.{message}" for message in validate_provider_url(provider["url"], "provider.url"))
    return errors


def read_catalog(path: Path = SOURCE) -> dict:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"cannot read {path}: {error}") from error


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=SOURCE)
    args = parser.parse_args()
    try:
        catalog = read_catalog(args.input)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    errors = validate(catalog)
    if errors:
        print("Catalog validation failed:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1
    print(f"Catalog valid: {len(catalog['servers'])} server(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
