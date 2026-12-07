#!/usr/bin/env python3
"""Validate a pull request catalog from trusted base-branch code."""

from __future__ import annotations

import base64
import json
import os
import sys
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

from availability import check_catalog_availability
from catalog import validate
from ownership import ownership_errors


REPOSITORY = os.environ["GITHUB_REPOSITORY"]
PR_NUMBER = os.environ["PR_NUMBER"]
EXPECTED_HEAD = os.environ["PR_HEAD_SHA"]
EXPECTED_BASE = os.environ["PR_BASE_SHA"]
TOKEN = os.environ["GITHUB_TOKEN"]


def api(path: str):
    request = Request(
        f"https://api.github.com{path}",
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def output(name: str, value: str) -> None:
    with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as file:
        file.write(f"{name}={value}\n")


def catalog_at(sha: str) -> dict:
    result = api(f"/repos/{REPOSITORY}/contents/data/servers.json?ref={quote(sha, safe='')}")
    return json.loads(base64.b64decode(result["content"]).decode("utf-8"))


def pull_files(number: int) -> list[dict]:
    result = []
    page = 1
    while True:
        batch = api(f"/repos/{REPOSITORY}/pulls/{number}/files?per_page=100&page={page}")
        result.extend(batch)
        if len(batch) < 100:
            return result
        page += 1


def main() -> int:
    pr = api(f"/repos/{REPOSITORY}/pulls/{PR_NUMBER}")
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        raise ValueError("PR is not open against main")
    if pr["head"]["sha"] != EXPECTED_HEAD:
        raise ValueError("PR head changed during validation; a new check run is required")

    files = pull_files(int(PR_NUMBER))
    catalog_files = [item for item in files if item["filename"] == "data/servers.json"]
    catalog_only = len(files) == 1 and len(catalog_files) == 1 and catalog_files[0]["status"] == "modified"
    output("catalog_only", "true" if catalog_only else "false")
    output("catalog_changed", "true" if catalog_files else "false")

    if not catalog_files:
        print("PR does not change data/servers.json")
        return 0
    if any(item["status"] == "removed" for item in catalog_files):
        raise ValueError("data/servers.json cannot be removed")

    base_catalog = catalog_at(EXPECTED_BASE)
    proposed_catalog = catalog_at(EXPECTED_HEAD)
    errors = validate(proposed_catalog)
    if errors:
        raise ValueError("Catalog validation failed:\n" + "\n".join(f"- {error}" for error in errors))

    author = pr["user"]["login"]
    organization_owner = REPOSITORY.split("/", 1)[0]
    base_servers = {item["url"]: item for item in base_catalog.get("servers", [])}
    proposed_servers = {item["url"]: item for item in proposed_catalog.get("servers", [])}
    organization_entry_changed = any(
        base_servers.get(url) != proposed_servers.get(url)
        and any(
            server is not None
            and server.get("owner", "").casefold() == organization_owner.casefold()
            for server in (base_servers.get(url), proposed_servers.get(url))
        )
        for url in base_servers.keys() | proposed_servers.keys()
    )
    is_maintainer = False
    if organization_entry_changed:
        try:
            permission = api(
                f"/repos/{REPOSITORY}/collaborators/{quote(author, safe='')}/permission"
            ).get("permission")
        except HTTPError as error:
            if error.code != 404:
                raise
            permission = None
        is_maintainer = permission in ("admin", "maintain")

    errors = ownership_errors(
        base_catalog, proposed_catalog, author, is_maintainer, organization_owner
    )
    if errors:
        raise ValueError("Catalog ownership check failed:\n" + "\n".join(f"- {error}" for error in errors))

    changed_servers = [
        server
        for url, server in proposed_servers.items()
        if base_servers.get(url) != server
    ]
    errors = check_catalog_availability({"servers": changed_servers})
    if errors:
        raise ValueError("Changed server API check failed:\n" + "\n".join(f"- {error}" for error in errors))

    print(f"Catalog checks passed for {len(changed_servers)} changed server(s)")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
