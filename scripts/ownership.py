#!/usr/bin/env python3
"""Enforce per-entry ownership for community catalog pull requests."""

from __future__ import annotations


def ownership_errors(
    base_catalog: dict,
    proposed_catalog: dict,
    author: str,
    is_maintainer: bool = False,
    organization_owner: str = "BilibiliSponsorBlock",
) -> list[str]:
    base = {item["url"]: item for item in base_catalog.get("servers", [])}
    proposed = {item["url"]: item for item in proposed_catalog.get("servers", [])}
    normalized_author = author.casefold()
    normalized_org = organization_owner.casefold()
    errors = []

    for url, item in proposed.items():
        previous = base.get(url)
        item_owner = item.get("owner", "").casefold()
        if previous is None:
            if item_owner == normalized_org:
                if not is_maintainer:
                    errors.append(f"servers[{url}] may use owner {organization_owner} only in a maintainer PR")
            elif item_owner != normalized_author and not is_maintainer:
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

    for url, previous in base.items():
        if url in proposed:
            continue
        previous_owner = previous.get("owner", "").casefold()
        if previous_owner == normalized_org and not is_maintainer:
            errors.append(f"servers[{url}] is owned by {organization_owner}; only repository maintainers can remove it")
        elif previous_owner != normalized_author and not is_maintainer:
            errors.append(f"servers[{url}] is owned by {previous.get('owner', '')}; only that account or a repository maintainer can remove it")
    return errors
