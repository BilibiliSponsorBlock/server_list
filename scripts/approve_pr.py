#!/usr/bin/env python3
"""Approve a PR only when its sole change is a valid server catalog update."""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

sys.path.insert(0, str(Path(__file__).resolve().parent))

from availability import check_catalog_availability
from ownership import ownership_errors
from catalog import validate  # noqa: E402


def api(path: str, method: str = "GET", body: dict | None = None):
    request = Request(
        f"https://api.github.com{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main() -> int:
    owner = os.environ["GITHUB_REPOSITORY"]
    number = os.environ["PR_NUMBER"]
    pr = api(f"/repos/{owner}/pulls/{number}")
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        print("PR is not an open request targeting main; skipping approval")
        return 0
    files = []
    page = 1
    while True:
        batch = api(f"/repos/{owner}/pulls/{number}/files?per_page=100&page={page}")
        files.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    if not any(item["filename"] == "data/servers.json" for item in files):
        print("PR does not change the server catalog; no catalog checks or automatic approval are needed")
        return 0
    head_sha = quote(pr["head"]["sha"], safe="")
    base_sha = quote(pr["base"]["sha"], safe="")

    def catalog_at(sha: str) -> dict:
        content = api(f"/repos/{owner}/contents/data/servers.json?ref={sha}")
        return json.loads(base64.b64decode(content["content"]).decode("utf-8"))

    base_catalog = catalog_at(base_sha)
    catalog = catalog_at(head_sha)
    errors = validate(catalog)
    if errors:
        print("Catalog validation failed; PR will not be approved:", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    author = pr["user"]["login"]
    is_maintainer = False
    organization_owner = owner.split("/", 1)[0]
    base_servers = {item["url"]: item for item in base_catalog.get("servers", [])}
    proposed_servers = {item["url"]: item for item in catalog.get("servers", [])}
    organization_entry_changed = any(
        base_servers.get(url) != proposed_servers.get(url)
        and any(
            server is not None
            and server.get("owner", "").casefold() == organization_owner.casefold()
            for server in (base_servers.get(url), proposed_servers.get(url))
        )
        for url in base_servers.keys() | proposed_servers.keys()
    )
    if organization_entry_changed:
        try:
            permission = api(f"/repos/{owner}/collaborators/{quote(author, safe='')}/permission").get("permission")
        except HTTPError as error:
            if error.code == 404:
                permission = None
            else:
                raise
        is_maintainer = permission in ("admin", "maintain")
    errors = ownership_errors(base_catalog, catalog, author, is_maintainer, organization_owner)
    if errors:
        print("Catalog ownership check failed; PR will not be approved:", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    errors = check_catalog_availability(catalog)
    if errors:
        print("API availability check failed; PR will not be approved:", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    if len(files) != 1 or files[0]["filename"] != "data/servers.json" or files[0]["status"] not in ("added", "modified"):
        print("Catalog checks passed; automatic approval is limited to PRs changing only data/servers.json")
        return 0
    try:
        api(f"/repos/{owner}/pulls/{number}/reviews", "POST", {"event": "APPROVE", "body": "自动批准：目录格式、记录所有权和服务器 API 可用性检查均已通过。"})
    except HTTPError as error:
        if error.code == 422:
            print("GitHub did not accept the approval (for example, self-approval is not allowed):", error.read().decode("utf-8", "replace"), file=sys.stderr)
            return 1
        raise
    print("PR approved after validating the server catalog")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
