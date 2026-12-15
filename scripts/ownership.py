#!/usr/bin/env python3
"""Enforce per-entry ownership for community catalog pull requests."""

from __future__ import annotations

import sys
from pathlib import Path

_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from catalog import canonical_url


def ownership_errors(
    base_catalog: dict,
    proposed_catalog: dict,
    author: str,
    is_maintainer: bool = False,
    organization_owner: str = "BilibiliSponsorBlock",
) -> list[str]:
    base = {canonical_url(item["url"]): item for item in base_catalog.get("servers", [])}
    proposed = {canonical_url(item["url"]): item for item in proposed_catalog.get("servers", [])}
    normalized_author = author.casefold()
    normalized_org = organization_owner.casefold()
    errors = []

    for key, item in proposed.items():
        url = item["url"]
        previous = base.get(key)
        item_owner = item.get("owner", "").casefold()
        if previous is None:
            if item_owner == normalized_org:
                if not is_maintainer:
                    errors.append(f"servers[{url}] may use owner {organization_owner} only in a maintainer PR")
            elif item_owner != normalized_author:
                errors.append(f"servers[{url}] must set owner to the PR author's GitHub username ({author})")
            continue
        if item == previous:
            continue
        previous_owner = previous.get("owner", "").casefold()
        if previous_owner == normalized_org:
            if not is_maintainer:
                errors.append(f"servers[{url}] is owned by {organization_owner}; only repository maintainers can modify it")
        elif previous_owner != normalized_author and not is_maintainer:
            errors.append(f"servers[{url}] is owned by {previous.get('owner', '')}; only that account or a repository maintainer can modify it")
        if item_owner != previous_owner and not is_maintainer:
            errors.append(f"servers[{url}].owner cannot be changed by this PR")

    for key, previous in base.items():
        if key in proposed:
            continue
        url = previous["url"]
        previous_owner = previous.get("owner", "").casefold()
        if previous_owner == normalized_org and not is_maintainer:
            errors.append(f"servers[{url}] is owned by {organization_owner}; only repository maintainers can remove it")
        elif previous_owner != normalized_author and not is_maintainer:
            errors.append(f"servers[{url}] is owned by {previous.get('owner', '')}; only that account or a repository maintainer can remove it")
    return errors
