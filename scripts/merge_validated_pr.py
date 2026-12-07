#!/usr/bin/env python3
"""Merge only catalog PRs whose trusted validation and approval jobs succeeded."""

from __future__ import annotations

import json
import os
import sys
from urllib.request import Request, urlopen


REPOSITORY = os.environ["GITHUB_REPOSITORY"]
RUN_ID = os.environ["WORKFLOW_RUN_ID"]
HEAD_SHA = os.environ["WORKFLOW_HEAD_SHA"]
TOKEN = os.environ["GITHUB_TOKEN"]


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
    run = api(f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}")
    if run["conclusion"] != "success" or run["head_sha"] != HEAD_SHA:
        raise ValueError("The source validation workflow did not succeed for the expected commit")

    jobs = api(f"/repos/{REPOSITORY}/actions/runs/{RUN_ID}/jobs?per_page=100")["jobs"]
    results = {job["name"].split(" (", 1)[0]: job["conclusion"] for job in jobs}
    if results.get("validate") != "success" or results.get("approve") != "success":
        print("Workflow run did not complete both catalog validation and approval; no merge")
        return 0

    candidates = api(f"/repos/{REPOSITORY}/pulls?state=open&base=main&per_page=100")
    pull_requests = [
        pr for pr in candidates
        if pr["state"] == "open"
        and pr["base"]["ref"] == "main"
        and pr["head"]["sha"] == HEAD_SHA
    ]
    if len(pull_requests) != 1:
        print(f"Expected one open PR for {HEAD_SHA}; found {len(pull_requests)}")
        return 0

    pr = pull_requests[0]
    number = pr["number"]
    files = api(f"/repos/{REPOSITORY}/pulls/{number}/files?per_page=100")
    if len(files) != 1 or files[0]["filename"] != "data/servers.json" or files[0]["status"] != "modified":
        print("PR is not a single-file catalog update; no automatic merge")
        return 0

    reviews = api(f"/repos/{REPOSITORY}/pulls/{number}/reviews?per_page=100")
    approved = any(
        review["user"]["login"] in ("github-actions", "github-actions[bot]")
        and review["state"] == "APPROVED"
        and review.get("commit_id") == HEAD_SHA
        for review in reviews
    )
    if not approved:
        print("No automation approval exists for this exact commit; no merge")
        return 0

    result = api(
        f"/repos/{REPOSITORY}/pulls/{number}/merge",
        "PUT",
        {"sha": HEAD_SHA, "merge_method": "squash"},
    )
    if not result.get("merged"):
        raise ValueError(f"GitHub did not merge PR #{number}: {result.get('message', 'unknown error')}")
    print(f"Merged PR #{number}: {result.get('sha')}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
