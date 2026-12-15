#!/usr/bin/env python3
"""Validate a pull request catalog from trusted base-branch code."""

from __future__ import annotations

import base64
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote
from urllib.request import Request, urlopen

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from availability import fetch_capabilities_json, probe_capabilities, probe_ready
from catalog import canonical_url, validate
from consistency import fetch_reference_samples, probe_server_consistency
from ownership import ownership_errors


REPOSITORY = os.environ.get("GITHUB_REPOSITORY", "")
PR_NUMBER = os.environ.get("PR_NUMBER", "")
EXPECTED_HEAD = os.environ.get("PR_HEAD_SHA", "")
EXPECTED_BASE = os.environ.get("PR_BASE_SHA", "")
TOKEN = os.environ.get("GITHUB_TOKEN", "")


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
    output_path = os.environ.get("GITHUB_OUTPUT")
    if output_path:
        with open(output_path, "a", encoding="utf-8") as file:
            file.write(f"{name}={value}\n")


def write_step_summary(lines: list[str]) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_path and lines:
        with open(summary_path, "a", encoding="utf-8") as file:
            file.write("\n".join(lines) + "\n")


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


def auto_merge_blockers(
    base_catalog: dict,
    proposed_catalog: dict,
    changed_servers: list[dict],
) -> list[str]:
    """Return reasons why changed catalog entries cannot be auto-approved/auto-merged."""
    base_list = base_catalog.get("servers", [])
    proposed_list = proposed_catalog.get("servers", [])
    base_order = [canonical_url(item["url"]) for item in base_list]
    proposed_order = [canonical_url(item["url"]) for item in proposed_list]
    base_by_url = {canonical_url(item["url"]): item for item in base_list}
    proposed_by_url = {canonical_url(item["url"]): item for item in proposed_list}
    known_urls = set(base_by_url)
    blockers: list[str] = []

    for server in changed_servers:
        url = server.get("url", "<unknown>")
        if server.get("role") != "mirror":
            blockers.append(
                f"{url}: only role='mirror' entries can be auto-merged; role={server.get('role')!r} requires maintainer review"
            )
        upstream = (server.get("upstreamUrl") or "").strip()
        canonical_upstream = canonical_url(upstream)
        if not upstream:
            blockers.append(f"{url}: upstreamUrl is empty; maintainer review required")
        elif canonical_upstream not in known_urls:
            blockers.append(
                f"{url}: upstreamUrl {upstream!r} is not a known server in the catalog; maintainer review required"
            )
        elif canonical_url(url) == canonical_upstream:
            blockers.append(f"{url}: upstreamUrl must not point to the server's own url")

    kept_base = [u for u in base_order if u in proposed_by_url]
    kept_proposed = [u for u in proposed_order if u in base_by_url]
    if kept_proposed != kept_base:
        blockers.append("existing server order changed; maintainer review required")

    last_existing_idx = max((i for i, u in enumerate(proposed_order) if u in base_by_url), default=-1)
    if last_existing_idx >= 0 and any(u not in base_by_url for u in proposed_order[:last_existing_idx]):
        blockers.append("new servers must be appended to the end of servers; maintainer review required")

    for url, item in base_by_url.items():
        if url not in proposed_by_url and item.get("role") == "primary":
            blockers.append(f"{item.get('url', url)}: removing a primary server requires maintainer review")

    return blockers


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
        output("auto_approve", "false")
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
    base_servers = {canonical_url(item["url"]): item for item in base_catalog.get("servers", [])}
    proposed_servers = {canonical_url(item["url"]): item for item in proposed_catalog.get("servers", [])}
    errors = ownership_errors(base_catalog, proposed_catalog, author, False, organization_owner)
    if errors:
        raise ValueError("Catalog ownership check failed:\n" + "\n".join(f"- {error}" for error in errors))

    changed_servers = [
        server
        for url, server in proposed_servers.items()
        if base_servers.get(url) != server
    ]

    blockers = auto_merge_blockers(base_catalog, proposed_catalog, changed_servers)
    auto_approve = catalog_only and not blockers
    output("auto_approve", "true" if auto_approve else "false")

    summary_lines = [
        "### PR 目录校验报告",
        "",
        f"- 变更服务器数量：`{len(changed_servers)}`",
        f"- 允许自动审批合并：`{'是' if auto_approve else '否（需维护者人工审核）'}`",
    ]
    if blockers:
        summary_lines.append("")
        summary_lines.append("#### 需人工审核原因")
        summary_lines.extend(f"- {blocker}" for blocker in blockers)

    check_errors: list[str] = []
    if changed_servers:
        ref_upstream, ref_buckets = fetch_reference_samples()
        ref_cap_ok, ref_cap, _ = fetch_capabilities_json(ref_upstream)
        reference_capabilities = ref_cap if ref_cap_ok else None
        summary_lines.extend(
            [
                "",
                f"#### 节点检查结果（基准上游：`{ref_upstream}`，抽样桶：`{', '.join(sorted(ref_buckets))}`）",
                "",
                "| URL | `/api/ready` | `/api/capabilities` | 上游一致性 |",
                "| --- | --- | --- | --- |",
            ]
        )

        for server in changed_servers:
            url = server["url"]
            ip_stack = server.get("ipStack", "") if isinstance(server.get("ipStack"), str) else ""
            role = server.get("role", "mirror")
            owner = server.get("owner", "")

            ready_ok, ready_msg = probe_ready(url, ip_stack)
            if not ready_ok:
                check_errors.append(f"{url} is unavailable at GET /api/ready: {ready_msg}")
            else:
                print(f"{url}: GET /api/ready {ready_msg}")

            cap_ok, cap_msg = probe_capabilities(
                url,
                role,
                owner,
                organization_owner,
                reference_capabilities=reference_capabilities,
            )
            if not cap_ok:
                check_errors.append(f"{url} failed GET /api/capabilities check: {cap_msg}")
            else:
                print(f"{url}: GET /api/capabilities {cap_msg}")

            if ready_ok and cap_ok:
                cons_ok, cons_msg = probe_server_consistency(url, ref_upstream, ref_buckets)
                if not cons_ok:
                    check_errors.append(f"{url} failed upstream data consistency check: {cons_msg}")
                else:
                    print(f"{url}: consistency {cons_msg}")
            else:
                cons_ok, cons_msg = False, "skipped due to earlier check failure"

            summary_lines.append(
                f"| `{url}` | `{'PASS' if ready_ok else 'FAIL'}` {ready_msg} | "
                f"`{'PASS' if cap_ok else 'FAIL'}` {cap_msg} | "
                f"`{'PASS' if cons_ok else 'FAIL'}` {cons_msg} |"
            )

    write_step_summary(summary_lines)
    if check_errors:
        raise ValueError("Changed server checks failed:\n" + "\n".join(f"- {error}" for error in check_errors))

    print(f"Catalog checks passed for {len(changed_servers)} changed server(s); auto_approve={auto_approve}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as error:
        print(error, file=sys.stderr)
        raise SystemExit(1)
