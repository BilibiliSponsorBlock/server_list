#!/usr/bin/env python3
"""Queue squash auto-merge for a validated catalog-only PR."""

from __future__ import annotations

import json
import os
import sys
from urllib.request import Request, urlopen


REPOSITORY = os.environ["GITHUB_REPOSITORY"]
PR_NUMBER = os.environ["PR_NUMBER"]
TOKEN = os.environ["GITHUB_TOKEN"]
EXPECTED_HEAD = os.environ["PR_HEAD_SHA"]


def graphql(query: str, variables: dict):
    request = Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "Content-Type": "application/json",
        },
    )
    with urlopen(request, timeout=20) as response:
        result = json.load(response)
    if result.get("errors"):
        raise ValueError("GitHub GraphQL request failed: " + json.dumps(result["errors"]))
    return result["data"]


def main() -> int:
    repository, number = REPOSITORY.split("/", 1), int(PR_NUMBER)
    query = """
    query($owner: String!, $name: String!, $number: Int!) {
      repository(owner: $owner, name: $name) {
        pullRequest(number: $number) {
          id
          state
          headRefOid
          mergeable
          autoMergeRequest { mergeMethod }
        }
      }
    }
    """
    pr = graphql(query, {"owner": repository[0], "name": repository[1], "number": number})["repository"]["pullRequest"]
    if pr["state"] != "OPEN" or pr["headRefOid"] != EXPECTED_HEAD:
        raise ValueError("PR state or head commit changed after validation")
    if pr["mergeable"] == "CONFLICTING":
        print("PR has merge conflicts; auto-merge will be queued after the branch is updated")
        return 0
    if pr.get("autoMergeRequest"):
        print("Auto-merge is already enabled")
        return 0

    mutation = """
    mutation($input: EnablePullRequestAutoMergeInput!) {
      enablePullRequestAutoMerge(input: $input) {
        pullRequest { number autoMergeRequest { mergeMethod } }
      }
    }
    """
    result = graphql(
        mutation,
        {"input": {"pullRequestId": pr["id"], "mergeMethod": "SQUASH"}},
    )
    print(f"Auto-merge enabled for PR #{result['enablePullRequestAutoMerge']['pullRequest']['number']}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
