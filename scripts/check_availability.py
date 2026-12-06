#!/usr/bin/env python3
"""Require every listed main server to pass its public readiness endpoint."""

from __future__ import annotations

import sys

from availability import check_catalog_availability
from catalog import read_catalog, validate


def main() -> int:
    try:
        catalog = read_catalog()
    except ValueError as error:
        print(error, file=sys.stderr)
        return 1
    errors = validate(catalog)
    if errors:
        print("目录格式无效，未执行 API 可用性检查：", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    errors = check_catalog_availability(catalog)
    if errors:
        print("API 可用性检查失败：", file=sys.stderr)
        print("\n".join(f"- {error}" for error in errors), file=sys.stderr)
        return 1
    print(f"API 可用性检查通过：{len(catalog['servers'])} 台主服务器")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
