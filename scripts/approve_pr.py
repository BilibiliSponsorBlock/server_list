#!/usr/bin/env python3
"""Approve a catalog-only PR after the required validation job succeeds."""

from __future__ import annotations

import json
import os
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen


REPOSITORY = os.environ["GITHUB_REPOSITORY"]
PR_NUMBER = os.environ["PR_NUMBER"]
TOKEN = os.environ["GITHUB_TOKEN"]
EXPECTED_HEAD = os.environ["PR_HEAD_SHA"]


def api(path: str, method: str = "GET", body: dict | None = None):
    request = Request(
        f"https://api.github.com{path}",
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def main() -> int:
    pr = api(f"/repos/{REPOSITORY}/pulls/{PR_NUMBER}")
    if pr["state"] != "open" or pr["base"]["ref"] != "main":
        raise ValueError("PR is not open against main")
    if pr["head"]["sha"] != EXPECTED_HEAD:
        raise ValueError("PR head changed after validation; a new check run is required")

    files = api(f"/repos/{REPOSITORY}/pulls/{PR_NUMBER}/files?per_page=100")
    if len(files) != 1 or files[0]["filename"] != "data/servers.json" or files[0]["status"] != "modified":
        raise ValueError("Automatic approval requires a PR changing only data/servers.json")

    reviews = api(f"/repos/{REPOSITORY}/pulls/{PR_NUMBER}/reviews?per_page=100")
    if any(
        review["user"]["login"] in ("github-actions", "github-actions[bot]")
        and review["state"] == "APPROVED"
        and review.get("commit_id") == EXPECTED_HEAD
        for review in reviews
    ):
        print("This commit already has the required automatic approval")
        return 0

    api(
        f"/repos/{REPOSITORY}/pulls/{PR_NUMBER}/reviews",
        "POST",
        {
            "event": "APPROVE",
            "commit_id": EXPECTED_HEAD,
            "body": "目录结构、记录所有权、节点能力、可用性与上游数据一致性抽样检查均已通过。",
        },
    )
    print("PR approved for the validated commit")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except HTTPError as error:
        print(f"GitHub API request failed ({error.code}): {error.read().decode('utf-8', 'replace')}", file=sys.stderr)
        raise SystemExit(1)
    except Exception as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
