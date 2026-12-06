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
ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{1,62}$")
OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,37}$")
SERVER_KEYS = {"id", "name", "owner", "url", "upstreamUrl", "provider", "region", "operator", "description"}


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
    if parsed.path not in ("", "/"):
        errors.append(f"{field}: use the server origin without an API path")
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
    if catalog.get("schemaVersion") != 1:
        errors.append("schemaVersion must be 1")
    try:
        date.fromisoformat(catalog.get("updatedAt", ""))
    except (TypeError, ValueError):
        errors.append("updatedAt must be an ISO 8601 date (YYYY-MM-DD)")
    servers = catalog.get("servers")
    if not isinstance(servers, list):
        errors.append("servers must be an array")
        return errors
    seen: set[str] = set()
    for index, server in enumerate(servers):
        label = f"servers[{index}]"
        if not isinstance(server, dict):
            errors.append(f"{label} must be an object")
            continue
        if set(server) != SERVER_KEYS:
            errors.append(f"{label} must contain exactly: {', '.join(sorted(SERVER_KEYS))}")
        identifier = server.get("id")
        if not isinstance(identifier, str) or not ID_RE.fullmatch(identifier):
            errors.append(f"{label}.id must be a unique lowercase slug (2-63 characters)")
        elif identifier in seen:
            errors.append(f"{label}.id duplicates {identifier!r}")
        else:
            seen.add(identifier)
        owner = server.get("owner")
        if not isinstance(owner, str) or not OWNER_RE.fullmatch(owner):
            errors.append(f"{label}.owner must be a valid GitHub username")
        for key, limit in (("name", 80), ("region", 80), ("operator", 80), ("description", 300)):
            value = server.get(key)
            if not isinstance(value, str) or len(value) > limit or (key != "description" and not value.strip()):
                errors.append(f"{label}.{key} must be a string (max {limit} characters)" + (" and not empty" if key != "description" else ""))
        errors.extend(f"{label}.{message}" for message in validate_url(server.get("url"), "url"))
        errors.extend(f"{label}.{message}" for message in validate_url(server.get("upstreamUrl"), "upstreamUrl", allow_empty=True))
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
