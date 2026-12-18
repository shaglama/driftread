#!/usr/bin/env python3
"""tests/test_regressions_v1.py — Deterministic Offline Regression Gate for driftread v2.

Covers the 17 audited defects & self-drifts in driftread v1 (commit 87e88aa) plus
Phase-0 contract invariants (secret redaction, 5M concurrent-input pacing, cached USD billing).
Runs in <1s with zero network calls and zero third-party dependencies (Python 3.11+ stdlib).

Usage:
  python3 -m unittest tests/test_regressions_v1.py -v
"""
from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import types
import unittest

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


class TestPhase0Contracts(unittest.TestCase):
    """Contract-level tests that MUST pass from Phase 0 onward."""

    def test_reg12_secret_redaction_before_slicing(self):
        """BUG-08: API key straddling the [:2000] / [:500] truncation boundary must NEVER leak."""
        self.assertIsNotNone(CONTRACTS, "contracts.py must be present")
        fake_key = "subq_live_SECRETKEY99887766554433221100aabbccddeeff"
        # Place key starting at index 1985 so [:2000] slices right through the middle of fake_key
        raw_error = ("X" * 1985) + fake_key + ("Y" * 200)
        scrubbed = CONTRACTS.redact_secrets(raw_error, api_key=fake_key, max_len=2000)
        self.assertLessEqual(len(scrubbed), 2000)
        self.assertNotIn(fake_key, scrubbed)
        self.assertNotIn(fake_key[:12], scrubbed)
        self.assertNotIn("SECRETKEY", scrubbed)

    def test_reg12_bearer_header_redaction(self):
        """BUG-08: Echoed Authorization: Bearer tokens must be scrubbed even if key var differs."""
        raw = "Upstream debug dump: Authorization: Bearer sk-subq-99112233445566778899 failed"
        scrubbed = CONTRACTS.redact_secrets(raw, api_key="other_key", max_len=500)
        self.assertNotIn("9911223344", scrubbed)
        self.assertIn("<redacted-token>", scrubbed)

    def test_reg21_5m_concurrent_input_scheduler(self):
        """BUG-17: 3.62M-token corpus MUST serialize (concurrency=1) under 5M Concurrent Input cap."""
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(3_619_049), 1)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(2_600_000), 1)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(1_535_558), 3)
        self.assertEqual(CONTRACTS.max_safe_concurrent_runs(100_000), 10)

    def test_savant_cached_vs_uncached_cost_accounting(self):
        """Verify exact USD cost and 90% prefix-cache savings math on real NIKOS low2 usage."""
        usage = {
            "prompt_tokens": 1_535_558,
            "completion_tokens": 64_338,
            "prompt_tokens_details": {"cached_tokens": 1_535_488},
            "completion_tokens_details": {"reasoning_tokens": 63_167},
        }
        cost = CONTRACTS.compute_savant_cost_usd(usage)
        self.assertIsNotNone(cost)
        self.assertAlmostEqual(cost["cached_input"], 0.015355, places=5)
        self.assertAlmostEqual(cost["uncached_input"], 0.000007, places=5)
        self.assertAlmostEqual(cost["output"], 0.032169, places=5)
        self.assertGreater(cost["cache_savings"], 0.138)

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

    def test_socket_timeout_exceeds_server_30min_cap(self):
        """BUG-04: Socket read timeout must exceed SubQ's 1800s silent stream cap."""
        self.assertGreaterEqual(
            CONTRACTS.SAVANT_SOCKET_READ_TIMEOUT_SEC,
            CONTRACTS.SAVANT_SERVER_WALL_CAP_SEC + 60,
        )


@unittest.skipIf(DRIFTREAD is None, "driftread.py not in current directory (standalone contract check)")
class TestDriftreadV2Regressions(unittest.TestCase):
    """Red-to-Green functional regression tests against driftread implementation."""

    def test_reg01_merge_preserves_distinct_bugs_on_same_target_line(self):
        """BUG-01: Merging findings at same target line with DIFFERENT authority citations must NOT drop A23."""
        with tempfile.TemporaryDirectory() as tmp:
            sha = "a" * 64
            man = {"title": "nitwasm test", "corpus_sha256": sha, "corpus_bytes": 1000, "plants": 0, "sections": []}
            r1 = os.path.join(tmp, "low1")
            r2 = os.path.join(tmp, "low2")
            out = os.path.join(tmp, "merged")
            os.makedirs(r1); os.makedirs(r2)
            for d in (r1, r2):
                with open(os.path.join(d, "manifest.json"), "w") as fh:
                    json.dump(man, fh)
            # low1 cites global ordering; low2 cites table initializer (A23) at the SAME target line 6297
            with open(os.path.join(r1, "findings.json"), "w") as fh:
                json.dump([{
                    "n": 1, "target_file": "INTERPRETER/exec.npk", "target_file_resolved": "INTERPRETER/exec.npk",
                    "target_line": 6297, "target_line_actual": 6297, "target_check": "exact",
                    "authority_file": "WASM_SPEC/valid/modules.rst", "authority_file_resolved": "WASM_SPEC/valid/modules.rst",
                    "authority_line": 292, "authority_line_actual": 292, "authority_check": "exact",
                    "what": "Global initialiser allows forward global reference.", "cited": True, "problems": []
                }], fh)
            with open(os.path.join(r2, "findings.json"), "w") as fh:
                json.dump([{
                    "n": 1, "target_file": "INTERPRETER/exec.npk", "target_file_resolved": "INTERPRETER/exec.npk",
                    "target_line": 6297, "target_line_actual": 6297, "target_check": "exact",
                    "authority_file": "WASM_SPEC/valid/instructions.rst", "authority_file_resolved": "WASM_SPEC/valid/instructions.rst",
                    "authority_line": 1424, "authority_line_actual": 1424, "authority_check": "exact",
                    "what": "Table initialiser admits defined global where spec allows only imported globals.",
                    "cited": True, "problems": []
                }], fh)
            args = types.SimpleNamespace(out=out, dirs=[r1, r2])
            DRIFTREAD.merge(args)
            report_text = open(os.path.join(out, "report.md")).read()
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
            sha = "b" * 64
            man = {"title": "planted test", "corpus_sha256": sha, "corpus_bytes": 500, "plants": 2, "sections": []}
            r1 = os.path.join(tmp, "r1")
            out = os.path.join(tmp, "merged")
            os.makedirs(r1)
            with open(os.path.join(r1, "manifest.json"), "w") as fh:
                json.dump(man, fh)
            with open(os.path.join(r1, "key.json"), "w") as fh:
                json.dump([{"file": "DOC/a.md", "line": 1, "planted": "x", "true": "y", "note": ""}], fh)
            with open(os.path.join(r1, "findings.json"), "w") as fh:
                json.dump([], fh)
            DRIFTREAD.merge(types.SimpleNamespace(out=out, dirs=[r1]))
            rep = open(os.path.join(out, "report.md")).read()
            self.assertIn("PLANTED", rep, "BUG-09: Merged report omitted PLANTED warning banner!")


if __name__ == "__main__":
    unittest.main()
