#!/usr/bin/env python3
"""tests/test_regressions_v1.py — Deterministic Offline Contract & Regression Gate for driftread v2 (Rev 7).

- `TestPhase0Contracts` (27 tests): Validates all Phase-0 contract invariants in `driftlib/contracts.py`
  and instance-level validation through all 4 Draft 2020-12 JSON Schemas (`savant-findings.schema.json`,
  `checked-findings-v2.schema.json`, `manifest-v2.schema.json`, `run-meta-v2.schema.json`) using pure
  Python 3.11+ stdlib: source-coordinate Bearer + overlapping key/fragment redaction (including keys
  intersecting the retained `Bearer ` prefix), rolling >=60-second TPM launch budget rejecting every
  positive wait (`wait > 0.0`, including `nextafter(60.0, 0.0)`) and shortened/non-finite windows,
  strict Python `int` vs JSON Schema mathematical `integer` billing & telemetry checks, +120s socket
  timeout margin, `.fullmatch` wire identifier checks, unified 300-case short-quote boundary matrix +
  NFKC-expansion quote length parity, Snap 80/300K policy ceilings (including lower bounds `1` & `1,000`,
  multiline `actual_end_line` plumbing, normalized hits in `>8,000`-char lines, exact `8,000`-char core
  preservation, and floor+remainder odd splits), exhaustive 9x9x3 (`4 / 5 / 72`) checked-row truth table
  with required `section_roles`, merged representative/member consistency, and honest legacy `v1 -> v2`
  conversion bounding spans against EOF, verifying source quote provenance, preserving unknown telemetry
  as `None`, and rejecting placeholder or conflicting hashes. Rev 7 adds Astra's four Round-6 reproductions
  with positive controls (`test_round7_1a_*`, `test_round7_1b_*`, `test_round7_1c_*`, `test_round7_5_*`):
  typed merged `snap_triage`, candidate-local bounds elimination, single-ordering lines-only distance,
  and verified-occurrence selection in unnumbered Snap windows.
- `TestDriftreadV2Regressions` (7 baseline functional tests): Fails 7/7 on unmodified v1 (`87e88aa`)
  and turns green as Phase-1 tracks land.

Runs in <3.0s offline with zero network calls, zero warnings under `-Werror`, and zero third-party deps.
"""
from __future__ import annotations

import copy
import hashlib
import importlib.util
import json
import math
import os
import re
import sys
import tempfile
import types
import unittest
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else HERE


def _load_module(name: str, candidates: list[str]):
    for path in candidates:
        if os.path.exists(path):
            if sys.version_info < (3, 11) and "tomllib" not in sys.modules:
                shim = types.ModuleType("tomllib")
                shim.loads = lambda _s: {}
                sys.modules["tomllib"] = shim
            spec = importlib.util.spec_from_file_location(name, path)
            mod = importlib.util.module_from_spec(spec)
            assert spec and spec.loader
            sys.modules[name] = mod
            spec.loader.exec_module(mod)
            return mod
    return None


CONTRACTS = _load_module(
    "contracts",
    [
        os.path.join(ROOT, "driftlib", "contracts.py"),
        os.path.join(HERE, "contracts.py"),
    ],
)

DRIFTREAD = _load_module(
    "driftread",
    [
        os.path.join(ROOT, "driftread.py"),
        os.path.join(HERE, "driftread.py"),
    ],
)


def _json_equals(a: Any, b: Any) -> bool:
    if isinstance(a, bool) or isinstance(b, bool):
        return type(a) is type(b) and a == b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return a == b
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_json_equals(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return set(a.keys()) == set(b.keys()) and all(_json_equals(a[k], b[k]) for k in a)
    return type(a) is type(b) and a == b


def _matches_json_type(val: Any, tname: str, *, strict_python_int: bool = False) -> bool:
    if tname == "null":
        return val is None
    if tname == "boolean":
        return isinstance(val, bool)
    if tname == "integer":
        if isinstance(val, bool):
            return False
        if isinstance(val, int):
            return True
        if not strict_python_int and isinstance(val, float) and math.isfinite(val) and val.is_integer():
            return True
        return False
    if tname == "number":
        return isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val)
    if tname == "string":
        return isinstance(val, str)
    if tname == "array":
        return isinstance(val, list)
    if tname == "object":
        return isinstance(val, dict)
    raise ValueError(f"Unsupported JSON Schema type: {tname!r}")


def _stdlib_schema_valid(
    schema: dict[str, Any] | bool,
    instance: Any,
    *,
    strict_python_int: bool = False,
) -> bool:
    """Zero-dependency Draft 2020-12 evaluator for all assertion keywords used in driftread v2 schemas.

    Note on integer semantics: JSON Schema Draft 2020-12 defines `integer` mathematically (so `100.0`
    satisfies `"type": "integer"` when `strict_python_int=False`), whereas `driftlib/contracts.py`
    additionally enforces `is_strict_int` (`isinstance(v, int) and not isinstance(v, bool)`).
    """
    if isinstance(schema, bool):
        return schema
    if "type" in schema:
        t = schema["type"]
        allowed = [t] if isinstance(t, str) else list(t)
        if not any(_matches_json_type(instance, tn, strict_python_int=strict_python_int) for tn in allowed):
            return False
    if "const" in schema and not _json_equals(instance, schema["const"]):
        return False
    if "enum" in schema and not any(_json_equals(instance, opt) for opt in schema["enum"]):
        return False

    if isinstance(instance, str):
        if "minLength" in schema and len(instance) < schema["minLength"]:
            return False
        if "maxLength" in schema and len(instance) > schema["maxLength"]:
            return False
        if "pattern" in schema:
            pat = schema["pattern"]
            if pat.startswith("^") and pat.endswith("$"):
                if re.search(r"\A" + pat[1:-1] + r"\Z", instance) is None:
                    return False
            elif re.search(pat, instance) is None:
                return False

    if isinstance(instance, (int, float)) and not isinstance(instance, bool):
        if "minimum" in schema and instance < schema["minimum"]:
            return False
        if "maximum" in schema and instance > schema["maximum"]:
            return False

    if isinstance(instance, list):
        if "minItems" in schema and len(instance) < schema["minItems"]:
            return False
        if "maxItems" in schema and len(instance) > schema["maxItems"]:
            return False
        if "items" in schema and not all(
            _stdlib_schema_valid(schema["items"], el, strict_python_int=strict_python_int) for el in instance
        ):
            return False
        if "contains" in schema and not any(
            _stdlib_schema_valid(schema["contains"], el, strict_python_int=strict_python_int) for el in instance
        ):
            return False

    if isinstance(instance, dict):
        if "required" in schema and any(rk not in instance for rk in schema["required"]):
            return False
        props = schema.get("properties", {})
        for pk, pv in instance.items():
            if pk in props:
                if not _stdlib_schema_valid(props[pk], pv, strict_python_int=strict_python_int):
                    return False
            elif "additionalProperties" in schema:
                ap = schema["additionalProperties"]
                if ap is False or (
                    isinstance(ap, dict) and not _stdlib_schema_valid(ap, pv, strict_python_int=strict_python_int)
                ):
                    return False

    if "allOf" in schema and not all(
        _stdlib_schema_valid(sub, instance, strict_python_int=strict_python_int) for sub in schema["allOf"]
    ):
        return False
    if "anyOf" in schema and not any(
        _stdlib_schema_valid(sub, instance, strict_python_int=strict_python_int) for sub in schema["anyOf"]
    ):
        return False
    if "oneOf" in schema and sum(
        1 for sub in schema["oneOf"] if _stdlib_schema_valid(sub, instance, strict_python_int=strict_python_int)
    ) != 1:
        return False
    if "not" in schema and _stdlib_schema_valid(schema["not"], instance, strict_python_int=strict_python_int):
        return False
    if "if" in schema:
        if _stdlib_schema_valid(schema["if"], instance, strict_python_int=strict_python_int):
            if "then" in schema and not _stdlib_schema_valid(
                schema["then"], instance, strict_python_int=strict_python_int
            ):
                return False
        elif "else" in schema and not _stdlib_schema_valid(
            schema["else"], instance, strict_python_int=strict_python_int
        ):
            return False
    return True


