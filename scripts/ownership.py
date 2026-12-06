#!/usr/bin/env python3
"""Enforce per-entry ownership for community catalog pull requests."""

from __future__ import annotations


def ownership_errors(base_catalog: dict, proposed_catalog: dict, author: str) -> list[str]:
    base = {item["id"]: item for item in base_catalog.get("servers", [])}
    proposed = {item["id"]: item for item in proposed_catalog.get("servers", [])}
    normalized_author = author.casefold()
    errors = []

    for identifier, item in proposed.items():
        previous = base.get(identifier)
        if previous is None:
            if item.get("owner", "").casefold() != normalized_author:
                errors.append(f"servers[{identifier}] must set owner to the PR author's GitHub username ({author})")
            continue
        if item == previous:
            continue
        previous_owner = previous.get("owner", "")
        if previous_owner.casefold() != normalized_author:
            errors.append(f"servers[{identifier}] is owned by {previous_owner}; only that account can modify it")
        elif item.get("owner", "").casefold() != previous_owner.casefold():
            errors.append(f"servers[{identifier}].owner cannot be changed in an automatic catalog PR")

    for identifier, previous in base.items():
        if identifier not in proposed and previous.get("owner", "").casefold() != normalized_author:
            errors.append(f"servers[{identifier}] is owned by {previous.get('owner', '')}; only that account can remove it")
    return errors
