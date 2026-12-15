#!/usr/bin/env python3
"""Check readiness, capabilities, and upstream data consistency for all cataloged servers."""

from __future__ import annotations

import argparse
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from availability import fetch_capabilities_json, is_ipv6_unreachable_error, probe_capabilities, probe_ready
from catalog import SOURCE, canonical_url, read_catalog, validate
from consistency import DEFAULT_REFERENCE_UPSTREAMS, DEFAULT_SAMPLE_COUNT, fetch_reference_samples, probe_server_consistency


def _normalize_url(url: str) -> str:
    return canonical_url(url)


def _check_single_server(
    server: dict,
    ref_upstream: str | None,
    ref_buckets: dict[str, dict[str, dict]] | None,
    reference_capabilities: dict | None,
    allow_ipv6_skip: bool,
    skip_urls: set[str] | None = None,
) -> dict[str, str]:
    url = server["url"]
    role = server.get("role", "mirror")
    owner = server.get("owner", "")
    ip_stack = server.get("ipStack", "") if isinstance(server.get("ipStack"), str) else ""

    if skip_urls and _normalize_url(url) in skip_urls:
        return {
            "url": url,
            "status": "SKIP",
            "ready": "skipped (--skip-url)",
            "capabilities": "skipped (--skip-url)",
            "consistency": "skipped (--skip-url)",
        }

    ready_ok, ready_msg = probe_ready(url, ip_stack)
    if not ready_ok:
        if allow_ipv6_skip and is_ipv6_unreachable_error(ready_msg):
            return {
                "url": url,
                "status": "SKIP",
                "ready": ready_msg,
                "capabilities": "skipped (no IPv6 route)",
                "consistency": "skipped (no IPv6 route)",
            }
        return {
            "url": url,
            "status": "FAIL",
            "ready": ready_msg,
            "capabilities": "skipped",
            "consistency": "skipped",
        }

    cap_ok, cap_msg = probe_capabilities(
        url,
        role,
        owner,
        reference_capabilities=reference_capabilities,
    )
    if not cap_ok:
        return {
            "url": url,
            "status": "FAIL",
            "ready": ready_msg,
            "capabilities": cap_msg,
            "consistency": "skipped",
        }

    if ref_upstream is None or ref_buckets is None:
        return {
            "url": url,
            "status": "PASS",
            "ready": ready_msg,
            "capabilities": cap_msg,
            "consistency": "skipped (--skip-consistency)",
        }

    cons_ok, cons_msg = probe_server_consistency(url, ref_upstream, ref_buckets)
    if not cons_ok:
        if allow_ipv6_skip and is_ipv6_unreachable_error(cons_msg):
            return {
                "url": url,
                "status": "SKIP",
                "ready": ready_msg,
                "capabilities": cap_msg,
                "consistency": cons_msg,
            }
        return {
            "url": url,
            "status": "FAIL",
            "ready": ready_msg,
            "capabilities": cap_msg,
            "consistency": cons_msg,
        }

    return {
        "url": url,
        "status": "PASS",
        "ready": ready_msg,
        "capabilities": cap_msg,
        "consistency": cons_msg,
    }


def _write_summary(
    summary_file: Path,
    results: list[dict[str, str]],
    ref_upstream: str | None,
    ref_buckets: dict[str, dict[str, dict]] | None,
) -> None:
    passed = sum(1 for item in results if item["status"] == "PASS")
    skipped = sum(1 for item in results if item["status"] == "SKIP")
    failed = sum(1 for item in results if item["status"] == "FAIL")

    lines = [
        "### 服务器目录巡检报告",
        "",
        f"- 总计：`{len(results)}` 台 | 通过：`{passed}` | 跳过：`{skipped}` | 失败：`{failed}`",
    ]
    if ref_upstream and ref_buckets:
        lines.append(f"- 基准上游：`{ref_upstream}` | 随机抽样桶：`{', '.join(sorted(ref_buckets))}`")
    lines.extend(
        [
            "",
            "| 状态 | URL | `/api/ready` | `/api/capabilities` | 上游一致性 |",
            "| --- | --- | --- | --- | --- |",
        ]
    )
    for item in results:
        lines.append(
            f"| `{item['status']}` | `{item['url']}` | {item['ready']} | {item['capabilities']} | {item['consistency']} |"
        )
    summary_file.parent.mkdir(parents=True, exist_ok=True)
    with summary_file.open("a", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=SOURCE)
    parser.add_argument("--skip-consistency", action="store_true")
    parser.add_argument("--samples", type=int, default=DEFAULT_SAMPLE_COUNT)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--allow-ipv6-skip", action="store_true")
    parser.add_argument("--skip-url", action="append", default=[])
    parser.add_argument("--summary-file", type=Path, default=None)
    args = parser.parse_args()
    skip_urls = {_normalize_url(u) for u in args.skip_url if u.strip()}

    try:
        catalog = read_catalog(args.input)
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1

    errors = validate(catalog)
    if errors:
        print("目录格式无效，未执行巡检：", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1

    ref_upstream: str | None = None
    ref_buckets: dict[str, dict[str, dict]] | None = None
    if not args.skip_consistency:
        try:
            ref_upstream, ref_buckets = fetch_reference_samples(sample_count=args.samples)
            print(f"Reference upstream: {ref_upstream} (buckets: {', '.join(sorted(ref_buckets))})")
        except Exception as error:
            print(f"获取官方上游基准样本失败：{error}", file=sys.stderr)
            return 1

    cap_source = ref_upstream or DEFAULT_REFERENCE_UPSTREAMS[0]
    ref_cap_ok, ref_cap, _ = fetch_capabilities_json(cap_source)
    reference_capabilities = ref_cap if ref_cap_ok else None

    servers = catalog.get("servers", [])
    max_workers = max(1, min(args.workers, len(servers) or 1))
    with ThreadPoolExecutor(max_workers=max_workers) as executor:
        results = list(
            executor.map(
                lambda server: _check_single_server(
                    server,
                    ref_upstream,
                    ref_buckets,
                    reference_capabilities,
                    args.allow_ipv6_skip,
                    skip_urls,
                ),
                servers,
            )
        )

    failures: list[dict[str, str]] = []
    for item in results:
        line = (
            f"[{item['status']}] {item['url']} | ready={item['ready']} | "
            f"cap={item['capabilities']} | consistency={item['consistency']}"
        )
        if item["status"] == "FAIL":
            failures.append(item)
            print(line, file=sys.stderr)
        else:
            print(line)

    if args.summary_file is not None:
        _write_summary(args.summary_file, results, ref_upstream, ref_buckets)

    if failures:
        print(f"巡检失败：{len(failures)} 台服务器未通过检查", file=sys.stderr)
        return 1

    print(f"巡检通过：{len(results)} 台服务器检查完成")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
