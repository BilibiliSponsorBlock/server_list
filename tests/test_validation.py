#!/usr/bin/env python3
"""Unit tests for catalog validation, capability checks, consistency checks, and auto-merge gating."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = ROOT / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

from availability import evaluate_capabilities
from catalog import read_catalog, validate
from check_availability import _check_single_server, _normalize_url
from consistency import SYNC_GRACE_MS, compare_candidate_with_reference
from ownership import ownership_errors
from validate_pr import auto_merge_blockers


def _seg(
    uuid: str,
    video_id: str = "BV1xx411c7mD",
    cid: str = "1001",
    category: str = "sponsor",
    action_type: str = "skip",
    start: float = 10.0,
    end: float = 25.0,
) -> dict:
    return {
        "videoID": video_id,
        "cid": cid,
        "UUID": uuid,
        "category": category,
        "actionType": action_type,
        "startTime": start,
        "endTime": end,
    }


class CatalogTest(unittest.TestCase):
    def test_current_catalog_is_valid_and_excludes_wuyuan(self) -> None:
        catalog = read_catalog()
        self.assertEqual(validate(catalog), [])
        by_url = {item["url"]: item for item in catalog["servers"]}
        self.assertNotIn("https://bsb.wuyuan.dev", by_url)
        self.assertIn("https://bsb.rhinelab.top", by_url)
        self.assertEqual(by_url["https://bsb.prts.cc"]["ipStack"], "All")
        nkbe = by_url["https://bsb.nkbe.top"]
        self.assertEqual(nkbe["region"], "TW")
        self.assertEqual(nkbe["ipStack"], "IPv6")
        self.assertEqual(nkbe["provider"]["url"], "https://www.nkbe.top")


class CapabilitiesTest(unittest.TestCase):
    def test_healthy_mirror_policies_pass(self) -> None:
        for policy in ("upstream-proxy", "local-survival", "disabled"):
            ok, _ = evaluate_capabilities(
                {
                    "role": "mirror",
                    "writePolicy": policy,
                    "dataSource": "mirror",
                    "upstreamConfigured": True,
                },
                role="mirror",
                owner="community-user",
            )
            self.assertTrue(ok, policy)

    def test_primary_or_authoritative_or_local_rejected_for_mirror(self) -> None:
        cases = [
            {"role": "primary", "writePolicy": "upstream-proxy", "dataSource": "mirror"},
            {"role": "mirror", "writePolicy": "upstream-proxy", "dataSource": "authoritative"},
            {"role": "mirror", "writePolicy": "local", "dataSource": "mirror"},
            {"role": "mirror", "writePolicy": "upstream-proxy", "dataSource": "mirror", "upstreamConfigured": False},
        ]
        for payload in cases:
            ok, _ = evaluate_capabilities(payload, role="mirror", owner="community-user")
            self.assertFalse(ok, payload)

    def test_non_org_owner_cannot_pass_primary_capabilities(self) -> None:
        ok, _ = evaluate_capabilities(
            {"role": "primary", "writePolicy": "local", "dataSource": "authoritative"},
            role="primary",
            owner="community-user",
        )
        self.assertFalse(ok)

    def test_official_primary_passes(self) -> None:
        ok, _ = evaluate_capabilities(
            {"role": "primary", "writePolicy": "local", "dataSource": "authoritative"},
            role="primary",
            owner="BilibiliSponsorBlock",
        )
        self.assertTrue(ok)

    def test_transparent_reverse_proxy_matching_reference_passes(self) -> None:
        official = {
            "apiVersion": 1,
            "role": "primary",
            "readOnly": False,
            "writePolicy": "local",
            "dataSource": "authoritative",
            "cidReplacement": {"reporting": False, "endpoint": "/api/cidReplacement"},
        }
        ok, msg = evaluate_capabilities(
            dict(official),
            role="mirror",
            owner="community-user",
            reference_capabilities=official,
        )
        self.assertTrue(ok)
        self.assertIn("transparent reverse proxy", msg)

    def test_independent_primary_differing_from_reference_rejected(self) -> None:
        official = {
            "apiVersion": 1,
            "role": "primary",
            "readOnly": False,
            "writePolicy": "local",
            "dataSource": "authoritative",
            "cidReplacement": {"reporting": False, "endpoint": "/api/cidReplacement"},
        }
        independent = {
            "apiVersion": 1,
            "role": "primary",
            "readOnly": False,
            "writePolicy": "local",
            "dataSource": "authoritative",
            "cidReplacement": {"reporting": True, "endpoint": "/api/cidReplacement"},
            "heartbeat": {"ageSeconds": 4},
        }
        ok, _ = evaluate_capabilities(
            independent,
            role="mirror",
            owner="community-user",
            reference_capabilities=official,
        )
        self.assertFalse(ok)


class ConsistencyComparisonTest(unittest.TestCase):
    def setUp(self) -> None:
        self.now_ms = 1_800_000_000_000

    def test_exact_match_passes(self) -> None:
        ref = {"1234": {"u1": _seg("u1"), "u2": _seg("u2", start=30.0, end=45.0)}}
        cand = {"1234": {"u1": _seg("u1"), "u2": _seg("u2", start=30.0, end=45.0)}}
        ok, _ = compare_candidate_with_reference(cand, ref, lambda _uuids: {}, now_ms=self.now_ms)
        self.assertTrue(ok)

    def test_valid_overlapping_tiebreak_passes(self) -> None:
        ref = {"1234": {"u1": _seg("u1", video_id="BV1aaa", cid="11", category="sponsor")}}
        cand = {"1234": {"u_alt": _seg("u_alt", video_id="BV1aaa", cid="11", category="sponsor", start=10.5, end=25.5)}}

        def fake_info(uuids: list[str]) -> dict[str, dict]:
            if "u_alt" in uuids:
                return {
                    "u_alt": {
                        "UUID": "u_alt",
                        "videoID": "BV1aaa",
                        "cid": "11",
                        "category": "sponsor",
                        "actionType": "skip",
                        "startTime": 10.5,
                        "endTime": 25.5,
                        "shadowHidden": 0,
                        "hidden": 0,
                    }
                }
            return {}

        ok, _ = compare_candidate_with_reference(cand, ref, fake_info, now_ms=self.now_ms)
        self.assertTrue(ok)

    def test_recent_missing_segment_within_grace_passes(self) -> None:
        ref = {
            "1234": {
                "u1": _seg("u1"),
                "u_new": _seg("u_new", video_id="BV1new"),
            }
        }
        cand = {"1234": {"u1": _seg("u1")}}

        def fake_info(_uuids: list[str]) -> dict[str, dict]:
            return {
                "u_new": {
                    "UUID": "u_new",
                    "timeSubmitted": self.now_ms - (SYNC_GRACE_MS // 2),
                    "hidden": 0,
                    "shadowHidden": 0,
                }
            }

        ok, _ = compare_candidate_with_reference(cand, ref, fake_info, now_ms=self.now_ms)
        self.assertTrue(ok)

    def test_fabricated_uuid_rejected_immediately(self) -> None:
        ref = {"1234": {"u1": _seg("u1")}}
        cand = {"1234": {"u1": _seg("u1"), "u_fake": _seg("u_fake", video_id="BV1fake")}}

        ok, msg = compare_candidate_with_reference(cand, ref, lambda _uuids: {}, now_ms=self.now_ms)
        self.assertFalse(ok)
        self.assertIn("unverified segment UUID u_fake", msg)

    def test_tampered_timestamp_rejected(self) -> None:
        ref = {"1234": {"u1": _seg("u1", start=10.0, end=20.0)}}
        cand = {"1234": {"u1": _seg("u1", start=10.0, end=99.0)}}

        ok, msg = compare_candidate_with_reference(cand, ref, lambda _uuids: {}, now_ms=self.now_ms)
        self.assertFalse(ok)
        self.assertIn("tampered segment fields", msg)

    def test_shadow_hidden_extra_segment_rejected(self) -> None:
        ref = {"1234": {"u1": _seg("u1")}}
        cand = {"1234": {"u1": _seg("u1"), "u_shadow": _seg("u_shadow", video_id="BV1sh")}}

        def fake_info(_uuids: list[str]) -> dict[str, dict]:
            return {
                "u_shadow": {
                    "UUID": "u_shadow",
                    "videoID": "BV1sh",
                    "cid": "1001",
                    "category": "sponsor",
                    "actionType": "skip",
                    "startTime": 10.0,
                    "endTime": 25.0,
                    "shadowHidden": 1,
                    "hidden": 0,
                }
            }

        ok, msg = compare_candidate_with_reference(cand, ref, fake_info, now_ms=self.now_ms)
        self.assertFalse(ok)
        self.assertIn("shadow-hidden", msg)

    def test_empty_bucket_with_mature_segments_rejected(self) -> None:
        ref = {
            "1234": {
                "u1": _seg("u1", video_id="BV1a"),
                "u2": _seg("u2", video_id="BV1b"),
                "u3": _seg("u3", video_id="BV1c"),
            }
        }
        cand = {"1234": {}}

        def fake_info(uuids: list[str]) -> dict[str, dict]:
            return {
                u: {
                    "UUID": u,
                    "timeSubmitted": self.now_ms - SYNC_GRACE_MS - 10_000,
                    "hidden": 0,
                    "shadowHidden": 0,
                }
                for u in uuids
            }

        ok, msg = compare_candidate_with_reference(cand, ref, fake_info, now_ms=self.now_ms)
        self.assertFalse(ok)
        self.assertIn("returned 0 segments", msg)

    def test_stale_dataset_below_recall_threshold_rejected(self) -> None:
        ref = {
            "1234": {f"u{i}": _seg(f"u{i}", video_id=f"BV1v{i}") for i in range(10)},
        }
        cand = {
            "1234": {f"u{i}": _seg(f"u{i}", video_id=f"BV1v{i}") for i in range(8)},
        }

        def fake_info(uuids: list[str]) -> dict[str, dict]:
            return {
                u: {
                    "UUID": u,
                    "timeSubmitted": self.now_ms - SYNC_GRACE_MS - 10_000,
                    "hidden": 0,
                    "shadowHidden": 0,
                }
                for u in uuids
            }

        ok, msg = compare_candidate_with_reference(cand, ref, fake_info, now_ms=self.now_ms)
        self.assertFalse(ok)
        self.assertIn("stale or incomplete", msg)


class AutoMergeGatingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.base_catalog = {
            "servers": [
                {"url": "https://bsb.prts.cc", "role": "primary"},
                {"url": "https://bsb.0doo.dev/", "role": "mirror"},
            ]
        }

    def test_mirror_with_cataloged_upstream_allowed(self) -> None:
        changed = [{"url": "https://mirror.example", "role": "mirror", "upstreamUrl": "https://bsb.prts.cc/"}]
        self.assertEqual(auto_merge_blockers(self.base_catalog, self.base_catalog, changed), [])

    def test_appending_mirror_at_end_allowed(self) -> None:
        new_mirror = {"url": "https://mirror.example", "role": "mirror", "upstreamUrl": "https://bsb.prts.cc"}
        proposed = {"servers": [*self.base_catalog["servers"], new_mirror]}
        self.assertEqual(auto_merge_blockers(self.base_catalog, proposed, [new_mirror]), [])

    def test_primary_role_blocked(self) -> None:
        changed = [{"url": "https://alt.example", "role": "primary", "upstreamUrl": "https://bsb.prts.cc"}]
        blockers = auto_merge_blockers(self.base_catalog, self.base_catalog, changed)
        self.assertEqual(len(blockers), 1)
        self.assertIn("role='mirror'", blockers[0])

    def test_empty_upstream_blocked(self) -> None:
        changed = [{"url": "https://mirror.example", "role": "mirror", "upstreamUrl": ""}]
        blockers = auto_merge_blockers(self.base_catalog, self.base_catalog, changed)
        self.assertEqual(len(blockers), 1)
        self.assertIn("upstreamUrl is empty", blockers[0])

    def test_uncataloged_upstream_blocked(self) -> None:
        changed = [{"url": "https://mirror.example", "role": "mirror", "upstreamUrl": "https://unknown.example"}]
        blockers = auto_merge_blockers(self.base_catalog, self.base_catalog, changed)
        self.assertEqual(len(blockers), 1)
        self.assertIn("not a known server", blockers[0])

    def test_self_referential_upstream_blocked(self) -> None:
        changed = [{"url": "https://bsb.0doo.dev", "role": "mirror", "upstreamUrl": "https://BSB.0DOO.DEV:443"}]
        proposed = {"servers": [self.base_catalog["servers"][0], changed[0]]}
        blockers = auto_merge_blockers(self.base_catalog, proposed, changed)
        self.assertTrue(any("own url" in b for b in blockers))

    def test_insert_before_primary_or_mirror_blocked(self) -> None:
        new_mirror = {"url": "https://mirror.example", "role": "mirror", "upstreamUrl": "https://bsb.prts.cc"}
        for proposed_servers in (
            [new_mirror, *self.base_catalog["servers"]],
            [self.base_catalog["servers"][0], new_mirror, self.base_catalog["servers"][1]],
        ):
            blockers = auto_merge_blockers(self.base_catalog, {"servers": proposed_servers}, [new_mirror])
            self.assertTrue(any("appended to the end" in b for b in blockers))

    def test_reordering_blocked_even_without_changed_servers(self) -> None:
        proposed = {"servers": [self.base_catalog["servers"][1], self.base_catalog["servers"][0]]}
        blockers = auto_merge_blockers(self.base_catalog, proposed, [])
        self.assertTrue(any("order changed" in b for b in blockers))

    def test_removing_primary_blocked_but_removing_mirror_allowed(self) -> None:
        without_primary = {"servers": [self.base_catalog["servers"][1]]}
        blockers = auto_merge_blockers(self.base_catalog, without_primary, [])
        self.assertTrue(any("removing a primary" in b for b in blockers))

        without_mirror = {"servers": [self.base_catalog["servers"][0]]}
        self.assertEqual(auto_merge_blockers(self.base_catalog, without_mirror, []), [])


class CatalogValidationRulesTest(unittest.TestCase):
    def _catalog(self, servers: list[dict]) -> dict:
        return {
            "$schema": "https://raw.githubusercontent.com/BilibiliSponsorBlock/server_list/main/schema/server-list.schema.json",
            "schemaVersion": 4,
            "updatedAt": "2026-12-15",
            "servers": servers,
        }

    def _entry(self, url: str, owner: str = "alice", role: str = "mirror", upstream: str = "https://bsb.prts.cc") -> dict:
        return {
            "owner": owner,
            "url": url,
            "upstreamUrl": upstream,
            "role": role,
            "region": "",
            "mode": "",
            "provider": {"name": "", "url": ""},
        }

    def test_rejects_trailing_slash_in_url_and_upstream(self) -> None:
        errors = validate(self._catalog([self._entry("https://mirror.example/", upstream="https://bsb.prts.cc/")]))
        self.assertTrue(any("servers[0].url:" in e and "trailing slash" in e for e in errors))
        self.assertTrue(any("servers[0].upstreamUrl:" in e and "trailing slash" in e for e in errors))

    def test_rejects_canonical_duplicates(self) -> None:
        base = self._entry("https://bsb.prts.cc", owner="BilibiliSponsorBlock", role="primary", upstream="")
        for dup_url in ("https://BSB.PRTS.CC", "https://bsb.prts.cc:443", "https://bsb.prts.cc/"):
            errors = validate(self._catalog([base, self._entry(dup_url)]))
            self.assertTrue(any("duplicates" in e for e in errors), dup_url)

    def test_rejects_non_org_primary_and_self_referential_mirror(self) -> None:
        errors = validate(
            self._catalog([
                self._entry("https://alt.example", owner="alice", role="primary", upstream=""),
                self._entry("https://m.example", owner="alice", role="mirror", upstream="https://M.EXAMPLE:443"),
            ])
        )
        self.assertTrue(any("restricted to BilibiliSponsorBlock" in e for e in errors))
        self.assertTrue(any("own url" in e for e in errors))


class OwnershipTest(unittest.TestCase):
    def _entry(self, url: str, owner: str, role: str = "mirror") -> dict:
        return {"owner": owner, "url": url, "upstreamUrl": "", "role": role, "region": "", "mode": "", "provider": {"name": "", "url": ""}}

    def test_rejects_variant_hijack_and_allows_owner_trailing_slash_cleanup(self) -> None:
        base = {
            "servers": [
                self._entry("https://bsb.prts.cc", "BilibiliSponsorBlock", "primary"),
                self._entry("https://bsb.0doo.dev/", "ekishion"),
            ]
        }
        for variant in ("https://bsb.prts.cc/", "https://BSB.PRTS.CC"):
            proposed = {"servers": [*base["servers"], self._entry(variant, "attacker")]}
            errors = ownership_errors(base, proposed, "attacker", False, "BilibiliSponsorBlock")
            self.assertTrue(errors, variant)

        cleaned = {
            "servers": [
                base["servers"][0],
                self._entry("https://bsb.0doo.dev", "ekishion"),
            ]
        }
        self.assertEqual(ownership_errors(base, cleaned, "ekishion", False, "BilibiliSponsorBlock"), [])


class PatrolSkipUrlTest(unittest.TestCase):
    def test_skip_url_normalizes_trailing_slash_and_skips_probe(self) -> None:
        from unittest.mock import patch

        skip_urls = {_normalize_url("https://bsb.konfan.cn")}
        with patch("check_availability.probe_ready") as mock_ready:
            for candidate_url in ("https://bsb.konfan.cn", "https://bsb.konfan.cn/"):
                res = _check_single_server(
                    {"url": candidate_url, "role": "mirror", "owner": "Summer-Tail"},
                    ref_upstream=None,
                    ref_buckets=None,
                    reference_capabilities=None,
                    allow_ipv6_skip=True,
                    skip_urls=skip_urls,
                )
                self.assertEqual(res["status"], "SKIP")
                self.assertEqual(res["ready"], "skipped (--skip-url)")
            mock_ready.assert_not_called()


if __name__ == "__main__":
    unittest.main()