class TestPhase0Contracts(unittest.TestCase):
    """Contract-level tests that MUST pass 100% under `python3 -Werror -B` from Phase 0 onward."""

    def test_reg12_secret_redaction_before_slicing(self):
        """BUG-08: API key & Bearer tokens straddling 500/2000 boundaries must match exact output."""
        self.assertIsNotNone(CONTRACTS, "contracts.py must be present")
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)
        for limit in (500, 2000):
            for start in range(limit - 99, limit + 1):
                raw_k = ("X" * start) + fake_key + ("Y" * 200)
                exp_k = (("X" * start) + "<redacted-key>" + ("Y" * 200))[:limit]
                self.assertEqual(CONTRACTS.redact_secrets(raw_k, api_key=fake_key, max_len=limit), exp_k)
                raw_b = ("X" * start) + "Bearer " + fake_key + ("Y" * 200)
                exp_b = (("X" * start) + "Bearer <redacted-token>")[:limit]
                self.assertEqual(CONTRACTS.redact_secrets(raw_b, api_key=fake_key, max_len=limit), exp_b)
        self.assertEqual(
            CONTRACTS.redact_secrets(("X" * 480) + fake_key + ("Y" * 200), api_key=fake_key, max_len=500)[-20:],
            "<redacted-key>YYYYYY",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets(("X" * 1980) + fake_key + ("Y" * 200), api_key=fake_key, max_len=2000)[-20:],
            "<redacted-key>YYYYYY",
        )

    def test_reg12_bearer_header_redaction(self):
        """BUG-08: Echoed Authorization: Bearer tokens must be scrubbed completely regardless of case/tabs."""
        raw = "Upstream debug dump: Authorization: bEaReR\tsk-subq-99112233445566778899._-~+/== failed"
        scrubbed = CONTRACTS.redact_secrets(raw, api_key="other_key_value_123456", max_len=500)
        self.assertEqual(scrubbed, "Upstream debug dump: Authorization: bEaReR\t<redacted-token> failed")

    def test_reg12_bearer_overlap_and_partial_key_echoes(self):
        """Astra Round 3 & Round 4 #3: Source-coordinate interval union covers Bearer-prefix intersections."""
        # Astra Round-2 exact-output counterexamples (standalone and Bearer-prefixed)
        self.assertEqual(
            CONTRACTS.redact_key_fragments("ABCDEFGHIJKLMNO", "ABCDEFGH0HIJKLMNO"),
            "<redacted-key-fragment>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("ABCDEFGHIJKLMNO", api_key="ABCDEFGH0HIJKLMNO"),
            "<redacted-key-fragment>",
        )
        self.assertEqual(
            CONTRACTS.redact_key_fragments("ABCD" * 4, "ABCD" * 3),
            "<redacted-key>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("ABCD" * 4, api_key="ABCD" * 3),
            "<redacted-key>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("Bearer ABCDEFGHIJKLMNO", api_key="ABCDEFGH0HIJKLMNO"),
            "Bearer <redacted-token>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("Bearer " + ("ABCD" * 4), api_key="ABCD" * 3),
            "Bearer <redacted-token>",
        )
        # Astra Round-3 exact-output counterexamples: configured keys/fragments intersecting 'Bearer ' prefix!
        self.assertEqual(
            CONTRACTS.redact_secrets("test ABCDEBearer ok", api_key="ABCDEBearer"),
            "test <redacted-key> <redacted-token>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("test ABCDEBearer ok", api_key="ABCDEBearerZZZZ"),
            "test <redacted-key-fragment> <redacted-token>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("Authorization: Bearer secret123", api_key="Bearer secret123"),
            "Authorization: <redacted-key>",
        )
        # Synthetic key containing marker words must NEVER corrupt emitted '<redacted-token>' markers
        self.assertEqual(
            CONTRACTS.redact_secrets("Authorization: Bearer tok123", api_key="my-redacted-token-secret"),
            "Authorization: Bearer <redacted-token>",
        )
        self.assertEqual(
            CONTRACTS.redact_secrets("Authorization: Bearer tok123", api_key="Bearer <redacted-token>"),
            "Authorization: Bearer <redacted-token>",
        )
        # All 861 isolated & Bearer-embedded slices of length 8..48 + 7-char survival
        key = "ZXCVBNMASDFG" + ("7890" * 9)
        self.assertEqual(CONTRACTS.redact_secrets(f"pre {key[:7]} post", api_key=key), f"pre {key[:7]} post")
        for length in range(8, len(key) + 1):
            expected_marker = "<redacted-key>" if length == len(key) else "<redacted-key-fragment>"
            for idx in range(len(key) - length + 1):
                frag = key[idx : idx + length]
                self.assertEqual(CONTRACTS.redact_secrets(f"pre {frag} post", api_key=key), f"pre {expected_marker} post")
                self.assertEqual(
                    CONTRACTS.redact_secrets(f"Bearer X{frag}TAILSECRET ok", api_key=key),
                    "Bearer <redacted-token> ok",
                )

    def test_reg21_5m_concurrent_input_scheduler(self):
        """BUG-17: Valid corpora compute safe concurrent worker count under 94% of 5M pool."""
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(3_619_049), 1)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(2_600_000), 1)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(2_350_000), 2)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(2_350_001), 1)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(1_535_558), 3)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(470_000), 10)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(470_001), 9)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(100_000), 10)

    def test_reg21_impossible_prompt_sizes_rejected_and_tpm_spaced(self):
        """Astra P0-A #2 & Round 3 #2: Reject impossible & >TPM single requests; keep positive spacing at 1 token."""
        for bad in (-100, -1, 0, True, False, 1.0, "8", 4_000_001, 4_700_000, 4_700_001, 5_000_000, 10_000_000):
            with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                CONTRACTS.max_safe_concurrent_runs(bad)
            with self.assertRaises(ValueError, msg=f"Spacing should reject {bad!r}"):
                CONTRACTS.min_launch_spacing_seconds(bad)
        for oversize_tpm in (940_001, 1_000_001):
            with self.assertRaises(ValueError):
                CONTRACTS.min_launch_spacing_seconds(oversize_tpm, tpm_input_limit=1_000_000)
        self.assertGreater(CONTRACTS.min_launch_spacing_seconds(1), 0.0)
        self.assertAlmostEqual(CONTRACTS.min_launch_spacing_seconds(3_619_049), 46.201, places=3)
        self.assertAlmostEqual(CONTRACTS.min_launch_spacing_seconds(1_535_558), 19.603, places=3)

    def test_reg21_rolling_tpm_launch_budget_fast_completion_retries_and_exact_expiry(self):
        """Astra Round 4 #2: Reject shortened/NaN windows and ANY positive wait right up to math.nextafter(60, 0)."""
        # Reject shortened (<60s), non-positive, boolean, NaN, and Inf windows
        for bad_window in (30.0, 59.999999, 0.0, -60.0, float("nan"), float("inf"), float("-inf"), True, False):
            with self.assertRaises(ValueError, msg=f"Should reject tpm_window_sec={bad_window!r}"):
                CONTRACTS.SavantLaunchBudget(tpm_window_sec=bad_window)

        # 3-worker NIKOS case (1,535,558 tokens): launches at 0, 19.603, 39.206; worker 1 finishes at 45s.
        budget = CONTRACTS.SavantLaunchBudget()
        t1 = budget.record_launch(1_535_558, now=0.0)
        t2 = budget.record_launch(1_535_558, now=19.603)
        t3 = budget.record_launch(1_535_558, now=39.206)
        self.assertIsNone(budget.seconds_until_launch_allowed(1_535_558, now=40.0))
        budget.record_completion(t1)
        for sub_expiry in (58.809, 59.9999999995, math.nextafter(60.0, 0.0)):
            w = budget.seconds_until_launch_allowed(1_535_558, now=sub_expiry)
            self.assertIsNotNone(w)
            self.assertGreater(w, 0.0)
            with self.assertRaises(ValueError):
                budget.record_launch(1_535_558, now=sub_expiry)
        self.assertEqual(budget.seconds_until_launch_allowed(1_535_558, now=60.0), 0.0)
        t4 = budget.record_launch(1_535_558, now=60.0)
        self.assertLessEqual(budget.tokens_used_in_window(60.0), 4_700_000)
        for tk in (t2, t3, t4):
            budget.record_completion(tk)

        # 1-worker 2.6M early completion / HTTP retry: rejected at 33.192s, 59.9999999995s, and nextafter(60.0, 0.0);
        # accepted ONLY at >= 60.0s so tokens_used_in_window NEVER reaches 5,200,000!
        b_single = CONTRACTS.SavantLaunchBudget()
        tk1 = b_single.record_launch(2_600_000, now=0.0)
        b_single.record_completion(tk1)
        for early_ts in (33.192, 59.999999998, 59.9999999995, math.nextafter(60.0, 0.0)):
            wait_rem = b_single.seconds_until_launch_allowed(2_600_000, now=early_ts)
            self.assertIsNotNone(wait_rem)
            self.assertGreater(wait_rem, 0.0)
            with self.assertRaises(ValueError, msg=f"Must reject positive wait at now={early_ts!r}"):
                b_single.record_launch(2_600_000, now=early_ts)
            self.assertEqual(b_single.tokens_used_in_window(early_ts), 2_600_000)
        self.assertEqual(b_single.seconds_until_launch_allowed(2_600_000, now=60.0), 0.0)
        b_single.record_launch(2_600_000, now=60.0)
        self.assertEqual(b_single.tokens_used_in_window(60.0), 2_600_000)

        b_small = CONTRACTS.SavantLaunchBudget(tpm_input_limit=1_000_000)
        with self.assertRaises(ValueError):
            b_small.seconds_until_launch_allowed(1_000_001, now=0.0)

    def test_savant_cached_vs_uncached_cost_accounting(self):
        """Verify USD cost estimate, 90% cache discount, and strict Python int enforcement vs JSON Schema floats."""
        usage = {
            "prompt_tokens": 1_535_558,
            "completion_tokens": 64_338,
            "prompt_tokens_details": {"cached_tokens": 1_535_488},
            "completion_tokens_details": {"reasoning_tokens": 63_167},
        }
        cost = CONTRACTS.compute_savant_cost_usd(usage)
        self.assertIsNotNone(cost)
        self.assertAlmostEqual(cost["cached_input"], 0.015355, places=6)
        self.assertAlmostEqual(cost["uncached_input"], 0.000007, places=6)
        self.assertAlmostEqual(cost["output"], 0.032169, places=6)
        self.assertAlmostEqual(cost["total"], 0.047531, places=6)
        self.assertAlmostEqual(cost["cache_savings"], 0.138194, places=6)
        self.assertIsNone(CONTRACTS.compute_savant_cost_usd(None))
        self.assertIsNone(CONTRACTS.compute_savant_cost_usd({}))
        for bad_usage in (
            {"prompt_tokens": -100},
            {"prompt_tokens": "bad"},
            {"prompt_tokens": True},
            {"prompt_tokens": 100.0},
            {"prompt_tokens": 100, "total_tokens": 100.0},
            {"prompt_tokens": 100, "completion_tokens": -1},
            {"prompt_tokens": 100, "completion_tokens": None},
            {"prompt_tokens": 100, "total_tokens": -1},
            {"prompt_tokens": 100, "completion_tokens_details": {"reasoning_tokens": True}},
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad_usage!r}"):
                CONTRACTS.compute_savant_cost_usd(bad_usage)

    def test_savant_json_schema_strict_requirements(self):
        """SubQ Structured Outputs require root type=object, additionalProperties=False, all required."""
        rf = CONTRACTS.SAVANT_RESPONSE_FORMAT
        self.assertEqual(rf["type"], "json_schema")
        js = rf["json_schema"]
        self.assertTrue(js["strict"])
        root = js["schema"]
        self.assertEqual(root["type"], "object")
        self.assertFalse(root["additionalProperties"])
        self.assertEqual(root["required"], ["findings"])
        item = root["properties"]["findings"]["items"]
        self.assertFalse(item["additionalProperties"])
        self.assertEqual(set(item["required"]), set(item["properties"].keys()))
        self.assertNotIn("minLength", item["properties"]["target_quote"])

    def test_socket_timeout_exceeds_server_30min_cap_by_full_120s(self):
        """Astra P0-A #3: Socket read timeout must exceed SubQ's 1800s cap by at least 120s (>=1920s)."""
        self.assertGreaterEqual(
            CONTRACTS.SAVANT_SOCKET_READ_TIMEOUT_SEC,
            CONTRACTS.SAVANT_SERVER_WALL_CAP_SEC + 120,
        )

    def test_savant_request_builder_and_retry_contract(self):
        """Astra Round 3 #4: Request builder rejects trailing-newline/zero hashes; retry enforces zero-only committed chars."""
        sha_p = "a" * 64
        sha_c = "b" * 64
        req = CONTRACTS.build_savant_chat_request(
            "PREFIX", "TASK", prefix_sha256=sha_p, corpus_sha256=sha_c, effort="low", max_tokens=200_000
        )
        self.assertNotIn("temperature", req)
        self.assertEqual(req["prompt_cache_key"], "driftread-" + ("a" * 24))
        self.assertEqual(len(req["messages"]), 2)
        self.assertEqual(req["max_tokens"], 200_000)
        self.assertIn("response_format", req)
        req_unstruct = CONTRACTS.build_savant_chat_request(
            "PREFIX", "TASK", prefix_sha256=sha_p, corpus_sha256=sha_c, structured_output=False
        )
        self.assertNotIn("response_format", req_unstruct)
        with self.assertRaises(ValueError):
            CONTRACTS.make_prompt_cache_key(("a" * 64) + "\n")
        with self.assertRaises(ValueError):
            CONTRACTS.make_prompt_cache_key("0" * 64)
        with self.assertRaises(ValueError):
            CONTRACTS.build_savant_chat_request("P", "T", prefix_sha256=sha_p, corpus_sha256=sha_c + "\n")

        self.assertTrue(CONTRACTS.should_retry_savant_http(429, 0, 0))
        self.assertTrue(CONTRACTS.should_retry_savant_http(529, 0, 3))
        self.assertFalse(CONTRACTS.should_retry_savant_http(429, 0, 4))
        self.assertFalse(CONTRACTS.should_retry_savant_http(429, 1, 0))
        self.assertFalse(CONTRACTS.should_retry_savant_http(429, -1, 0))
        self.assertFalse(CONTRACTS.should_retry_savant_http(400, 0, 0))
        self.assertAlmostEqual(CONTRACTS.compute_retry_delay_sec(0, jitter=1.0), 9.0)
        self.assertAlmostEqual(CONTRACTS.compute_retry_delay_sec(5, jitter=2.0), 90.0)

    def test_unified_short_quote_and_locate_result_contract(self):
        """Astra P0-A #7: 300-case short-quote boundary matrix, 3-tier normalize_quote, and Mapping LocateResult."""
        self.assertEqual(CONTRACTS.normalize_quote("   ***   ", "loose"), "")
        self.assertEqual(CONTRACTS.normalize_quote("abcde\u2026", "loose"), "abcde...")
        self.assertEqual(len(CONTRACTS.normalize_quote("abcde\u2026", "loose")), 8)
        self.assertEqual(CONTRACTS.strip_echoed_line_prefix("  36: Only values"), "Only values")
        self.assertEqual(
            CONTRACTS.normalize_quote("See :ref:`constant expressions <valid-constant>` and [ranges](06.md).", "markup"),
            "See constant expressions and ranges.",
        )

        lengths = (0, 7, 8, 9, 10, 11, 12, 19, 20, 46)
        cited_cases = (None, 100, 99, 101, 102, 103, 104, 110, 150, 151)
        hit_sets = ([], [(100, 100)], [(100, 100), (300, 300)])
        for L in lengths:
            for cited in cited_cases:
                for hits in hit_sets:
                    loc = CONTRACTS.classify_quote_match(L, cited, hits, "DOCUMENTATION/README.md")
                    self.assertEqual(dict(loc), loc.to_dict())
                    self.assertEqual(loc["file"], "DOCUMENTATION/README.md")
                    if L < 8:
                        self.assertEqual(loc.status, "too short")
                    elif not hits:
                        self.assertEqual(loc.status, "not found")
                    elif L < 12:
                        if cited is None:
                            self.assertEqual(loc.status, "bad line")
                        elif abs(cited - 100) <= 1:
                            self.assertEqual(loc.status, "exact")
                            self.assertEqual(loc.how, "short-exact")
                        else:
                            self.assertEqual(loc.status, "too short")
                    elif cited is None:
                        exp = "relocated" if (L >= 20 and len(hits) == 1) else "bad line"
                        self.assertEqual(loc.status, exp)
                    else:
                        off = abs(cited - 100)
                        if off <= 3:
                            self.assertEqual(loc.status, "exact")
                        elif off <= 50:
                            self.assertEqual(loc.status, "near")
                        elif L >= 20 and len(hits) == 1:
                            self.assertEqual(loc.status, "relocated")
                        else:
                            self.assertEqual(loc.status, "far_ambiguous")

    def test_parse_cited_line_and_estimated_token_distance(self):
        """Astra P0-A #6 & Round 3 #4: parse_cited_line and estimate_token_distance (including 0-token fallback)."""
        self.assertEqual(CONTRACTS.parse_cited_line(103), 103)
        self.assertEqual(CONTRACTS.parse_cited_line("103-105"), 103)
        self.assertEqual(CONTRACTS.parse_cited_line("l.216"), 216)
        self.assertIsNone(CONTRACTS.parse_cited_line(0))
        self.assertIsNone(CONTRACTS.parse_cited_line(-5))
        self.assertIsNone(CONTRACTS.parse_cited_line(True))
        self.assertIsNone(CONTRACTS.parse_cited_line("none"))
        est = CONTRACTS.estimate_token_distance(3_150_000, corpus_bytes=11_386_000, prompt_tokens=3_619_049)
        self.assertEqual(est, 1_001_230)
        self.assertEqual(CONTRACTS.estimate_token_distance(3_150_000), 1_000_000)
        self.assertEqual(
            CONTRACTS.estimate_token_distance(3_150_000, corpus_bytes=11_386_000, prompt_tokens=0),
            1_000_000,
        )

    def test_snap_dual_cap_batching_and_response_parser(self):
        """Astra P0-A #5: Snap batcher enforces BOTH <=80 findings (240 questions) AND <=300K token budget."""
        def _mk(i: int, win_chars: int = 120) -> Any:
            return CONTRACTS.SnapFindingExcerpt(
                tag=f"f{i:03d}",
                finding_n=i,
                savant_claim="Claim text",
                target_file="DOC/u.md",
                target_cited_line=10,
                target_actual_line=10,
                target_quote="target quote text",
                target_window="T" * win_chars,
                authority_file="SPEC/s.md",
                authority_cited_line=20,
                authority_actual_line=20,
                authority_quote="authority quote text",
                authority_window="A" * win_chars,
            )

        self.assertEqual(CONTRACTS.build_snap_triage_batches("Empty", []), [])
        b_85 = CONTRACTS.build_snap_triage_batches("Test", [_mk(i) for i in range(1, 86)])
        self.assertEqual([len(b["state"]["findings"]) for b in b_85], [80, 5])
        self.assertEqual(len(b_85[0]["questions"]), 240)
        b_tok = CONTRACTS.build_snap_triage_batches(
            "Dense windows", [_mk(i, win_chars=8_000) for i in range(1, 12)], token_budget=25_000
        )
        self.assertGreater(len(b_tok), 2)
        for b in b_tok:
            self.assertLessEqual(CONTRACTS.estimate_snap_payload_tokens(b), 25_000)
        with self.assertRaises(ValueError):
            CONTRACTS.build_snap_triage_batches("Dup", [_mk(1), _mk(1)])

        parsed = CONTRACTS.parse_snap_triage_response(
            {
                "model": "subq-snap-1.3",
                "decisions": {
                    "f001_genuine": {"probabilities": {"true": 0.94, "false": 0.06}},
                    "f001_class": {"probabilities": {"doc_overclaim": 0.88, "wording_nit": 0.12}},
                    "f001_severity": {"probabilities": {"4: Broken": 0.75, "3: Drift": 0.25}},
                },
            },
            "f001",
        )
        self.assertEqual(parsed["classification"], "doc_overclaim")
        self.assertAlmostEqual(parsed["genuine_prob"], 0.94)
        self.assertAlmostEqual(parsed["severity_score"], 3.75)

    def test_snap_multiline_endline_normalized_evidence_exact_fit_and_odd_splits(self):
        """Astra Round 4 #5: Multiline end-lines, normalized long-line hits, exact 8000-char fit, lower bounds & odd splits."""
        # 1) Center preservation on 71-line window + top/bottom edges
        win_71 = "\n".join(f"{i}: " + ("HIT" if i == 36 else ("x" * 240)) for i in range(1, 72))
        ex_36 = CONTRACTS.SnapFindingExcerpt(
            "f001", 1, "claim", "T/a", 37, 36, "HIT", win_71, "A/b", None, 36, "HIT", win_71
        )
        state_36 = ex_36.to_state_entry()
        self.assertLessEqual(len(state_36["target_window"]), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
        self.assertIn("\n36: HIT\n", state_36["target_window"])

        win_top = "\n".join(f"{i}: " + ("TOP_HIT" if i == 1 else ("x" * 240)) for i in range(1, 72))
        self.assertTrue(CONTRACTS.trim_snap_window(win_top, actual_line=1, quote="TOP_HIT").startswith("1: TOP_HIT\n"))
        win_bot = "\n".join(f"{i}: " + ("BOT_HIT" if i == 71 else ("x" * 240)) for i in range(1, 72))
        self.assertTrue(CONTRACTS.trim_snap_window(win_bot, actual_line=71, quote="BOT_HIT").endswith("\n71: BOT_HIT"))

        # 2) Astra's two-line space-normalized match across lines 36-37 (both with explicit end-lines AND inferred!)
        w_multi = "35: " + ("x" * 5_500) + "\n36: alpha text\n37: beta text " + ("y" * 3_000) + "\n38: end"
        ex_multi_explicit = CONTRACTS.SnapFindingExcerpt(
            "f002", 2, "claim", "T/a", 36, 36, "alpha text beta text", w_multi,
            "A/b", 36, 36, "alpha text beta text", w_multi,
            target_actual_end_line=37, authority_actual_end_line=37,
        )
        b_multi = CONTRACTS.build_snap_triage_batches("Multiline", [ex_multi_explicit])
        self.assertIn("36: alpha text\n37: beta text", b_multi[0]["state"]["findings"]["f002"]["target_window"])
        self.assertIn("36: alpha text\n37: beta text", b_multi[0]["state"]["findings"]["f002"]["authority_window"])

        ex_multi_inferred = CONTRACTS.SnapFindingExcerpt(
            "f003", 3, "claim", "T/a", 36, 36, "alpha text beta text", w_multi,
            "A/b", 36, 36, "alpha text beta text", w_multi,
        )
        st_inf = ex_multi_inferred.to_state_entry()
        self.assertIn("36: alpha text\n37: beta text", st_inf["target_window"])

        # 3) Normalized hit (`resolved  evidence` / markup) after 9,000 'x's inside a >8,000-char line
        huge_norm = "36: " + ("x" * 9_000) + " resolved  evidence " + ("y" * 1_000)
        trimmed_norm = CONTRACTS.trim_snap_window(huge_norm, actual_line=36, quote="resolved evidence")
        self.assertLessEqual(len(trimmed_norm), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
        self.assertTrue(trimmed_norm.startswith("36: ..."))
        self.assertIn("resolved  evidence", trimmed_norm)

        huge_markup = "36: " + ("x" * 9_000) + " See :ref:`constant expressions <valid-constant>` now " + ("y" * 1_000)
        trimmed_markup = CONTRACTS.trim_snap_window(huge_markup, actual_line=36, quote="See constant expressions now")
        self.assertLessEqual(len(trimmed_markup), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
        self.assertIn(":ref:`constant expressions <valid-constant>`", trimmed_markup)

        # 4) Exact-fit 8,000-char resolved core with neighbors MUST NOT lose its final 'HIT!' to markers
        core_8000 = "36: " + ("z" * (8_000 - 8)) + "HIT!"
        self.assertEqual(len(core_8000), 8_000)
        w_exact = "35: above\n" + core_8000 + "\n37: below"
        trimmed_exact = CONTRACTS.trim_snap_window(w_exact, actual_line=36, actual_end_line=36, quote="HIT!")
        self.assertEqual(trimmed_exact, core_8000)
        self.assertTrue(trimmed_exact.endswith("HIT!"))

        # 5) Policy lower & upper override bounds (1..80 findings, 1000..300000 tokens; 0/81/999/300001/bool rejected)
        small_a = CONTRACTS.SnapFindingExcerpt("f010", 10, "c", "T/a", 1, 1, "q", "1: q", "A/b", 1, 1, "q", "1: q")
        small_b = CONTRACTS.SnapFindingExcerpt("f011", 11, "c", "T/a", 1, 1, "q", "1: q", "A/b", 1, 1, "q", "1: q")
        b_lb = CONTRACTS.build_snap_triage_batches(
            "LowerBounds", [small_a, small_b], max_findings_per_batch=1, token_budget=1_000
        )
        self.assertEqual([len(x["state"]["findings"]) for x in b_lb], [1, 1])
        for bad_cnt in (0, -1, 81, 85, True, False):
            with self.assertRaises(ValueError):
                CONTRACTS.build_snap_triage_batches("Demo", [small_a], max_findings_per_batch=bad_cnt)
        for bad_bgt in (999, 0, 300_001, 384_000, True, False):
            with self.assertRaises(ValueError):
                CONTRACTS.build_snap_triage_batches("Demo", [small_a], token_budget=bad_bgt)
        with self.assertRaises(ValueError):
            CONTRACTS.build_snap_questions_for_finding("f001\n")

        # 6) Single-item overflow ('error' vs 'skip') and floor+remainder bisection across sizes 0..5
        ex_oversize = CONTRACTS.SnapFindingExcerpt(
            "f012", 12, "C" * 900_001, "T/a", 1, 1, "quote", "1: quote", "A/b", 1, 1, "quote", "1: quote"
        )
        with self.assertRaises(ValueError):
            CONTRACTS.build_snap_triage_batches("Demo", [small_a, ex_oversize], on_oversize="error")
        kept = CONTRACTS.build_snap_triage_batches("Demo", [small_a, ex_oversize, small_b], on_oversize="skip")
        self.assertEqual(list(kept[0]["state"]["findings"].keys()), ["f010", "f011"])

        five = [
            CONTRACTS.SnapFindingExcerpt(f"f{20 + k:03d}", 20 + k, "c", "T/a", 1, 1, "q", "1: q", "A/b", 1, 1, "q", "1: q")
            for k in range(5)
        ]
        for sz in (0, 1):
            with self.assertRaises(ValueError):
                CONTRACTS.bisect_snap_excerpts(five[:sz])
        for sz, exp_pair in ((2, [1, 1]), (3, [1, 2]), (4, [2, 2]), (5, [2, 3])):
            left, right = CONTRACTS.bisect_snap_excerpts(five[:sz])
            self.assertEqual([len(left), len(right)], exp_pair)
            self.assertEqual([x.tag for x in left + right], [x.tag for x in five[:sz]])

    def test_separated_schemas_truth_table_and_role_diagnostics(self):
        """Astra Round 4 #1 & #4: Schema vs Python partition, NFKC length parity, role diagnostics & merged checks."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "savant-findings.schema.json")) else ROOT
        self.assertTrue(os.path.exists(os.path.join(schema_dir, "savant-findings.schema.json")))
        with open(os.path.join(schema_dir, "savant-findings.schema.json"), encoding="utf-8") as fh:
            raw_sc = json.load(fh)
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)

        def _strip_meta(d: Any) -> Any:
            if isinstance(d, dict):
                return {k: _strip_meta(v) for k, v in d.items() if k not in ("$schema", "$id", "title", "description")}
            if isinstance(d, list):
                return [_strip_meta(x) for x in d]
            return d

        self.assertEqual(_strip_meta(raw_sc), CONTRACTS.SAVANT_RAW_FINDINGS_SCHEMA)
        self.assertEqual([len(v["required"]) for v in chk_sc["items"]["oneOf"]], [26, 33, 7])
        self.assertTrue(
            _stdlib_schema_valid(
                raw_sc,
                {
                    "findings": [
                        {
                            "target_file": "T/a", "target_line": 36, "target_quote": "abcde\u2026",
                            "authority_file": "A/b", "authority_line": 10, "authority_quote": "mnopqrstuvwx",
                            "what": "short", "confidence": "high",
                        }
                    ]
                },
            )
        )
        self.assertFalse(_stdlib_schema_valid(raw_sc, []))

        roles = {"T": "target", "A": "authority", "R": "reference"}

        def _side(side: str, status: str, sec_override: str | None = None) -> dict[str, Any]:
            sec = sec_override if sec_override is not None else ("T" if side == "target" else "A")
            fn = f"{sec}/f.md"
            if status == "exact":
                return {
                    f"{side}_file": fn, f"{side}_line": 10, f"{side}_quote": "abcdefghijkl",
                    f"{side}_check": "exact", f"{side}_line_actual": 10, f"{side}_line_end_actual": 10,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status == "near":
                return {
                    f"{side}_file": fn, f"{side}_line": 20, f"{side}_quote": "abcdefghijkl",
                    f"{side}_check": "near", f"{side}_line_actual": 10, f"{side}_line_end_actual": 10,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status == "relocated":
                return {
                    f"{side}_file": fn, f"{side}_line": 200, f"{side}_quote": "abcdefghijklmnopqrst",
                    f"{side}_check": "relocated", f"{side}_line_actual": 10, f"{side}_line_end_actual": 10,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status == "far_ambiguous":
                return {
                    f"{side}_file": fn, f"{side}_line": 200, f"{side}_quote": "abcdefghijkl",
                    f"{side}_check": "far_ambiguous", f"{side}_line_actual": 10, f"{side}_line_end_actual": 10,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status == "not found":
                return {
                    f"{side}_file": fn, f"{side}_line": 10, f"{side}_quote": "abcdefghijkl",
                    f"{side}_check": "not found", f"{side}_line_actual": None, f"{side}_line_end_actual": None,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status == "too short":
                return {
                    f"{side}_file": fn, f"{side}_line": 10, f"{side}_quote": "short",
                    f"{side}_check": "too short", f"{side}_line_actual": None, f"{side}_line_end_actual": None,
                    f"{side}_file_resolved": fn, f"{side}_how": "",
                }
            if status in ("no such file", "ambiguous file"):
                return {
                    f"{side}_file": "missing.md", f"{side}_line": 10, f"{side}_quote": "abcdefghijkl",
                    f"{side}_check": status, f"{side}_line_actual": None, f"{side}_line_end_actual": None,
                    f"{side}_file_resolved": None, f"{side}_how": "",
                }
            return {
                f"{side}_file": fn, f"{side}_line": None, f"{side}_quote": "abcdefghijkl",
                f"{side}_check": "bad line", f"{side}_line_actual": None, f"{side}_line_end_actual": None,
                f"{side}_file_resolved": fn, f"{side}_how": "",
            }

        # Exhaustive 9x9x3 = 243 check: Python enforces exact role-aware 4/5/72 (and 0/0/81 when swapped)
        py_counts = {"cited": 0, "relocated": 0, "failed": 0}
        py_swapped = {"cited": 0, "relocated": 0, "failed": 0}
        swapped_roles = {"T": "authority", "A": "target", "R": "reference"}
        for ts in CONTRACTS.CHECK_STATUSES:
            for as_ in CONTRACTS.CHECK_STATUSES:
                for v in CONTRACTS.VERDICTS:
                    cand = {
                        "n": 1, **_side("target", ts), **_side("authority", as_),
                        "what": "conflict", "confidence": "high", "verdict": v,
                        "cited": (v == "cited"), "verified_quote": (v in ("cited", "relocated")),
                        "distance_bytes": 315 if v in ("cited", "relocated") else None,
                        "distance_tokens": 100 if v in ("cited", "relocated") else None,
                        "problems": [] if v == "cited" else ["role mismatch / check problem"],
                        "snap_triage": None,
                    }
                    try:
                        CONTRACTS.validate_checked_finding_v2_invariants(cand, section_roles=roles)
                        py_counts[v] += 1
                    except ValueError:
                        pass
                    try:
                        CONTRACTS.validate_checked_finding_v2_invariants(cand, section_roles=swapped_roles)
                        py_swapped[v] += 1
                    except ValueError:
                        pass
        self.assertEqual(py_counts, {"cited": 4, "relocated": 5, "failed": 72})
        self.assertEqual(py_swapped, {"cited": 0, "relocated": 0, "failed": 81})

        # NFKC expansion ('abcde…' -> 8 norm chars) + case-insensitive 'ROLE mismatch' + partial-failure role diagnostic
        valid_single = {
            "n": 1, **_side("target", "exact"), **_side("authority", "exact"),
            "what": "claim A", "confidence": "high", "verdict": "cited",
            "cited": True, "verified_quote": True, "distance_bytes": 315, "distance_tokens": 100,
            "problems": [], "snap_triage": None,
        }
        nfkc_short = {**valid_single, "target_quote": "abcde\u2026", "target_how": "short-exact"}
        self.assertTrue(_stdlib_schema_valid(chk_sc, [nfkc_short]))
        CONTRACTS.validate_checked_finding_v2_invariants(nfkc_short, section_roles=roles)

        role_upper = {
            **valid_single, **_side("target", "exact", "R"),
            "verdict": "failed", "cited": False, "verified_quote": False,
            "distance_bytes": None, "distance_tokens": None, "problems": ["ROLE mismatch"],
        }
        self.assertTrue(_stdlib_schema_valid(chk_sc, [role_upper]))
        CONTRACTS.validate_checked_finding_v2_invariants(role_upper, section_roles=roles)

        ref_plus_notfound = {
            **role_upper, **_side("authority", "not found"), "problems": ["x"],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(ref_plus_notfound, section_roles=roles)
        CONTRACTS.validate_checked_finding_v2_invariants(
            {**ref_plus_notfound, "problems": ["target ROLE mismatch; authority not found"]},
            section_roles=roles,
        )

        # Merged representative & member consistency (what, confidence, distance, failed T/z member, 499-line drift)
        m2 = {**copy.deepcopy(valid_single), "what": "claim B"}
        valid_merged = {
            **valid_single, "file": "T/f.md", "runs": ["r1", "r2"],
            "cited_in": 2, "relocated_in": 0, "verified_in": 2,
            "distinct_claims": ["claim A", "claim B"], "members": [valid_single, m2],
        }
        self.assertTrue(_stdlib_schema_valid(chk_sc, [valid_merged]))
        CONTRACTS.validate_checked_finding_v2_invariants(valid_merged, section_roles=roles)

        failed_tz_member = {
            **m2, **_side("target", "exact"), "target_file": "T/z.md", "target_file_resolved": "T/z.md",
            **_side("authority", "not found"),
            "verdict": "failed", "cited": False, "verified_quote": False,
            "distance_bytes": None, "distance_tokens": None, "problems": ["not found"],
        }
        far_line_member = {
            **m2, "target_line": 509, "target_line_actual": 509, "target_line_end_actual": 509,
        }
        for bad_merged in (
            {**valid_merged, "runs": ["r1", "r1"]},
            {**valid_merged, "distinct_claims": ["lost"]},
            {**valid_merged, "cited_in": 0},
            {**valid_merged, "what": "invented"},
            {**valid_merged, "confidence": "low"},
            {**valid_merged, "distance_bytes": 999},
            {**valid_merged, "cited_in": 1, "verified_in": 1, "members": [valid_single, failed_tz_member]},
            {**valid_merged, "members": [valid_single, far_line_member]},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.validate_checked_finding_v2_invariants(bad_merged, section_roles=roles)

    def test_honest_legacy_conversion_eof_bounds_source_provenance_and_unknown_telemetry(self):
        """Astra Round 4 #1 & #4: Legacy EOF bounds, quote text provenance, strict ints, and None unknown telemetry."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "manifest-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        with open(os.path.join(schema_dir, "manifest-v2.schema.json"), encoding="utf-8") as fh:
            man_sc = json.load(fh)
        with open(os.path.join(schema_dir, "run-meta-v2.schema.json"), encoding="utf-8") as fh:
            meta_sc = json.load(fh)

        roles = {"T": "target", "A": "authority", "R": "reference"}
        prefix_txt = (
            "##### AUTHORITY #####\n\n===== FILE: A/f.md =====\n1: mnopqrstuvwx authority rule.\n\n"
            "##### TARGET #####\n\n===== FILE: T/f.md =====\n1: abcdefghijkl target claim.\n\n##### END #####\n"
        )
        task_txt = "TASK: check drift.\n"
        c_sha = hashlib.sha256((prefix_txt + "\n" + task_txt).encode("utf-8")).hexdigest()

        man_v2 = CONTRACTS.upgrade_v1_manifest(
            {
                "title": "Demo", "corpus_sha256": c_sha,
                "sections": [
                    {"name": "A", "role": "authority", "source": "dir", "files": [{"file": "A/f.md", "lines": 1, "sha256": "a" * 64}]},
                    {"name": "T", "role": "target", "source": "dir", "files": [{"file": "T/f.md", "lines": 1, "sha256": "b" * 64}]},
                ],
            },
            prefix_text=prefix_txt,
            task_text=task_txt,
        )
        self.assertTrue(_stdlib_schema_valid(man_sc, man_v2))
        # Contradictory recorded line count (99 vs 1) or placeholder file hash ('0'*64) rejected
        with self.assertRaises(ValueError):
            CONTRACTS.upgrade_v1_manifest(
                {
                    "title": "Demo", "corpus_sha256": c_sha,
                    "sections": [
                        {"name": "A", "role": "authority", "source": "dir", "files": [{"file": "A/f.md", "lines": 99, "sha256": "a" * 64}]},
                        {"name": "T", "role": "target", "source": "dir", "files": [{"file": "T/f.md", "lines": 1, "sha256": "b" * 64}]},
                    ],
                },
                prefix_text=prefix_txt,
                task_text=task_txt,
            )

        base_v1_row = {
            "n": 1, "target_file": "T/f.md", "target_line": 1, "target_quote": "abcdefghijkl",
            "authority_file": "A/f.md", "authority_line": 1, "authority_quote": "mnopqrstuvwx",
            "what": "claim A", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/f.md", "target_how": "strict",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/f.md", "authority_how": "",
            "cited": True, "problems": [],
        }
        upg_row = CONTRACTS.upgrade_v1_finding_row(base_v1_row, section_roles=roles, corpus_text=prefix_txt)
        self.assertTrue(_stdlib_schema_valid(chk_sc, [upg_row]))

        offs = CONTRACTS.index_corpus_line_byte_offsets(prefix_txt)
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_txt)
        for bad_row, kw in (
            ({**base_v1_row, "target_line": 500, "target_line_end_actual": 500}, {"corpus_text": prefix_txt}),
            ({**base_v1_row, "target_line": 500, "target_line_end_actual": 500}, {"line_byte_offsets": offs, "corpus_lines": c_lines}),
            (base_v1_row, {"line_byte_offsets": offs}),  # offsets without source lines rejected
            ({**base_v1_row, "target_quote": "missing text"}, {"corpus_text": prefix_txt}),
            ({**base_v1_row, "target_how": "loose"}, {"corpus_text": prefix_txt}),
            ({**base_v1_row, "target_quote": 123456789012}, {"corpus_text": prefix_txt}),
            ({**base_v1_row, "cited": "false"}, {"corpus_text": prefix_txt}),
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(bad_row, section_roles=roles, **kw)

        # Stored relocation on a 2-hit duplicate quote rejected when corpus_lines is supplied
        dup_prefix = (
            "##### AUTHORITY #####\n\n===== FILE: A/f.md =====\n1: mnopqrstuvwx authority rule.\n\n"
            "##### TARGET #####\n\n===== FILE: T/f.md =====\n1: duplicate twenty char line\n2: duplicate twenty char line\n\n##### END #####\n"
        )
        dup_lines = CONTRACTS.index_corpus_file_lines(dup_prefix)
        ambig_reloc = {
            **upg_row, "target_line": None, "target_quote": "duplicate twenty char line",
            "target_check": "relocated", "verdict": "relocated", "cited": False, "problems": ["relocated"],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(ambig_reloc, section_roles=roles, corpus_lines=dup_lines)

        # Honest legacy run-meta: preserves unknown fields as None, checks conflicting/zero hashes & error types
        upg_meta = CONTRACTS.upgrade_v1_run_meta(
            {
                "model": "subq-savant-1.4", "effort": "low", "corpus_sha256": c_sha,
                "usage": {"prompt_tokens": 100, "completion_tokens": None},
            },
            corpus_sha256=c_sha,
        )
        self.assertTrue(_stdlib_schema_valid(meta_sc, upg_meta))
        self.assertIsNone(upg_meta["prompt_bytes"])
        self.assertIsNone(upg_meta["seconds"])
        self.assertIsNone(upg_meta["done_seen"])
        self.assertIsNone(upg_meta["events"])
        self.assertIsNone(upg_meta["retries"])

        # JSON Schema Draft 2020-12 mathematical integer accepts 100.0 while strict Python validator rejects 100.0
        float_int_meta = {**upg_meta, "usage": {"prompt_tokens": 100, "total_tokens": 100.0}}
        self.assertTrue(_stdlib_schema_valid(meta_sc, float_int_meta, strict_python_int=False))
        self.assertFalse(_stdlib_schema_valid(meta_sc, float_int_meta, strict_python_int=True))
        with self.assertRaises(ValueError):
            CONTRACTS.validate_run_meta_v2_invariants(float_int_meta)

        for bad_meta, arg_sha in (
            ({}, c_sha),
            ({"model": "subq-savant-1.4", "effort": "low", "corpus_sha256": "0" * 64}, None),
            ({"model": "subq-savant-1.4", "effort": "low", "corpus_sha256": "a" * 64}, "b" * 64),
            ({"model": "subq-savant-1.4", "effort": "low", "error": 17}, c_sha),
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_run_meta(bad_meta, corpus_sha256=arg_sha)

    def test_round5_redaction_seeded_exhaustive_interval_oracle(self):
        """Astra Round 4 #3 note: Deterministic 1,000-case seeded redaction check against independent oracle."""
        import random

        def _oracle_redact(raw_text: str, api_key: str, max_len: int) -> str:
            key = api_key.strip()
            tok_spans = [(m.end(1), m.end()) for m in CONTRACTS.BEARER_TOKEN_RE.finditer(raw_text)]
            key_ivs: list[tuple[int, int, bool]] = []
            if key:
                n_k = len(key)
                if n_k < 8:
                    raw_ivs = [
                        (i, i + n_k, True) for i in range(len(raw_text) - n_k + 1) if raw_text[i : i + n_k] == key
                    ]
                else:
                    raw_ivs = []
                    for i in range(len(raw_text)):
                        best = 0
                        for fl in range(8, min(n_k, len(raw_text) - i) + 1):
                            if raw_text[i : i + fl] in key:
                                best = fl
                        if best >= 8:
                            raw_ivs.append((i, i + best, best == n_k))
                for s, e, full in raw_ivs:
                    if key_ivs and s < key_ivs[-1][1]:
                        ps, pe, pf = key_ivs[-1]
                        key_ivs[-1] = (ps, max(pe, e), pf or full)
                    else:
                        key_ivs.append((s, e, full))
            evs: list[tuple[int, int, str]] = [(ts, te, "token") for ts, te in tok_spans]
            for ks, ke, full in key_ivs:
                evs.append((ks, ke, "key" if full else "frag"))
            if not evs:
                return raw_text[:max_len]
            evs.sort(key=lambda x: (x[0], -x[1], 0 if x[2] == "token" else 1))
            merged: list[list[Any]] = [
                [evs[0][0], evs[0][1], {evs[0][2]}, (evs[0][0], evs[0][1]) if evs[0][2] == "token" else None]
            ]
            for s, e, kind in evs[1:]:
                cur = merged[-1]
                if s < cur[1]:
                    if cur[3] is not None and cur[3][0] <= s and e <= cur[3][1]:
                        continue
                    cur[1] = max(cur[1], e)
                    cur[2].add(kind)
                    if kind == "token" and cur[3] is None:
                        cur[3] = (s, e)
                    if cur[3] is not None and (cur[0] < cur[3][0] or cur[1] > cur[3][1]):
                        cur[3] = None
                else:
                    merged.append([s, e, {kind}, (s, e) if kind == "token" else None])
            out: list[str] = []
            pos = 0
            for s, e, kinds, tok_ex in merged:
                out.append(raw_text[pos:s])
                if tok_ex is not None:
                    out.append("<redacted-token>")
                elif "key" in kinds:
                    out.append("<redacted-key>")
                else:
                    out.append("<redacted-key-fragment>")
                pos = e
            out.append(raw_text[pos:])
            return "".join(out)[:max_len]

        rng = random.Random(20261216)
        alphabet = ["A", "B", "C", "D", "E", "0", "1", " ", "\t", "Bearer", "bearer", "<redacted-token>"]
        for _ in range(1000):
            key = "".join(rng.choice(["A", "B", "C", "D", "E", "0", "1", "Bearer"]) for _ in range(rng.randint(6, 16)))
            pieces: list[str] = []
            for _ in range(rng.randint(3, 9)):
                pick = rng.random()
                if pick < 0.25 and len(key) >= 4:
                    a = rng.randint(0, len(key) - 1)
                    b = rng.randint(a + 1, len(key))
                    pieces.append(key[a:b])
                elif pick < 0.45:
                    pieces.append(key)
                else:
                    pieces.append(rng.choice(alphabet))
            raw = "".join(pieces)
            lim = rng.choice([24, 60, 200])
            self.assertEqual(CONTRACTS.redact_secrets(raw, api_key=key, max_len=lim), _oracle_redact(raw, key, lim))

    def test_round5_tpm_nonzero_origin_exact_expiry_and_readonly_window(self):
        """Astra Round 4 #2: Nonzero origin 2.09 rejects nextafter(2.09+60, 0) and tpm_window_sec is read-only."""
        for enforce_sp in (True, False):
            budget = CONTRACTS.SavantLaunchBudget(enforce_spacing=enforce_sp)
            start = 2.09
            tk = budget.record_launch(2_600_000, now=start)
            budget.record_completion(tk)

            now_early = math.nextafter(start + 60.0, 0.0)
            self.assertLess(now_early, 62.09)
            w_early = budget.seconds_until_launch_allowed(2_600_000, now=now_early)
            self.assertIsNotNone(w_early)
            self.assertGreater(w_early, 0.0)
            with self.assertRaises(ValueError):
                budget.record_launch(2_600_000, now=now_early)
            self.assertEqual(budget.tokens_used_in_window(now_early), 2_600_000)

            now_expired = start + 60.0
            self.assertEqual(budget.tokens_used_in_window(now_expired), 0)
            self.assertEqual(budget.seconds_until_launch_allowed(2_600_000, now=now_expired), 0.0)
            tk2 = budget.record_launch(2_600_000, now=now_expired)
            self.assertEqual(budget.tokens_used_in_window(now_expired), 2_600_000)
            budget.record_completion(tk2)

        # Origin 0.16 where IEEE-754 float64 `0.16 + 60.0` rounds DOWN below exact `Fraction(0.16) + 60`:
        b_down = CONTRACTS.SavantLaunchBudget()
        tk_d = b_down.record_launch(2_600_000, now=0.16)
        b_down.record_completion(tk_d)
        t_round_down = 0.16 + 60.0
        self.assertGreater(b_down.seconds_until_launch_allowed(2_600_000, now=t_round_down), 0.0)
        with self.assertRaises(ValueError):
            b_down.record_launch(2_600_000, now=t_round_down)
        t_after = math.nextafter(t_round_down, math.inf)
        self.assertEqual(b_down.seconds_until_launch_allowed(2_600_000, now=t_after), 0.0)
        b_down.record_launch(2_600_000, now=t_after)

        # Post-construction mutation of tpm_window_sec (30 or NaN) or safe_tpm must raise AttributeError
        b_ro = CONTRACTS.SavantLaunchBudget()
        t_ro = b_ro.record_launch(2_600_000, now=0.0)
        b_ro.record_completion(t_ro)
        for attr, bad_val in (
            ("tpm_window_sec", 30.0),
            ("tpm_window_sec", float("nan")),
            ("safe_tpm", 10_000_000),
            ("window_tokens", 10_000_000),
            ("enforce_spacing", False),
        ):
            with self.assertRaises(AttributeError):
                setattr(b_ro, attr, bad_val)
        with self.assertRaises(ValueError):
            b_ro.record_launch(2_600_000, now=33.192)
        with self.assertRaises(ValueError):
            b_ro.record_completion(True)

    def test_round5_legacy_citation_bounds_file_resolution_measurements_and_merged_strictness(self):
        """Astra Round 4 #1 & #4: Past-EOF citations, file resolution, measurements, digests, merged & strict ints."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        with open(os.path.join(schema_dir, "manifest-v2.schema.json"), encoding="utf-8") as fh:
            man_sc = json.load(fh)

        roles = {"T": "target", "A": "authority", "R": "reference"}
        prefix_1l = (
            "##### A #####\n\n===== FILE: A/b =====\n1: authority λ rule twenty chars exact\n\n"
            "##### T #####\n\n===== FILE: T/a =====\n1: target λ claim twenty chars exact\n\n##### END #####\n"
        )
        task_1l = "TASK: check drift.\n"
        p_sha = hashlib.sha256(prefix_1l.encode("utf-8")).hexdigest()
        t_sha = hashlib.sha256(task_1l.encode("utf-8")).hexdigest()
        c_sha = hashlib.sha256((prefix_1l + "\n" + task_1l).encode("utf-8")).hexdigest()
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_1l)
        c_offs = CONTRACTS.index_corpus_line_byte_offsets(prefix_1l)

        base_row = {
            "n": 1,
            "target_file": "T/a", "target_line": 1, "target_quote": "target λ claim twenty chars exact",
            "authority_file": "A/b", "authority_line": 1, "authority_quote": "authority λ rule twenty chars exact",
            "what": "λ drift", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/a", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/b", "authority_how": "",
            "cited": True, "problems": [],
        }
        good_v2 = CONTRACTS.upgrade_v1_finding_row(base_row, section_roles=roles, corpus_text=prefix_1l)
        self.assertTrue(_stdlib_schema_valid(chk_sc, [good_v2]))
        CONTRACTS.validate_checked_finding_v2_invariants(good_v2, section_roles=roles, corpus_lines=c_lines)

        # 1) Past-EOF citations: line 2 as exact, line 5 as near, line 500 as relocated on either side -> REJECTED!
        for side in ("target", "authority"):
            for bad_line, bad_chk in ((2, "exact"), (5, "near"), (500, "relocated")):
                mut_v1 = {
                    **base_row,
                    f"{side}_line": bad_line,
                    f"{side}_check": bad_chk,
                    "cited": (bad_chk != "relocated"),
                    "problems": ["reloc"] if bad_chk == "relocated" else [],
                }
                with self.assertRaises(ValueError, msg=f"v1 upgrade must reject {side}_line={bad_line} ({bad_chk})"):
                    CONTRACTS.upgrade_v1_finding_row(mut_v1, section_roles=roles, corpus_text=prefix_1l)
                with self.assertRaises(ValueError):
                    CONTRACTS.upgrade_v1_finding_row(
                        mut_v1, section_roles=roles, line_byte_offsets=c_offs, corpus_lines=c_lines
                    )
                mut_v2 = {
                    **good_v2,
                    f"{side}_line": bad_line,
                    f"{side}_check": bad_chk,
                    "verdict": "relocated" if bad_chk == "relocated" else "cited",
                    "cited": (bad_chk != "relocated"),
                    "problems": ["reloc"] if bad_chk == "relocated" else [],
                }
                with self.assertRaises(ValueError, msg=f"v2 source check must reject {side}_line={bad_line} ({bad_chk})"):
                    CONTRACTS.validate_checked_finding_v2_invariants(mut_v2, section_roles=roles, corpus_lines=c_lines)

        # 2) File resolution & unique file selection + two occurrences on ONE line
        multi_prefix = (
            "##### A #####\n\n===== FILE: A/b =====\n1: authority λ rule twenty chars exact\n\n"
            "##### T #####\n\n===== FILE: T/a =====\n1: target λ claim twenty chars exact\n\n"
            "===== FILE: T/z =====\n1: completely unrelated file content here\n\n"
            "===== FILE: T/sub/a =====\n1: target λ claim twenty chars exact\n\n##### END #####\n"
        )
        multi_lines = CONTRACTS.index_corpus_file_lines(multi_prefix)
        # Naming existing T/z containing different text while leaving target_file_resolved='T/a'
        for forged_how in ("", "file by quote"):
            wrong_file_v1 = {**base_row, "target_file": "T/z", "target_file_resolved": "T/a", "target_how": forged_how}
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(wrong_file_v1, section_roles=roles, corpus_text=multi_prefix)
            wrong_file_v2 = {**good_v2, "target_file": "T/z", "target_file_resolved": "T/a", "target_how": forged_how}
            with self.assertRaises(ValueError):
                CONTRACTS.validate_checked_finding_v2_invariants(
                    wrong_file_v2, section_roles=roles, corpus_lines=multi_lines
                )
        # Naming ambiguous 'a' with 'file by quote' when BOTH T/a and T/sub/a contain identical quote hits
        ambig_a_v1 = {**base_row, "target_file": "a", "target_file_resolved": "T/a", "target_how": "file by quote"}
        with self.assertRaises(ValueError):
            CONTRACTS.upgrade_v1_finding_row(ambig_a_v1, section_roles=roles, corpus_text=multi_prefix)
        ambig_a_v2 = {**good_v2, "target_file": "a", "target_file_resolved": "T/a", "target_how": "file by quote"}
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(ambig_a_v2, section_roles=roles, corpus_lines=multi_lines)

        # Unique quote in T/a vs different text in T/sub/a -> 'file by quote' succeeds cleanly
        uniq_a_prefix = multi_prefix.replace(
            "===== FILE: T/sub/a =====\n1: target λ claim twenty chars exact",
            "===== FILE: T/sub/a =====\n1: different sub-a text without match",
        )
        uniq_upg = CONTRACTS.upgrade_v1_finding_row(ambig_a_v1, section_roles=roles, corpus_text=uniq_a_prefix)
        self.assertEqual(uniq_upg["target_file_resolved"], "T/a")
        self.assertEqual(uniq_upg["target_how"], "file by quote")

        # Two occurrences on ONE line cannot certify relocation uniqueness
        same_line_dup_prefix = (
            "##### A #####\n\n===== FILE: A/b =====\n1: authority λ rule twenty chars exact\n\n"
            "##### T #####\n\n===== FILE: T/a =====\n"
            "1: repeated twenty char phrase / repeated twenty char phrase\n\n##### END #####\n"
        )
        same_line_dup_lines = CONTRACTS.index_corpus_file_lines(same_line_dup_prefix)
        self.assertEqual(
            len(CONTRACTS.find_quote_spans_in_lines(same_line_dup_lines["T/a"], "repeated twenty char phrase")),
            2,
        )
        same_line_reloc = {
            **good_v2,
            "target_line": None,
            "target_quote": "repeated twenty char phrase",
            "target_check": "relocated",
            "verdict": "relocated",
            "cited": False,
            "problems": ["relocated"],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(
                same_line_reloc, section_roles=roles, corpus_lines=same_line_dup_lines
            )

        # 3) Explicit null flags, missing verified start (ValueError, never AssertionError), & measurements
        for null_flag_row in (
            {**base_row, "cited": None},
            {**base_row, "verified_quote": None},
            {**base_row, "verdict": None},
            {**base_row, "target_line_actual": None},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(null_flag_row, section_roles=roles, corpus_text=prefix_1l)

        for bad_offs in (
            {"T/a": [-999], "A/b": [1.7]},
            {"T/a": [0], "A/b": [50]},
            {"T/a": [True], "A/b": [50]},
            {"T/a": [30], "A/b": [30]},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    base_row, section_roles=roles, line_byte_offsets=bad_offs, corpus_lines=c_lines
                )

        # Stored 888 tokens where documented policy gives 32 -> ValueError; 32 -> accepted; -1 with text -> ValueError
        with self.assertRaises(ValueError):
            CONTRACTS.upgrade_v1_finding_row(
                {**base_row, "distance_bytes": 315, "distance_tokens": 888},
                section_roles=roles, corpus_lines=c_lines, corpus_bytes=1000, prompt_tokens=100,
            )
        ok_32 = CONTRACTS.upgrade_v1_finding_row(
            {**base_row, "distance_bytes": 315, "distance_tokens": 32},
            section_roles=roles, corpus_lines=c_lines, corpus_bytes=1000, prompt_tokens=100,
        )
        self.assertEqual(ok_32["distance_tokens"], 32)
        for bad_dt in (-1, 18.0, True, 999):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    {**base_row, "distance_tokens": bad_dt},
                    section_roles=roles, corpus_text=prefix_1l,
                )

        # 4) Manifest v1 component digests (prefix_sha256 & task_sha256 with 64 zeroes or 64 e's rejected)
        base_man = {
            "title": "Demo",
            "corpus_sha256": c_sha,
            "sections": [
                {"name": "A", "role": "authority", "source": "dir", "files": [{"file": "A/b", "lines": 1, "sha256": "a" * 64}]},
                {"name": "T", "role": "target", "source": "dir", "files": [{"file": "T/a", "lines": 1, "sha256": "b" * 64}]},
            ],
        }
        for hfield in ("prefix_sha256", "task_sha256"):
            for bad_digest in ("0" * 64, "e" * 64, None):
                with self.assertRaises(ValueError, msg=f"v1 manifest must reject {hfield}={bad_digest!r}"):
                    CONTRACTS.upgrade_v1_manifest(
                        {**base_man, hfield: bad_digest}, prefix_text=prefix_1l, task_text=task_1l
                    )
        man_ok = CONTRACTS.upgrade_v1_manifest(
            {**base_man, "prefix_sha256": p_sha, "task_sha256": t_sha},
            prefix_text=prefix_1l,
            task_text=task_1l,
        )
        self.assertTrue(_stdlib_schema_valid(man_sc, man_ok))
        # Strict int worker count & schema_version on M
        for float_man in (
            {**man_ok, "max_concurrent_runs_5m_pool": float(man_ok["max_concurrent_runs_5m_pool"])},
            {**man_ok, "schema_version": 2.0},
        ):
            self.assertTrue(_stdlib_schema_valid(man_sc, float_man, strict_python_int=False))
            self.assertFalse(_stdlib_schema_valid(man_sc, float_man, strict_python_int=True))
            with self.assertRaises(ValueError):
                CONTRACTS.validate_manifest_v2_invariants(float_man)

        # 5) Merged rows: unresolved failed rep + T/a & T/z, cited rep + unresolved member, snap_triage rep equality,
        #    legacy merge top-level contradictions, and strict-int vote counts (floats & booleans)!
        unresolved_failed = {
            **good_v2,
            "target_file": "missing.md", "target_check": "no such file",
            "target_line_actual": None, "target_line_end_actual": None,
            "target_file_resolved": None, "target_how": "",
            "verdict": "failed", "cited": False, "verified_quote": False,
            "distance_bytes": None, "distance_tokens": None, "problems": ["no such file"],
        }
        failed_ta = {
            **good_v2,
            "authority_check": "not found", "authority_line_actual": None, "authority_line_end_actual": None,
            "verdict": "failed", "cited": False, "verified_quote": False,
            "distance_bytes": None, "distance_tokens": None, "problems": ["not found"],
        }
        failed_tz = {**failed_ta, "target_file": "T/z", "target_file_resolved": "T/z"}

        # Singleton unresolved failed cluster is allowed
        singleton_unres = {
            **unresolved_failed, "file": None, "runs": ["r1"],
            "cited_in": 0, "relocated_in": 0, "verified_in": 0,
            "distinct_claims": [unresolved_failed["what"]], "members": [unresolved_failed],
        }
        CONTRACTS.validate_checked_finding_v2_invariants(
            singleton_unres, section_roles={"T": "target", "A": "authority"}
        )

        # Multi-member cluster with unresolved failed representative + T/a and T/z -> REJECTED
        bad_cluster_unres_rep = {
            **unresolved_failed, "file": None, "runs": ["r1", "r2", "r3"],
            "cited_in": 0, "relocated_in": 0, "verified_in": 0,
            "distinct_claims": [unresolved_failed["what"]],
            "members": [unresolved_failed, failed_ta, failed_tz],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(bad_cluster_unres_rep, section_roles=roles)

        # Cited representative with unresolved target member -> REJECTED
        bad_cluster_unres_mem = {
            **good_v2, "file": "T/a", "runs": ["r1", "r2"],
            "cited_in": 1, "relocated_in": 0, "verified_in": 1,
            "distinct_claims": [good_v2["what"]],
            "members": [good_v2, unresolved_failed],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(bad_cluster_unres_mem, section_roles=roles)

        # Top-level snap_triage when members have null snap_triage -> REJECTED
        snap_obj = {
            "model": "subq-snap-1.3", "genuine_prob": 0.97,
            "classification": "spec_contradiction", "classification_confidence": 0.91, "severity_score": 4.2,
        }
        m_other = {**copy.deepcopy(good_v2), "what": "claim two"}
        valid_merged_2 = {
            **good_v2, "file": "T/a", "runs": ["r1", "r2"],
            "cited_in": 2, "relocated_in": 0, "verified_in": 2,
            "distinct_claims": [good_v2["what"], "claim two"],
            "members": [good_v2, m_other],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(
                {**valid_merged_2, "snap_triage": snap_obj}, section_roles=roles
            )
        # When representative member also has snap_triage -> ACCEPTED
        triaged_rep = {**good_v2, "snap_triage": snap_obj}
        CONTRACTS.validate_checked_finding_v2_invariants(
            {**valid_merged_2, "snap_triage": snap_obj, "members": [triaged_rep, m_other]},
            section_roles=roles,
        )

        # Strict-int vote counts: reject integral floats (2.0, 0.0) and booleans (False for 0, True for 1)
        for bad_votes in (
            {**valid_merged_2, "cited_in": 2.0},
            {**valid_merged_2, "relocated_in": 0.0},
            {**valid_merged_2, "verified_in": 2.0},
            {**valid_merged_2, "relocated_in": False},
        ):
            with self.assertRaises(ValueError, msg=f"Python validator must reject non-strict-int vote in {bad_votes}"):
                CONTRACTS.validate_checked_finding_v2_invariants(bad_votes, section_roles=roles)

        # Legacy merge conversion must reject conflicting top-level assertions
        v1_merged_good = {
            **base_row, "runs": ["r1", "r2"], "cited_in": 2,
            "members": [base_row, {**base_row, "what": "claim two"}],
        }
        upg_merged = CONTRACTS.upgrade_v1_finding_row(v1_merged_good, section_roles=roles, corpus_text=prefix_1l)
        self.assertEqual(upg_merged["verdict"], "cited")
        for bad_v1_merged in (
            {**v1_merged_good, "cited": False},
            {**v1_merged_good, "cited": None},
            {**v1_merged_good, "verified_quote": False},
            {**v1_merged_good, "verified_quote": None},
            {**v1_merged_good, "verdict": "failed"},
            {**v1_merged_good, "verdict": None},
            {**v1_merged_good, "cited_in": 0},
            {**v1_merged_good, "cited_in": 2.0},
            {**v1_merged_good, "what": "invented claim"},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(bad_v1_merged, section_roles=roles, corpus_text=prefix_1l)

        # Range string past EOF ('1-500' on 1-line file) and explicit null distances on cited rows rejected
        for extra_bad_v1 in (
            {**base_row, "target_line": "1-500"},
            {**base_row, "distance_bytes": None},
            {**base_row, "distance_tokens": None},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(extra_bad_v1, section_roles=roles, corpus_text=prefix_1l)

        # Exhaustive tree-wide strict-int check across every integer field in M, R, and K (single, merged, malformed)
        pck = CONTRACTS.make_prompt_cache_key(p_sha)
        sample_usage = {
            "prompt_tokens": 100, "completion_tokens": 0, "total_tokens": 100,
            "prompt_tokens_details": {"cached_tokens": 0},
            "completion_tokens_details": {"reasoning_tokens": 0},
        }
        full_meta = {
            "schema_version": 2, "model": "subq-savant-1.4", "effort": "low", "lens": "default",
            "max_tokens": 1000, "structured_output": True, "prompt_cache_key": pck,
            "corpus_sha256": c_sha, "prefix_sha256": p_sha, "prompt_bytes": 100,
            "usage": sample_usage, "cost_usd": CONTRACTS.compute_savant_cost_usd(sample_usage),
            "seconds": 1.5, "first_reasoning_s": 0.5, "first_text_s": 1.0,
            "finish_reason": "stop", "done_seen": True, "events": 1, "reasoning_chars": 0, "retries": 0,
            "error": None, "diagnosis": None,
        }
        malformed_v2 = {
            "n": 1, "raw": "oops", "cited": False, "verdict": "failed", "verified_quote": False,
            "problem": "bad", "problems": ["bad"],
        }

        def _int_paths(obj: Any, pfx: tuple[Any, ...] = ()) -> list[tuple[tuple[Any, ...], int]]:
            acc: list[tuple[tuple[Any, ...], int]] = []
            if isinstance(obj, dict):
                for k, v in obj.items():
                    if k in ("cost_usd", "seconds", "first_reasoning_s", "first_text_s", "snap_triage", "raw"):
                        continue
                    acc.extend(_int_paths(v, pfx + (k,)))
            elif isinstance(obj, list):
                for idx_l, v in enumerate(obj):
                    acc.extend(_int_paths(v, pfx + (idx_l,)))
            elif isinstance(obj, int) and not isinstance(obj, bool):
                acc.append((pfx, obj))
            return acc

        def _mutate_path(obj: Any, path: tuple[Any, ...], new_val: Any) -> Any:
            cloned = copy.deepcopy(obj)
            cur = cloned
            for step in path[:-1]:
                cur = cur[step]
            cur[path[-1]] = new_val
            return cloned

        path_count = 0
        float_mut_count = 0
        bool_mut_count = 0
        for inst, validator_fn in (
            (man_ok, CONTRACTS.validate_manifest_v2_invariants),
            (full_meta, CONTRACTS.validate_run_meta_v2_invariants),
            (good_v2, lambda r: CONTRACTS.validate_checked_finding_v2_invariants(r, section_roles=roles)),
            (valid_merged_2, lambda r: CONTRACTS.validate_checked_finding_v2_invariants(r, section_roles=roles)),
            (malformed_v2, lambda r: CONTRACTS.validate_checked_finding_v2_invariants(r, section_roles=roles)),
        ):
            validator_fn(inst)
            for pth, iv in _int_paths(inst):
                path_count += 1
                for bad_iv in ([float(iv)] + ([bool(iv)] if iv in (0, 1) else [])):
                    if isinstance(bad_iv, bool):
                        bool_mut_count += 1
                    else:
                        float_mut_count += 1
                    with self.assertRaises(ValueError, msg=f"Must reject {bad_iv!r} at {pth}"):
                        validator_fn(_mutate_path(inst, pth, bad_iv))
        self.assertEqual((path_count, float_mut_count, bool_mut_count), (66, 66, 42))
        self.assertEqual(float_mut_count + bool_mut_count, 108)

    def test_round5_snap_oversized_numbered_span_decomposed_nfkc_and_nested_link_markup(self):
        """Astra Round 4 #5: Preserve oversized multiline numbered hits, decomposed NFKC accents, and link-label tags."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        roles = {"T": "target", "A": "authority"}

        cases = [
            (
                "oversized_numbered_multiline",
                "36: " + ("x" * 9_000) + " alpha text\n37: beta text " + ("y" * 1_000),
                36,
                37,
                "alpha text beta text",
                "",
                ("alpha text", "37: beta text"),
            ),
            (
                "decomposed_nfkc_accent",
                "36: " + ("x" * 9_000) + " cafe\u0301 evidence " + ("y" * 1_000),
                36,
                36,
                "caf\u00e9 evidence",
                "",
                ("cafe\u0301 evidence",),
            ),
            (
                "html_tags_inside_markdown_link_label",
                "36: " + ("x" * 9_000) + " foo [<b>linked</b>](url) text " + ("y" * 1_000),
                36,
                36,
                "foo linked text",
                "loose:markup",
                ("foo [<b>linked</b>](url) text",),
            ),
        ]

        for name, win_36, s_ln, e_ln, quote_str, exp_how, must_contain in cases:
            # Build full 37-line numbered corpus for both target and authority to prove source-verified parity first
            filler = "\n".join(f"{i}: filler line {i}" for i in range(1, 36))
            full_block = filler + "\n" + win_36
            prefix_txt = (
                f"##### A #####\n\n===== FILE: A/b.md =====\n{full_block}\n\n"
                f"##### T #####\n\n===== FILE: T/a.md =====\n{full_block}\n\n##### END #####\n"
            )
            c_lines = CONTRACTS.index_corpus_file_lines(prefix_txt)
            v1_row = {
                "n": 1,
                "target_file": "T/a.md", "target_line": s_ln, "target_quote": quote_str,
                "authority_file": "A/b.md", "authority_line": s_ln, "authority_quote": quote_str,
                "what": f"claim {name}", "confidence": "high",
                "target_check": "exact", "target_line_actual": s_ln, "target_line_end_actual": e_ln,
                "target_file_resolved": "T/a.md", "target_how": exp_how,
                "authority_check": "exact", "authority_line_actual": s_ln, "authority_line_end_actual": e_ln,
                "authority_file_resolved": "A/b.md", "authority_how": exp_how,
                "cited": True, "problems": [],
            }
            v2_row = CONTRACTS.upgrade_v1_finding_row(v1_row, section_roles=roles, corpus_text=prefix_txt)
            self.assertTrue(_stdlib_schema_valid(chk_sc, [v2_row]))
            CONTRACTS.validate_checked_finding_v2_invariants(v2_row, section_roles=roles, corpus_lines=c_lines)

            # Test BOTH explicit actual_end_line AND inferred (None) across BOTH serialized Snap windows!
            for end_arg in (e_ln, None):
                ex = CONTRACTS.SnapFindingExcerpt(
                    tag="f001",
                    finding_n=1,
                    savant_claim=v2_row["what"],
                    target_file="T/a.md",
                    target_cited_line=s_ln,
                    target_actual_line=s_ln,
                    target_quote=quote_str,
                    target_window=win_36,
                    authority_file="A/b.md",
                    authority_cited_line=s_ln,
                    authority_actual_line=s_ln,
                    authority_quote=quote_str,
                    authority_window=win_36,
                    target_actual_end_line=end_arg,
                    authority_actual_end_line=end_arg,
                )
                batches = CONTRACTS.build_snap_triage_batches("Round5Snap", [ex])
                entry = batches[0]["state"]["findings"]["f001"]
                for w_key in ("target_window", "authority_window"):
                    serialized_win = entry[w_key]
                    self.assertLessEqual(len(serialized_win), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
                    for expected_sub in must_contain:
                        self.assertIn(
                            expected_sub,
                            serialized_win,
                            msg=f"{name} (end={end_arg}) lost {expected_sub!r} in {w_key}",
                        )


    def test_round6_legacy_merged_representative_fields_range_grammar_and_byte_extent(self):
        """Astra Round 5 #1: Merged 25-field rep validation, single range grammar (+1-500/1–500), and text byte-extent."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)

        roles = {"T": "target", "A": "authority", "R": "reference"}
        # Exact 125-byte UTF-8 fixture with λ matching Astra's Round-5 measurement probe (spans [14,56) and [70,109), starts 36 & 92, sep 56)
        prefix_125 = (
            "##### A #####\n===== FILE: A/b =====\n1: auth \u03bb rule 123\n"
            "##### T #####\n===== FILE: T/a =====\n1: targ \u03bb c 123\n##### END #####\n"
        )
        self.assertEqual(len(prefix_125.encode("utf-8")), 125)
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_125)
        c_offs = CONTRACTS.index_corpus_line_byte_offsets(prefix_125)
        self.assertEqual((c_offs["A/b"][0], c_offs["T/a"][0]), (36, 92))

        m1 = {
            "n": 1,
            "target_file": "T/a", "target_line": 1, "target_quote": "targ \u03bb c 123",
            "authority_file": "A/b", "authority_line": 1, "authority_quote": "auth \u03bb rule 123",
            "what": "claim one", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/a", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/b", "authority_how": "",
            "cited": True, "problems": [],
        }
        m2 = {**m1, "what": "claim two"}
        v1_merged = {
            **m1,
            "runs": ["r1", "r2"],
            "cited_in": 2,
            "members": [m1, m2],
        }
        upg_merged = CONTRACTS.upgrade_v1_finding_row(v1_merged, section_roles=roles, corpus_text=prefix_125)
        self.assertEqual((upg_merged["distance_bytes"], upg_merged["distance_tokens"]), (56, 18))
        self.assertTrue(_stdlib_schema_valid(chk_sc, [upg_merged]))
        CONTRACTS.validate_checked_finding_v2_invariants(upg_merged, section_roles=roles, corpus_lines=c_lines)

        # 1) Merged rows: conflicting top-level cited lines, ranges, how-tags, explicit null distances, end-lines, and chimera fields
        for bad_merged_mut in (
            {"target_line": 500},
            {"authority_line": 500},
            {"target_line": "1-500"},
            {"authority_line": "1-500"},
            {"target_line": "+1-500"},
            {"authority_line": "+1-500"},
            {"target_line": "1\u2013500"},
            {"authority_line": "1\u2013500"},
            {"target_line": None},
            {"authority_line": None},
            {"target_how": "file by quote"},
            {"authority_how": "file by quote"},
            {"target_how": "loose"},
            {"authority_how": "bogus"},
            {"target_how": None},
            {"authority_how": None},
            {"distance_bytes": None},
            {"distance_tokens": None},
            {"distance_bytes": 56.0},
            {"distance_tokens": 18.0},
            {"distance_bytes": 999},
            {"distance_tokens": 999},
            {"target_line_actual": 500},
            {"target_line_actual": "1-500"},
            {"target_line_end_actual": None},
            {"authority_line_end_actual": None},
            {"target_file": "T/z"},
            {"authority_file": "A/z"},
            {"target_file_resolved": "T/z"},
            {"authority_file_resolved": "A/z"},
            {"confidence": "low"},
            {"problems": ["unexpected"]},
            {"problems": None},
            {"file": "T/z"},
            {"file": None},
        ):
            with self.assertRaises(ValueError, msg=f"Merged converter must reject {bad_merged_mut}"):
                CONTRACTS.upgrade_v1_finding_row(
                    {**v1_merged, **bad_merged_mut}, section_roles=roles, corpus_text=prefix_125
                )

        # Failed cluster with differing top-level problems (or chimera across two failed members) must raise ValueError
        f_m1 = {
            **m1,
            "authority_quote": "missing authority text",
            "authority_check": "not found",
            "authority_line_actual": None,
            "cited": False,
            "problems": ["x"],
        }
        f_m2 = {**f_m1, "what": "claim two", "problems": ["x"]}
        failed_cluster = {
            **f_m1,
            "runs": ["r1", "r2"],
            "cited_in": 0,
            "members": [f_m1, f_m2],
        }
        ok_failed_cluster = CONTRACTS.upgrade_v1_finding_row(
            failed_cluster, section_roles=roles, corpus_text=prefix_125
        )
        self.assertEqual(ok_failed_cluster["problems"], ["x"])
        for bad_failed_probs in (["different diagnostic"], [], None, [""]):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    {**failed_cluster, "problems": bad_failed_probs},
                    section_roles=roles,
                    corpus_text=prefix_125,
                )
        # Chimera mixing member 1's 'what' with member 2's 'problems' must fail representative selection
        f_m2_y = {**f_m1, "what": "claim two", "problems": ["y"]}
        chimera_cluster = {
            **f_m1,
            "what": "claim one",
            "problems": ["y"],
            "runs": ["r1", "r2"],
            "cited_in": 0,
            "members": [f_m1, f_m2_y],
        }
        with self.assertRaises(ValueError):
            CONTRACTS.upgrade_v1_finding_row(chimera_cluster, section_roles=roles, corpus_text=prefix_125)
        valid_m2_rep = {**chimera_cluster, "what": "claim two", "problems": ["y"]}
        upg_m2_rep = CONTRACTS.upgrade_v1_finding_row(valid_m2_rep, section_roles=roles, corpus_text=prefix_125)
        self.assertEqual((upg_m2_rep["what"], upg_m2_rep["problems"]), ("claim two", ["y"]))

        # 2) Unified closed citation/range grammar: reject '+1-500', '1–500' (en dash), '1—500', reversed ranges
        for bad_cite in ("+1", "+1-500", "1\u2013500", "1\u2014500", "1\u2212500", "12-10", "1:500", "1/500", "0", "1-0"):
            self.assertIsNone(CONTRACTS.parse_cited_line(bad_cite))
            for side_k in ("target_line", "authority_line"):
                with self.assertRaises(ValueError, msg=f"Must reject {side_k}={bad_cite!r}"):
                    CONTRACTS.upgrade_v1_finding_row(
                        {**m1, side_k: bad_cite}, section_roles=roles, corpus_text=prefix_125
                    )

        # 3) Consistent byte-extent check on corpus_text path, offsets path, AND corpus_lines path + physical separation
        for bad_cb_kwargs in (
            {"corpus_text": prefix_125, "corpus_bytes": 2, "prompt_tokens": 100},
            {"corpus_text": prefix_125, "corpus_bytes": 124, "prompt_tokens": 100},
            {"line_byte_offsets": c_offs, "corpus_lines": c_lines, "corpus_bytes": 2, "prompt_tokens": 100},
            {"line_byte_offsets": c_offs, "corpus_lines": c_lines, "corpus_bytes": 108, "prompt_tokens": 100},
        ):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(m1, section_roles=roles, **bad_cb_kwargs)
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    {**m1, "distance_bytes": 56, "distance_tokens": 2800},
                    section_roles=roles,
                    **bad_cb_kwargs,
                )
        # Prefix (125 B) shorter than full corpus.md (e.g. 1000 B) passes cleanly
        ok_prefix_lt_corpus = CONTRACTS.upgrade_v1_finding_row(
            m1, section_roles=roles, corpus_text=prefix_125, corpus_bytes=1000, prompt_tokens=100
        )
        self.assertEqual((ok_prefix_lt_corpus["distance_bytes"], ok_prefix_lt_corpus["distance_tokens"]), (56, 6))
        # Physically impossible 1-byte inter-file separation rejected in both upgrade and v2 validator
        with self.assertRaises(ValueError):
            CONTRACTS.upgrade_v1_finding_row({**m1, "distance_bytes": 1}, section_roles=roles, corpus_lines=c_lines)
        single_v2 = CONTRACTS.upgrade_v1_finding_row(m1, section_roles=roles, corpus_text=prefix_125)
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants(
                {**single_v2, "distance_bytes": 1}, section_roles=roles, corpus_lines=c_lines
            )
        with self.assertRaises(ValueError):
            CONTRACTS.validate_checked_finding_v2_invariants({**single_v2, "distance_bytes": 1}, section_roles=roles)

    def test_round6_tpm_extreme_integer_clock_origin_exact_fraction(self):
        """Astra Round 5 #2: Construct Fraction directly from integer timestamps so 2**53+1 -> 2**53+60 blocks."""
        for enforce_sp in (True, False):
            for origin in (2**53 + 1, 2**100 + 1):
                budget = CONTRACTS.SavantLaunchBudget(enforce_spacing=enforce_sp)
                tk = budget.record_launch(2_600_000, now=origin)
                budget.record_completion(tk)

                now_59 = origin + 59
                self.assertEqual(budget.tokens_used_in_window(now_59), 2_600_000)
                wait_59 = budget.seconds_until_launch_allowed(2_600_000, now=now_59)
                self.assertEqual(wait_59, 1.0)
                with self.assertRaises(ValueError):
                    budget.record_launch(2_600_000, now=now_59)

                now_60 = origin + 60
                self.assertEqual(budget.tokens_used_in_window(now_60), 0)
                self.assertEqual(budget.seconds_until_launch_allowed(2_600_000, now=now_60), 0.0)
                tk2 = budget.record_launch(2_600_000, now=now_60)
                self.assertEqual(budget.tokens_used_in_window(now_60), 2_600_000)
                budget.record_completion(tk2)

    def test_round6_snap_repeated_text_and_echoed_line_label_selected_occurrence(self):
        """Astra Round 5 #5: Preserve the selected/verified occurrence on repeated text and echoed line-label quotes."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        roles = {"T": "target", "A": "authority"}

        cases = [
            (
                "repeated_text_selected_multiline_occurrence",
                "36: alpha text beta text " + ("x" * 9_000) + " alpha text\n37: beta text " + ("y" * 1_000),
                37,
                36,
                37,
                "alpha text beta text",
                "",
                (9026, 9050),
                ("xx alpha text\n37: beta text yy",),
                ("36: alpha text beta text xx",),
            ),
            (
                "quote_echoing_line_label_prefix",
                "36: alpha text " + ("x" * 9_000) + " 36: alpha text " + ("y" * 1_000),
                36,
                36,
                36,
                "36: 36: alpha text",
                "",
                (9016, 9030),
                ("xx 36: alpha text yy",),
                ("36: alpha text xx",),
            ),
            (
                "echoed_label_with_nested_link_markup",
                "36: foo linked text " + ("x" * 9_000) + " 36: foo [<b>linked</b>](url) text " + ("y" * 1_000),
                36,
                36,
                36,
                "36: 36: foo linked text",
                "loose:markup",
                (9021, 9054),
                ("xx 36: foo [<b>linked</b>](url) text yy",),
                ("36: foo linked text xx",),
            ),
        ]

        for name, win_36, cited_ln, s_ln, e_ln, quote_str, exp_how, exp_span, must_contain, must_exclude in cases:
            self.assertEqual(
                CONTRACTS.find_normalized_char_span(win_36, quote_str, start_line=s_ln, end_line=e_ln, cited_line=cited_ln),
                exp_span,
            )
            self.assertEqual(
                CONTRACTS.find_normalized_char_span(win_36, quote_str, start_line=s_ln, cited_line=cited_ln),
                exp_span,
            )

            filler = "\n".join(f"{i}: filler line {i}" for i in range(1, 36))
            full_block = filler + "\n" + win_36
            prefix_txt = (
                f"##### A #####\n\n===== FILE: A/b.md =====\n{full_block}\n\n"
                f"##### T #####\n\n===== FILE: T/a.md =====\n{full_block}\n\n##### END #####\n"
            )
            c_lines = CONTRACTS.index_corpus_file_lines(prefix_txt)
            v1_row = {
                "n": 1,
                "target_file": "T/a.md", "target_line": cited_ln, "target_quote": quote_str,
                "authority_file": "A/b.md", "authority_line": cited_ln, "authority_quote": quote_str,
                "what": f"claim {name}", "confidence": "high",
                "target_check": "exact", "target_line_actual": s_ln, "target_line_end_actual": e_ln,
                "target_file_resolved": "T/a.md", "target_how": exp_how,
                "authority_check": "exact", "authority_line_actual": s_ln, "authority_line_end_actual": e_ln,
                "authority_file_resolved": "A/b.md", "authority_how": exp_how,
                "cited": True, "problems": [],
            }
            v2_row = CONTRACTS.upgrade_v1_finding_row(v1_row, section_roles=roles, corpus_text=prefix_txt)
            self.assertTrue(_stdlib_schema_valid(chk_sc, [v2_row]))
            CONTRACTS.validate_checked_finding_v2_invariants(v2_row, section_roles=roles, corpus_lines=c_lines)

            for end_arg in (e_ln, None):
                ex = CONTRACTS.SnapFindingExcerpt(
                    tag="f001",
                    finding_n=1,
                    savant_claim=v2_row["what"],
                    target_file="T/a.md",
                    target_cited_line=cited_ln,
                    target_actual_line=s_ln,
                    target_quote=quote_str,
                    target_window=win_36,
                    authority_file="A/b.md",
                    authority_cited_line=cited_ln,
                    authority_actual_line=s_ln,
                    authority_quote=quote_str,
                    authority_window=win_36,
                    target_actual_end_line=end_arg,
                    authority_actual_end_line=end_arg,
                )
                serialized_batch = json.loads(json.dumps(CONTRACTS.build_snap_triage_batches("Round6Snap", [ex])[0]))
                entry = serialized_batch["state"]["findings"]["f001"]
                for w_key in ("target_window", "authority_window"):
                    serialized_win = entry[w_key]
                    self.assertLessEqual(len(serialized_win), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
                    for expected_sub in must_contain:
                        self.assertIn(
                            expected_sub,
                            serialized_win,
                            msg=f"{name} (end={end_arg}) lost {expected_sub!r} in {w_key}",
                        )
                    for excluded_sub in must_exclude:
                        self.assertNotIn(
                            excluded_sub,
                            serialized_win,
                            msg=f"{name} (end={end_arg}) kept wrong occurrence {excluded_sub!r} in {w_key}",
                        )

    def test_round7_1a_merged_legacy_snap_triage_typed_before_member_matching(self):
        """Astra Round 6 #1A: supplied top-level `snap_triage` is type/shape-checked before member comparison."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        roles = {"T": "target", "A": "authority"}
        prefix_125 = (
            "##### A #####\n===== FILE: A/b =====\n1: auth \u03bb rule 123\n"
            "##### T #####\n===== FILE: T/a =====\n1: targ \u03bb c 123\n##### END #####\n"
        )
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_125)
        m1 = {
            "n": 1,
            "target_file": "T/a", "target_line": 1, "target_quote": "targ \u03bb c 123",
            "authority_file": "A/b", "authority_line": 1, "authority_quote": "auth \u03bb rule 123",
            "what": "claim one", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/a", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/b", "authority_how": "",
            "cited": True, "problems": [],
        }
        snap_edge = {
            "model": "subq-snap-1.3", "genuine_prob": 1.0, "classification": "spec_contradiction",
            "classification_confidence": 1.0, "severity_score": 1.0,
        }

        def _merged_row(member_snap: Any, top_snap: Any) -> dict[str, Any]:
            member = {**m1, "snap_triage": member_snap}
            return {
                **member,
                "snap_triage": top_snap,
                "runs": ["r1", "r2"],
                "members": [member, {**member, "what": "claim two"}],
            }

        def _upgrade(v1_row: dict[str, Any]) -> dict[str, Any]:
            return CONTRACTS.upgrade_v1_finding_row(v1_row, section_roles=roles, corpus_text=prefix_125)

        # Positive control: Astra's valid member triage (genuine_prob=1.0) repeated verbatim at top level.
        ok_row = _upgrade(_merged_row(dict(snap_edge), dict(snap_edge)))
        self.assertEqual(ok_row["verdict"], "cited")
        self.assertEqual(ok_row["snap_triage"], snap_edge)
        self.assertIs(type(ok_row["snap_triage"]["genuine_prob"]), float)
        self.assertTrue(_stdlib_schema_valid(chk_sc, [ok_row]))
        CONTRACTS.validate_checked_finding_v2_invariants(ok_row, section_roles=roles, corpus_lines=c_lines)

        # Astra's literal reproduction (genuine_prob=True vs member 1.0) plus every boolean/number pair that
        # Python equality conflates: True == 1 == 1.0 and False == 0 == 0.0.
        for field, bad_val, member_val in (
            ("genuine_prob", True, 1.0),
            ("genuine_prob", True, 1),
            ("genuine_prob", False, 0.0),
            ("genuine_prob", False, 0),
            ("classification_confidence", True, 1.0),
            ("classification_confidence", False, 0.0),
            ("severity_score", True, 1.0),
            ("severity_score", True, 1),
        ):
            member_snap = {**snap_edge, field: member_val}
            bad_snap = {**member_snap, field: bad_val}
            self.assertEqual(bad_snap, member_snap, msg="fixture must be equal under Python dict equality")
            _upgrade(_merged_row(member_snap, dict(member_snap)))  # control: numeric top-level converts
            with self.assertRaises(ValueError, msg=f"merged top-level {field}={bad_val!r} vs member {member_val!r}"):
                _upgrade(_merged_row(member_snap, bad_snap))
            # Parity: the single converter, schema K, and direct v2 validation reject the same boolean.
            with self.assertRaises(ValueError):
                _upgrade({**m1, "snap_triage": bad_snap})
            direct_bad = {**ok_row, "snap_triage": bad_snap, "members": [{**mm, "snap_triage": bad_snap} for mm in ok_row["members"]]}
            self.assertFalse(_stdlib_schema_valid(chk_sc, [direct_bad]))
            with self.assertRaises(ValueError):
                CONTRACTS.validate_checked_finding_v2_invariants(direct_bad, section_roles=roles, corpus_lines=c_lines)

        # Shape and type failures of the supplied top-level object are rejected before any member comparison,
        # including when no member carries a triage at all.
        for bad_top in (
            {**snap_edge, "genuine_prob": "1.0"},
            {**snap_edge, "genuine_prob": float("nan")},
            {**snap_edge, "genuine_prob": 1.5},
            {**snap_edge, "severity_score": 0},
            {**snap_edge, "severity_score": 6},
            {**snap_edge, "model": ""},
            {**snap_edge, "model": True},
            {**snap_edge, "classification": "not_a_class"},
            {**snap_edge, "classification": ["spec_contradiction"]},
            {**snap_edge, "extra": 1},
            {k: v for k, v in snap_edge.items() if k != "model"},
            [1.0],
            "subq-snap-1.3",
            True,
        ):
            for member_snap in (dict(snap_edge), None):
                with self.assertRaises(ValueError, msg=f"top-level snap_triage={bad_top!r} member={member_snap!r}"):
                    _upgrade(_merged_row(member_snap, bad_top))

        # A well-formed top-level triage must still equal a cluster-verdict member's triage.
        with self.assertRaises(ValueError):
            _upgrade(_merged_row(dict(snap_edge), {**snap_edge, "genuine_prob": 0.5}))
        with self.assertRaises(ValueError):
            _upgrade(_merged_row(dict(snap_edge), None))
        with self.assertRaises(ValueError):
            _upgrade(_merged_row(None, dict(snap_edge)))
        # Controls: null/null, an omitted top-level key (inherits the member's), and int-vs-float numerics
        # (1 and 1.0 are the same JSON number; the member's own value is what is emitted).
        self.assertIsNone(_upgrade(_merged_row(None, None))["snap_triage"])
        omitted = _merged_row(dict(snap_edge), None)
        del omitted["snap_triage"]
        self.assertEqual(_upgrade(omitted)["snap_triage"], snap_edge)
        int_top = _upgrade(_merged_row(dict(snap_edge), {**snap_edge, "severity_score": 1}))
        self.assertIs(type(int_top["snap_triage"]["severity_score"]), float)

    def test_round7_1b_merged_legacy_candidate_local_bounds_eliminate_only_that_candidate(self):
        """Astra Round 6 #1B: a candidate's own file-bounds failure eliminates that candidate, not the row."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        roles = {"T": "target", "A": "authority"}
        q_auth = "shared authority rule text"
        q_targ = "target claim text 123"
        # The same authority quote at A/b:1 (a one-line file) and A/c:2 (a two-line file).
        prefix_b = (
            "##### A #####\n===== FILE: A/b =====\n1: " + q_auth + "\n"
            "===== FILE: A/c =====\n1: other line\n2: " + q_auth + "\n"
            "##### T #####\n===== FILE: T/a =====\n1: " + q_targ + "\n##### END #####\n"
        )
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_b)
        self.assertEqual((len(c_lines["A/b"]), len(c_lines["A/c"])), (1, 2))
        m_b = {
            "n": 1,
            "target_file": "T/a", "target_line": 1, "target_quote": q_targ,
            "authority_file": "A/b", "authority_line": 1, "authority_quote": q_auth,
            "what": "claim one", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/a", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/b", "authority_how": "",
            "cited": True, "problems": [],
        }
        m_c = {
            **m_b,
            "authority_file": "A/c", "authority_line": 2, "authority_line_actual": 2, "authority_file_resolved": "A/c",
        }

        def _upgrade(members: list[dict[str, Any]], **top: Any) -> dict[str, Any]:
            v1_row = {"n": 1, "runs": ["r1", "r2"], "members": members, **top}
            v2_row = CONTRACTS.upgrade_v1_finding_row(v1_row, section_roles=roles, corpus_text=prefix_b)
            self.assertTrue(_stdlib_schema_valid(chk_sc, [v2_row]))
            CONTRACTS.validate_checked_finding_v2_invariants(v2_row, section_roles=roles, corpus_lines=c_lines)
            return v2_row

        for order_name, members in (("b,c", [m_b, m_c]), ("c,b", [m_c, m_b])):
            # Astra's literal reproduction: supply n, runs, members, authority_line=2 (valid only for A/c).
            got = _upgrade(members, authority_line=2)
            self.assertEqual(
                (got["authority_file"], got["authority_file_resolved"], got["authority_line"], got["authority_line_actual"]),
                ("A/c", "A/c", 2, 2),
                msg=f"member order {order_name}",
            )
            self.assertEqual(got["verdict"], "cited")
            # Astra's positive control (authority_file='A/c' added) selects the same member.
            ctl = _upgrade(members, authority_line=2, authority_file="A/c")
            self.assertEqual({k: v for k, v in ctl.items() if k != "members"}, {k: v for k, v in got.items() if k != "members"})
            # The mirror selector picks the other member, and each actual-line field behaves the same way.
            self.assertEqual(_upgrade(members, authority_line=1)["authority_file_resolved"], "A/b")
            self.assertEqual(_upgrade(members, authority_line_actual=2)["authority_file_resolved"], "A/c")
            self.assertEqual(_upgrade(members, authority_line_end_actual=2)["authority_file_resolved"], "A/c")
            self.assertEqual(_upgrade(members, authority_line="L2")["authority_file_resolved"], "A/c")

            # Still rejected: no eligible member satisfies every supplied field.
            for no_member_top in (
                {"authority_line": 3},                               # out of bounds for both files
                {"authority_line": 500},
                {"authority_line": "1-500"},
                {"authority_line": 2, "authority_file": "A/b"},      # in bounds only for the member it contradicts
                {"authority_line": 1, "authority_file": "A/c"},
                {"authority_line_actual": 3},
                {"authority_line_end_actual": 3},
                {"authority_line": "2-2"},                           # no member cited that range
                {"authority_line": None},
                {"target_line": 2},                                  # T/a has one line
                {"target_line_actual": 2},
            ):
                with self.assertRaises(ValueError, msg=f"order {order_name} top={no_member_top!r}"):
                    _upgrade(members, **no_member_top)

            # Still rejected: globally malformed input, whichever member could otherwise have matched.
            for malformed_top in (
                {"authority_line": 0},
                {"authority_line": -2},
                {"authority_line": True},
                {"authority_line": 2.0},
                {"authority_line": [2]},
                {"authority_line": "2-1"},
                {"authority_line": "two"},
                {"authority_line": "+2"},
                {"authority_line": "2\u20132"},
                {"authority_line_actual": 0},
                {"authority_line_actual": True},
                {"authority_line_actual": "2-2"},
                {"authority_line_actual": "x"},
                {"authority_line_end_actual": 0},
                {"authority_line_end_actual": 2.0},
            ):
                with self.assertRaises(ValueError, msg=f"order {order_name} malformed top={malformed_top!r}"):
                    _upgrade(members, **malformed_top)

        # Without a corpus the same rule covers a citation only one member's check status can parse: the
        # 'bad line' member carries the unparseable text, the 'not found' member does not, in either order.
        f_base = {
            **m_b,
            "authority_line_actual": None, "cited": False,
        }
        f_bad = {
            **f_base, "authority_check": "bad line", "authority_line": "about 12",
            "authority_quote": "missing authority words one", "problems": ["bad authority line"],
        }
        f_nf = {
            **f_base, "authority_check": "not found", "authority_line": 1,
            "authority_quote": "missing authority words two", "problems": ["authority quote not found"],
        }
        for members in ([f_bad, f_nf], [f_nf, f_bad]):
            failed_row = CONTRACTS.upgrade_v1_finding_row(
                {"n": 1, "runs": ["r1", "r2"], "members": members, "authority_line": "about 12"}, section_roles=roles
            )
            self.assertEqual(
                (failed_row["verdict"], failed_row["authority_check"], failed_row["authority_line"]),
                ("failed", "bad line", None),
            )
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    {"n": 1, "runs": ["r1", "r2"], "members": members, "authority_line": "about 12",
                     "authority_check": "not found"},
                    section_roles=roles,
                )

    def test_round7_1c_lines_only_distance_needs_one_file_order_for_gap_and_extent(self):
        """Astra Round 6 #1C: a lines-only stored gap must fit ONE file ordering's gap and corpus-extent bounds."""
        schema_dir = HERE if os.path.exists(os.path.join(HERE, "checked-findings-v2.schema.json")) else ROOT
        with open(os.path.join(schema_dir, "checked-findings-v2.schema.json"), encoding="utf-8") as fh:
            chk_sc = json.load(fh)
        roles = {"T": "target", "A": "authority"}
        # Astra's fixture: 160 ASCII `x` appended to the authority line of the 125-byte fixture.
        a_quote = "auth \u03bb rule 123" + ("x" * 160)
        t_quote = "targ \u03bb c 123"
        prefix_285 = (
            "##### A #####\n===== FILE: A/b =====\n1: " + a_quote + "\n"
            "##### T #####\n===== FILE: T/a =====\n1: " + t_quote + "\n##### END #####\n"
        )
        self.assertEqual(len(prefix_285.encode("utf-8")), 285)
        corpus_291 = len((prefix_285 + "\nTASK\n").encode("utf-8"))
        self.assertEqual(corpus_291, 291)
        c_lines = CONTRACTS.index_corpus_file_lines(prefix_285)
        c_offs = CONTRACTS.index_corpus_line_byte_offsets(prefix_285)
        # Physical minimums: 22-byte headers, 180-byte numbered authority line, 17-byte numbered target line.
        self.assertEqual(len("===== FILE: A/b =====\n".encode("utf-8")), 22)
        self.assertEqual(len(("1: " + a_quote + "\n").encode("utf-8")), 180)
        self.assertEqual(len(("1: " + t_quote + "\n").encode("utf-8")), 17)
        m285 = {
            "n": 1,
            "target_file": "T/a", "target_line": 1, "target_quote": t_quote,
            "authority_file": "A/b", "authority_line": 1, "authority_quote": a_quote,
            "what": "claim one", "confidence": "high",
            "target_check": "exact", "target_line_actual": 1, "target_file_resolved": "T/a", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 1, "authority_file_resolved": "A/b", "authority_how": "",
            "cited": True, "problems": [],
        }

        def _lines_only(stored: Any, corpus_bytes: int | None, row: dict[str, Any] = m285, lines: Any = c_lines) -> dict[str, Any]:
            v2_row = CONTRACTS.upgrade_v1_finding_row(
                {**row, "distance_bytes": stored},
                section_roles=roles, corpus_lines=lines, corpus_bytes=corpus_bytes, prompt_tokens=100,
            )
            self.assertTrue(_stdlib_schema_valid(chk_sc, [v2_row]))
            return v2_row

        # Text and offsets measure 216 and reject the stored 100 (unchanged controls).
        measured = CONTRACTS.upgrade_v1_finding_row(
            m285, section_roles=roles, corpus_text=prefix_285, corpus_bytes=corpus_291, prompt_tokens=100
        )
        self.assertEqual(measured["distance_bytes"], 216)
        for src_kwargs in ({"corpus_text": prefix_285}, {"line_byte_offsets": c_offs, "corpus_lines": c_lines}):
            with self.assertRaises(ValueError):
                CONTRACTS.upgrade_v1_finding_row(
                    {**m285, "distance_bytes": 100},
                    section_roles=roles, corpus_bytes=corpus_291, prompt_tokens=100, **src_kwargs,
                )

        # Astra's literal reproduction: authority-first needs a gap >= 180 + 22 = 202; target-first needs
        # 22 + 100 + 180 = 302 corpus bytes > 291. Neither ordering holds, so lines-only must reject 100.
        with self.assertRaises(ValueError):
            _lines_only(100, corpus_291)

        # Positive controls: the true gap; the first gap authority-first allows; target-first once the corpus
        # is long enough for it; and no corpus length at all (only the gap bound applies).
        self.assertEqual((_lines_only(216, corpus_291)["distance_bytes"], _lines_only(216, corpus_291)["verdict"]), (216, "cited"))
        self.assertEqual(_lines_only(202, corpus_291)["distance_bytes"], 202)
        self.assertEqual(_lines_only(100, 302)["distance_bytes"], 100)
        self.assertEqual(_lines_only(100, None)["distance_bytes"], 100)
        # Boundaries on each side of both bounds.
        for bad_stored, bad_corpus in ((201, corpus_291), (100, 301), (38, corpus_291), (38, None), (291, corpus_291), (270, corpus_291)):
            with self.assertRaises(ValueError, msg=f"stored={bad_stored} corpus_bytes={bad_corpus}"):
                _lines_only(bad_stored, bad_corpus)
        self.assertEqual(_lines_only(39, 302)["distance_bytes"], 39)

        # Mirror image (long target line, short authority line): the feasible ordering swaps sides.
        a_short = "auth \u03bb rule 123"
        t_long = "targ \u03bb c 123" + ("y" * 160)
        prefix_mirror = (
            "##### A #####\n===== FILE: A/b =====\n1: " + a_short + "\n"
            "##### T #####\n===== FILE: T/a =====\n1: " + t_long + "\n##### END #####\n"
        )
        mirror_lines = CONTRACTS.index_corpus_file_lines(prefix_mirror)
        m_mirror = {**m285, "authority_quote": a_short, "target_quote": t_long}
        with self.assertRaises(ValueError):
            _lines_only(100, corpus_291, m_mirror, mirror_lines)
        mirror_measured = CONTRACTS.upgrade_v1_finding_row(
            m_mirror, section_roles=roles, corpus_text=prefix_mirror, corpus_bytes=corpus_291, prompt_tokens=100
        )["distance_bytes"]
        self.assertEqual(_lines_only(mirror_measured, corpus_291, m_mirror, mirror_lines)["distance_bytes"], mirror_measured)

    def test_round7_5_unnumbered_snap_window_keeps_verified_occurrence(self):
        """Astra Round 6 #5: unnumbered Snap windows select the verified occurrence, never silently the first copy."""
        q = "alpha text beta text"
        # Astra's literal reproduction: cited line 2, actual start 1, end 2.
        plain = q + " " + ("x" * 9_000) + " alpha text\nbeta text " + ("y" * 1_000)
        numbered = "1: " + plain.replace("\n", "\n2: ")
        self.assertEqual(
            CONTRACTS.find_normalized_char_span(numbered, q, start_line=1, end_line=2, cited_line=2), (9025, 9048)
        )
        self.assertEqual(plain[9022:9042], "alpha text\nbeta text")
        self.assertEqual(
            CONTRACTS.find_normalized_char_span(plain, q, start_line=1, end_line=2, cited_line=2), (9022, 9042)
        )
        self.assertEqual(CONTRACTS.find_normalized_char_span(plain, q, start_line=1, cited_line=2), (9022, 9042))
        self.assertEqual(CONTRACTS.find_normalized_char_span(plain, q, start_line=1, end_line=2), (9022, 9042))
        # "Removing the labels from the original 36-37 case": absolute line numbers do not matter, shape does.
        self.assertEqual(
            CONTRACTS.find_normalized_char_span(plain, q, start_line=36, end_line=37, cited_line=37), (9022, 9042)
        )
        self.assertEqual(CONTRACTS.find_normalized_char_span(plain, q, start_line=36, cited_line=37), (9022, 9042))

        # Parity with the numbered control for every selector combination (labels shift coordinates by the
        # `1: ` prefix, plus the `2: ` label inside a two-line span).
        for selectors in (
            {"start_line": 1, "end_line": 1},
            {"start_line": 1, "end_line": 1, "cited_line": 1},
            {"start_line": 1, "cited_line": 1},
            {"start_line": 1},
            {"start_line": 1, "cited_line": 2},
            {"start_line": 1, "end_line": 2},
            {"start_line": 1, "end_line": 2, "cited_line": 2},
        ):
            num_s, num_e = CONTRACTS.find_normalized_char_span(numbered, q, **selectors)
            plain_span = CONTRACTS.find_normalized_char_span(plain, q, **selectors)
            self.assertEqual(
                numbered[num_s:num_e].replace("\n2: ", "\n"), plain[plain_span[0] : plain_span[1]], msg=str(selectors)
            )
            self.assertEqual(plain_span[0], num_s - 3, msg=str(selectors))

        def _windows(win: str, end_arg: int | None, *, cited: int = 2, start: int = 1) -> list[str]:
            ex = CONTRACTS.SnapFindingExcerpt(
                tag="f001", finding_n=1, savant_claim="claim",
                target_file="T/a.md", target_cited_line=cited, target_actual_line=start,
                target_quote=q, target_window=win,
                authority_file="A/b.md", authority_cited_line=cited, authority_actual_line=start,
                authority_quote=q, authority_window=win,
                target_actual_end_line=end_arg, authority_actual_end_line=end_arg,
            )
            batch = json.loads(json.dumps(CONTRACTS.build_snap_triage_batches("Round7Snap", [ex])[0]))
            entry = batch["state"]["findings"]["f001"]
            return [entry["target_window"], entry["authority_window"]]

        # Both serialized windows keep the verified second occurrence (with its second line) and drop the
        # earlier copy, with an explicit end line and with an inferred one; the numbered control agrees.
        for end_arg in (2, None):
            for win_txt in _windows(plain, end_arg):
                self.assertLessEqual(len(win_txt), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
                self.assertIn("xx alpha text\nbeta text yy", win_txt, msg=f"end={end_arg}")
                self.assertNotIn("alpha text beta text xx", win_txt, msg=f"end={end_arg}")
            for win_txt in _windows(numbered, end_arg):
                self.assertIn("xx alpha text\n2: beta text yy", win_txt, msg=f"numbered end={end_arg}")
                self.assertNotIn("1: alpha text beta text xx", win_txt, msg=f"numbered end={end_arg}")
        # Positive control: when the verified occurrence IS the first single-line copy, it is the one kept.
        for win_txt in _windows(plain, 1, cited=1):
            self.assertTrue(win_txt.startswith("alpha text beta text xx"))
            self.assertNotIn("alpha text\nbeta text", win_txt)

        # Ambiguous mapping: identical copies on different physical lines cannot be anchored to a source line
        # without labels, so selection refuses instead of silently returning the earliest copy.
        two_single = q + " " + ("x" * 9_000) + "\n" + q + " " + ("y" * 1_000)
        two_double = "alpha text\nbeta text " + ("x" * 9_000) + " alpha text\nbeta text " + ("y" * 1_000)
        for ambiguous_win, sel in (
            (two_single, {"start_line": 1, "end_line": 1}),
            (two_single, {"start_line": 1, "end_line": 1, "cited_line": 1}),
            (two_single, {"start_line": 1, "cited_line": 1}),
            (two_single, {"start_line": 1}),
            (two_double, {"start_line": 1, "end_line": 2}),
            (two_double, {"start_line": 1, "end_line": 2, "cited_line": 2}),
            (plain, {"cited_line": 2}),
        ):
            with self.assertRaises(ValueError, msg=str(sel)):
                CONTRACTS.find_normalized_char_span(ambiguous_win, q, **sel)
        with self.assertRaises(ValueError):
            CONTRACTS.trim_snap_window(two_single, actual_line=1, actual_end_line=1, quote=q)
        with self.assertRaises(ValueError):
            _windows(two_double, 2)
        # The same copies WITH labels stay selectable (the label supplies the missing coordinate).
        two_single_numbered = "1: " + two_single.replace("\n", "\n2: ")
        second_copy = CONTRACTS.find_normalized_char_span(two_single_numbered, q, start_line=2, end_line=2)
        self.assertEqual(two_single_numbered[second_copy[0] : second_copy[1]], q)
        self.assertGreater(second_copy[0], 9_000)

        # Unchanged behaviour: a coordinate-free lookup returns the first occurrence; a lone occurrence is
        # returned whatever shape was requested; windows within the cap are returned verbatim; and an
        # unnumbered window whose quote is absent (or empty) still clips to the cap.
        self.assertEqual(CONTRACTS.find_normalized_char_span(two_single, q), (0, 20))
        lone = ("z" * 9_000) + " " + q + "\n" + ("y" * 1_000)
        self.assertEqual(CONTRACTS.find_normalized_char_span(lone, q, start_line=40, end_line=41), (9001, 9021))
        self.assertIn(q, CONTRACTS.trim_snap_window(lone, actual_line=40, quote=q))
        small_dup = q + "\n" + q
        self.assertEqual(CONTRACTS.trim_snap_window(small_dup, actual_line=1, actual_end_line=1, quote=q), small_dup)
        self.assertEqual(len(CONTRACTS.trim_snap_window("a" * 9_000, actual_line=3)), CONTRACTS.SNAP_EXCERPT_MAX_CHARS)
        self.assertEqual(
            len(CONTRACTS.trim_snap_window("a" * 9_000, actual_line=3, quote="zzz qqq")), CONTRACTS.SNAP_EXCERPT_MAX_CHARS
        )

@unittest.skipIf(DRIFTREAD is None, "driftread.py not in current directory (standalone contract check)")
class TestDriftreadV2Regressions(unittest.TestCase):
    """Red-to-Green functional regression tests against driftread implementation."""

    def test_reg01_merge_preserves_distinct_bugs_on_same_target_line(self):
        """BUG-01: Merging findings at same target line with DIFFERENT authority citations must NOT drop A23."""
        with tempfile.TemporaryDirectory() as tmp:
            prefix_txt = (
                "##### WASM_SPEC #####\n\n===== FILE: WASM_SPEC/valid/modules.rst =====\n"
                "1: Globals are validated sequentially without forward references.\n\n"
                "===== FILE: WASM_SPEC/valid/instructions.rst =====\n"
                "1: Constant expressions in table initialisers only admit imported globals.\n\n"
                "##### INTERPRETER #####\n\n===== FILE: INTERPRETER/exec.npk =====\n"
                "1: fn eval_const_expr(ctx: *ValidCtx) -> Result { allow_all_globals(ctx) }\n\n"
                "##### END #####\n"
            )
            task_txt = "TASK: check interpreter against spec.\n"
            combined = prefix_txt + "\n" + task_txt
            sha = hashlib.sha256(combined.encode("utf-8")).hexdigest()
            man = {
                "title": "nitwasm test",
                "corpus_sha256": sha,
                "corpus_bytes": len(combined.encode("utf-8")),
                "plants": 0,
                "sections": [
                    {
                        "name": "WASM_SPEC", "role": "authority", "source": "dir", "commit": None, "skipped_binary": 0,
                        "files": [
                            {"file": "WASM_SPEC/valid/modules.rst", "lines": 1, "sha256": "a" * 64},
                            {"file": "WASM_SPEC/valid/instructions.rst", "lines": 1, "sha256": "b" * 64},
                        ],
                    },
                    {
                        "name": "INTERPRETER", "role": "target", "source": "dir", "commit": None, "skipped_binary": 0,
                        "files": [{"file": "INTERPRETER/exec.npk", "lines": 1, "sha256": "c" * 64}],
                    },
                ],
            }
            r1 = os.path.join(tmp, "low1")
            r2 = os.path.join(tmp, "low2")
            out = os.path.join(tmp, "merged")
            os.makedirs(r1)
            os.makedirs(r2)
            for d in (r1, r2):
                with open(os.path.join(d, "corpus.md"), "w", encoding="utf-8") as fh:
                    fh.write(combined)
                with open(os.path.join(d, "corpus.prefix.md"), "w", encoding="utf-8") as fh:
                    fh.write(prefix_txt)
                with open(os.path.join(d, "corpus.task.md"), "w", encoding="utf-8") as fh:
                    fh.write(task_txt)
                with open(os.path.join(d, "manifest.json"), "w", encoding="utf-8") as fh:
                    json.dump(man, fh)
            with open(os.path.join(r1, "findings.json"), "w", encoding="utf-8") as fh:
                json.dump([{
                    "n": 1, "target_file": "INTERPRETER/exec.npk", "target_file_resolved": "INTERPRETER/exec.npk",
                    "target_line": 1, "target_line_actual": 1, "target_check": "exact",
                    "target_quote": "fn eval_const_expr(ctx: *ValidCtx) -> Result", "target_how": "",
                    "authority_file": "WASM_SPEC/valid/modules.rst", "authority_file_resolved": "WASM_SPEC/valid/modules.rst",
                    "authority_line": 1, "authority_line_actual": 1, "authority_check": "exact",
                    "authority_quote": "Globals are validated sequentially without forward references.", "authority_how": "",
                    "what": "Global initialiser allows forward global reference.", "confidence": "high",
                    "cited": True, "problems": [],
                }], fh)
            with open(os.path.join(r2, "findings.json"), "w", encoding="utf-8") as fh:
                json.dump([{
                    "n": 1, "target_file": "INTERPRETER/exec.npk", "target_file_resolved": "INTERPRETER/exec.npk",
                    "target_line": 1, "target_line_actual": 1, "target_check": "exact",
                    "target_quote": "fn eval_const_expr(ctx: *ValidCtx) -> Result", "target_how": "",
                    "authority_file": "WASM_SPEC/valid/instructions.rst", "authority_file_resolved": "WASM_SPEC/valid/instructions.rst",
                    "authority_line": 1, "authority_line_actual": 1, "authority_check": "exact",
                    "authority_quote": "Constant expressions in table initialisers only admit imported globals.", "authority_how": "",
                    "what": "Table initialiser admits defined global where spec allows only imported globals.",
                    "confidence": "high", "cited": True, "problems": [],
                }], fh)
            args = types.SimpleNamespace(out=out, dirs=[r1, r2])
            DRIFTREAD.merge(args)
            with open(os.path.join(out, "report.md"), encoding="utf-8") as fh:
                report_text = fh.read()
            self.assertIn("Table initialiser", report_text, "BUG-01: Marquee finding A23 was swallowed by merge()!")

    def test_reg02_parse_ignores_prose_brackets_and_unwraps_object(self):
        """BUG-02: Prose `[1]` before JSON array must not hijack _parse()."""
        raw = (
            "Preliminary note [1] covering sections [1, 2]:\n"
            '[{"target_file":"G/G.md","target_line":4,"target_quote":"replies with a NAK",'
            '"authority_file":"S/S.md","authority_line":3,"authority_quote":"never replies",'
            '"what":"NAK forbidden","confidence":"high"}]'
        )
        parsed = DRIFTREAD._parse(raw)
        self.assertEqual(len(parsed), 1)
        self.assertIsInstance(parsed[0], dict)
        self.assertEqual(parsed[0]["target_file"], "G/G.md")

    def test_reg04_multiline_quote_across_blank_line(self):
        """BUG-03: Multi-line quotes spanning a blank paragraph break must match."""
        fobj = DRIFTREAD._File(["First rule sentence here.", "", "Second rule sentence here."])
        hits = fobj.find("First rule sentence here.\n\nSecond rule sentence here.", False)
        self.assertTrue(hits, "BUG-03: Multi-line quote across blank line returned no hits!")

    def test_reg07_diagnose_catches_mid_json_length_truncation(self):
        """BUG-05: finish_reason=='length' with partial truncated JSON must NOT diagnose as None."""
        meta = {"error": None, "finish_reason": "length", "done_seen": True, "seconds": 412.0}
        partial_answer = '[{"target_file": "DOC/a.md", "target_line": 12, "target_quo'
        diag = DRIFTREAD._diagnose(meta, partial_answer)
        self.assertIsNotNone(diag, "BUG-05: Truncated mid-JSON length cutoff slipped past _diagnose()!")

    def test_reg09_short_quote_resolves_filename_first(self):
        """BUG-06: Short quote with abbreviated filename must still resolve file section cleanly."""
        files = {"DOCUMENTATION/README.md": DRIFTREAD._File(["Only values without debug info use opaque."])}
        loc = DRIFTREAD._locate(files, "README.md", 1, "Only values")
        self.assertEqual(loc["file"], "DOCUMENTATION/README.md")

    def test_reg11_string_line_range_parsed_cleanly(self):
        """BUG-07: Line cited as '10-12' or 'l.10' must parse to 10 instead of reporting 'far'."""
        self.assertEqual(DRIFTREAD._as_int("10-12"), 10)
        self.assertEqual(DRIFTREAD._as_int("l.10"), 10)

    def test_reg13_merged_report_preserves_planted_fault_warning_banner(self):
        """BUG-09: Merged report on a planted corpus must display the PLANTED warning at the top."""
        with tempfile.TemporaryDirectory() as tmp:
            prefix_txt = (
                "##### SPEC #####\n\n===== FILE: SPEC/s.md =====\n1: Max retries is three.\n\n"
                "##### DOC #####\n\n===== FILE: DOC/a.md =====\n1: Max retries is five.\n\n##### END #####\n"
            )
            task_txt = "TASK: check doc against spec.\n"
            combined = prefix_txt + "\n" + task_txt
            sha = hashlib.sha256(combined.encode("utf-8")).hexdigest()
            man = {
                "title": "planted test",
                "corpus_sha256": sha,
                "corpus_bytes": len(combined.encode("utf-8")),
                "plants": 1,
                "sections": [
                    {
                        "name": "SPEC", "role": "authority", "source": "dir", "commit": None, "skipped_binary": 0,
                        "files": [{"file": "SPEC/s.md", "lines": 1, "sha256": "d" * 64}],
                    },
                    {
                        "name": "DOC", "role": "target", "source": "dir", "commit": None, "skipped_binary": 0,
                        "files": [{"file": "DOC/a.md", "lines": 1, "sha256": "e" * 64}],
                    },
                ],
            }
            r1 = os.path.join(tmp, "r1")
            out = os.path.join(tmp, "merged")
            os.makedirs(r1)
            with open(os.path.join(r1, "corpus.md"), "w", encoding="utf-8") as fh:
                fh.write(combined)
            with open(os.path.join(r1, "corpus.prefix.md"), "w", encoding="utf-8") as fh:
                fh.write(prefix_txt)
            with open(os.path.join(r1, "corpus.task.md"), "w", encoding="utf-8") as fh:
                fh.write(task_txt)
            with open(os.path.join(r1, "manifest.json"), "w", encoding="utf-8") as fh:
                json.dump(man, fh)
            with open(os.path.join(r1, "key.json"), "w", encoding="utf-8") as fh:
                json.dump([{"file": "DOC/a.md", "line": 1, "planted": "five", "true": "three", "note": ""}], fh)
            with open(os.path.join(r1, "findings.json"), "w", encoding="utf-8") as fh:
                json.dump([], fh)
            DRIFTREAD.merge(types.SimpleNamespace(out=out, dirs=[r1]))
            with open(os.path.join(out, "report.md"), encoding="utf-8") as fh:
                rep = fh.read()
            self.assertIn("PLANTED", rep, "BUG-09: Merged report omitted PLANTED warning banner!")


if __name__ == "__main__":
    unittest.main()
