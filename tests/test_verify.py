#!/usr/bin/env python3
"""tests/test_verify.py — Unit, Regression & Historical Replay Suite for driftlib/verify.py (Track C).

Covers:
  - Frozen `driftlib/contracts.py` SHA-256 integrity & stdlib-only AST import check.
  - BUG-02 (parser half): REG-02, REG-03, fenced blocks, prose `[1]` immunity, empty/malformed arrays.
  - BUG-03: REG-04, REG-05, blank-line & Markdown divider `***` multi-line spans, >1000 occurrence parity.
  - BUG-06: REG-09, REG-10, file-first resolution, 8..11-char `short-exact`, NFKC length expansion, no bogus `None section`.
  - BUG-07: REG-11, closed line/range grammar (`103-105`, `l.216`, `10..12`), span-aware `line_offset`.
  - BUG-13: REG-17, rST `:role:`, Markdown `[label](url)`, and inline HTML `<tag>` stripping (`loose:markup`).
  - BUG-16 (verdict half) & Governing Rulings 1 & 2:
      * 3-tier verdicts (`cited`, `relocated`, `failed`), role-violation diagnostics across all statuses.
      * Past-EOF raw integer erasure (`cited > n_lines` -> `cited = None`, 4-outcome matrix).
      * Range upper-endpoint handling (`"5-500"` start governs; `"500-600"` past-EOF start -> Ruling 1).
      * Extra `REG-20` stimulus (`16,000`-line file, `63` `CONT` breadcrumbs, `l.15245` cited at `l.24245` -> `"relocated"`).
      * Exact UTF-8 `distance_bytes` and whole-prompt density vs fallback `distance_tokens`.
      * Historical replay: `nitpick-2026-12-12-run1` (`l.24245 -> l.15245`), `nitpick-2026-12-12-run4-max`
        (`l.23245 -> l.15245`), `nikos-2026-12-15-low2` (`"Only values"`), and the invented `"macro"` quote failure.
      * CLI exit codes (`0`, `1` on bad JSON/SHA/tampering, `2` on `--fail-on-cited`).
"""
from __future__ import annotations

import ast
import contextlib
import hashlib
import io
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
REPO_ROOT = os.path.dirname(HERE)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)

from driftlib import contracts as C  # noqa: E402
from driftlib import verify as V  # noqa: E402

EXPECTED_CONTRACTS_SHA256 = "df5ea8834877e4b4ffd838bc406e367578e7f2e200b0ecaf5b9d9766c3bda353"

_OPTIONAL_SCHEMA_CANDIDATES = (
    os.path.join(REPO_ROOT, "schemas", "checked-findings-v2.schema.json"),
    os.path.join(REPO_ROOT, "checked-findings-v2.schema.json"),
    "/home/ai/gemini/drive/gemini-build/driftread-contest-plan-v7/checked-findings-v2.schema.json",
)


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _load_checked_schema_if_present() -> dict[str, Any] | None:
    for candidate in _OPTIONAL_SCHEMA_CANDIDATES:
        if os.path.exists(candidate):
            with open(candidate, encoding="utf-8") as fh:
                return json.load(fh)
    return None


CHECKED_SCHEMA = _load_checked_schema_if_present()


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


def _build_corpus_prefix(
    sections: list[tuple[str, str, list[tuple[str, list[str]]]]],
    *,
    breadcrumbs: bool = True,
) -> str:
    """Build a valid v2 `corpus.prefix.md` string with optional 250-line `===== CONT:` anchors."""
    chunks: list[str] = []
    for sec_name, _role, sec_files in sections:
        chunks.append(f"##### {sec_name} #####\n\n")
        for fid, lines in sec_files:
            chunks.append(f"===== FILE: {fid} =====\n")
            n_total = len(lines)
            use_cont = breadcrumbs and n_total > C.BREADCRUMB_MIN_FILE_LINES
            for idx, ln in enumerate(lines, 1):
                if use_cont and idx > 1 and (idx - 1) % C.BREADCRUMB_INTERVAL_LINES == 0:
                    end_blk = min(n_total, idx + C.BREADCRUMB_INTERVAL_LINES - 1)
                    chunks.append(f"===== CONT: {fid} (lines {idx}..{end_blk} of {n_total}) =====\n")
                if ln:
                    chunks.append(f"{idx}: {ln}\n")
                else:
                    chunks.append(f"{idx}:\n")
            chunks.append("\n")
    chunks.append("##### END #####\n")
    return "".join(chunks)


def _write_run_dir(
    dir_: str,
    sections: list[tuple[str, str, list[tuple[str, list[str]]]]],
    answer_text: str,
    *,
    title: str = "Verify Test Corpus",
    plants: int = 0,
    breadcrumbs: bool = True,
    prompt_tokens: int | None = 10_000,
    corpus_bytes_override: int | None = None,
    write_meta: bool = True,
) -> tuple[dict[str, str], dict[str, list[str]]]:
    os.makedirs(os.path.join(dir_, "out"), exist_ok=True)
    prefix_txt = _build_corpus_prefix(sections, breadcrumbs=breadcrumbs)
    task_txt = "TASK: find contradictions.\n"
    combined_txt = prefix_txt + "\n" + task_txt

    p_bytes = prefix_txt.encode("utf-8")
    t_bytes = task_txt.encode("utf-8")
    c_bytes = combined_txt.encode("utf-8")
    p_sha = hashlib.sha256(p_bytes).hexdigest()
    t_sha = hashlib.sha256(t_bytes).hexdigest()
    c_sha = hashlib.sha256(c_bytes).hexdigest()

    spans = C.index_corpus_file_byte_spans(prefix_txt)
    man_sections: list[dict[str, Any]] = []
    roles: dict[str, str] = {}
    for sec_name, role, sec_files in sections:
        roles[sec_name] = role
        f_entries: list[dict[str, Any]] = []
        for fid, lines in sec_files:
            f_sha = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
            bs, be = spans[fid]
            f_entries.append(
                {
                    "file": fid,
                    "repo_relpath": fid.split("/", 1)[1],
                    "lines": len(lines),
                    "sha256": f_sha,
                    "prefix_byte_start": bs,
                    "prefix_byte_end": be,
                }
            )
        man_sections.append(
            {
                "name": sec_name,
                "role": role,
                "source": "dir",
                "commit": None,
                "skipped_binary": 0,
                "files": f_entries,
            }
        )

    recorded_c_bytes = corpus_bytes_override if corpus_bytes_override is not None else len(c_bytes)
    est_tok = min(C.SAVANT_WINDOW_TOKENS, max(1, round(len(c_bytes) / C.BYTES_PER_SAVANT_TOKEN)))
    manifest: dict[str, Any] = {
        "schema_version": 2,
        "title": title,
        "breadcrumb_interval": C.BREADCRUMB_INTERVAL_LINES if breadcrumbs else 0,
        "corpus_bytes": recorded_c_bytes,
        "corpus_sha256": c_sha,
        "prefix_bytes": len(p_bytes),
        "prefix_sha256": p_sha,
        "task_sha256": t_sha,
        "est_tokens": est_tok,
        "max_concurrent_runs_5m_pool": C.max_safe_concurrent_runs(est_tok),
        "plants": plants,
        "sections": man_sections,
    }
    if corpus_bytes_override is None:
        C.validate_manifest_v2_invariants(manifest)

    with open(os.path.join(dir_, "corpus.prefix.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(prefix_txt)
    with open(os.path.join(dir_, "corpus.task.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(task_txt)
    with open(os.path.join(dir_, "corpus.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(combined_txt)
    with open(os.path.join(dir_, "manifest.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(manifest, fh, indent=1)
    with open(os.path.join(dir_, "out", "answer.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write(answer_text)

    if write_meta:
        usage = (
            {
                "prompt_tokens": prompt_tokens,
                "completion_tokens": 120,
                "total_tokens": prompt_tokens + 120,
            }
            if prompt_tokens is not None
            else None
        )
        meta = {
            "model": C.SAVANT_MODEL_DEFAULT,
            "effort": "low",
            "corpus_sha256": c_sha,
            "prefix_sha256": p_sha,
            "usage": usage,
            "seconds": 12.4,
            "finish_reason": "stop",
            "done_seen": True,
        }
        with open(os.path.join(dir_, "out", "meta.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(meta, fh, indent=1)

    return roles, C.index_corpus_file_lines(prefix_txt)


def _run_check_quiet(dir_: str, **flags: Any) -> tuple[int, list[dict[str, Any]], str, str]:
    ns = types.SimpleNamespace(
        dir=dir_,
        fail_on_cited=flags.get("fail_on_cited", False),
        sarif=flags.get("sarif", False),
        github=flags.get("github", False),
        no_html=flags.get("no_html", False),
    )
    out_buf = io.StringIO()
    err_buf = io.StringIO()
    with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
        rc = V.check(ns)
    findings_path = os.path.join(dir_, "findings.json")
    rows = json.loads(_read_text(findings_path)) if os.path.exists(findings_path) else []
    return rc, rows, out_buf.getvalue(), err_buf.getvalue()


class TestTrackCVerify(unittest.TestCase):
    """Comprehensive verification suite for `driftlib/verify.py`."""

    def _assert_valid_checked_rows(
        self,
        rows: list[dict[str, Any]],
        roles: dict[str, str],
        corpus_lines: dict[str, list[str]],
    ) -> None:
        for row in rows:
            C.validate_checked_finding_v2_invariants(row, section_roles=roles, corpus_lines=corpus_lines)
        if CHECKED_SCHEMA is not None:
            self.assertTrue(_stdlib_schema_valid(CHECKED_SCHEMA, rows, strict_python_int=True))

    # ------------------------------------------------------------------
    # 0. Frozen Contract Integrity & Stdlib-Only AST Hygiene
    # ------------------------------------------------------------------

    def test_frozen_contracts_sha256_and_stdlib_only_imports(self) -> None:
        contracts_path = os.path.join(REPO_ROOT, "driftlib", "contracts.py")
        with open(contracts_path, "rb") as fh:
            digest = hashlib.sha256(fh.read()).hexdigest()
        self.assertEqual(digest, EXPECTED_CONTRACTS_SHA256)

        verify_path = os.path.join(REPO_ROOT, "driftlib", "verify.py")
        with open(verify_path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=verify_path)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".", 1)[0]
                    self.assertIn(top, sys.stdlib_module_names | {"driftlib"})
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0 and node.module is not None:
                    top = node.module.split(".", 1)[0]
                    self.assertIn(top, sys.stdlib_module_names | {"driftlib"})

    # ------------------------------------------------------------------
    # 1. BUG-02 (Parser Half): REG-02, REG-03 & Adversarial _parse Cases
    # ------------------------------------------------------------------

    def test_reg02_parse_ignores_prose_brackets(self) -> None:
        """REG-02 (BUG-02): Prose `Note [1]: checked sections [1, 2]` must not hijack `_parse()`."""
        raw = (
            "Note [1]: checked sections [1, 2]\n"
            '[{"target_file":"DOCUMENTATION/guide.md","target_line":4,'
            '"target_quote":"replies with a NAK","authority_file":"SPEC/proto.md",'
            '"authority_line":3,"authority_quote":"never replies",'
            '"what":"NAK forbidden","confidence":"high"}]'
        )
        parsed = V._parse(raw)
        self.assertEqual(len(parsed), 1)
        self.assertIsInstance(parsed[0], dict)
        self.assertEqual(parsed[0]["target_file"], "DOCUMENTATION/guide.md")

    def test_reg03_parse_unwraps_structured_findings_object(self) -> None:
        """REG-03 (BUG-02): Structured output `{"findings": [...]}` unwraps cleanly."""
        payload = {
            "findings": [
                {
                    "target_file": "DOC/a.md",
                    "target_line": 12,
                    "target_quote": "Max retries is five.",
                    "authority_file": "SPEC/s.md",
                    "authority_line": 8,
                    "authority_quote": "Max retries is three.",
                    "what": "Retry limit drifted from 3 to 5.",
                    "confidence": "high",
                }
            ]
        }
        parsed = V._parse(json.dumps(payload))
        self.assertEqual(parsed, payload["findings"])
        self.assertEqual(V._parse('{"findings": []}'), [])

    def test_parse_fenced_blocks_decoy_snippets_and_errors(self) -> None:
        # Prose brackets + C++ braces + fenced structured findings
        fenced_answer = (
            "Reviewed footnotes [1] and [2, 3]. In C++ `if (ok) { return 0; }`.\n\n"
            "```json\n"
            '{"findings": [{"target_file": "DOC/x.md", "target_line": 1, "target_quote": "arr [1, 2]", '
            '"authority_file": "SPEC/y.md", "authority_line": 2, "authority_quote": "arr [3, 4]", '
            '"what": "mismatch", "confidence": "medium"}]}\n'
            "```\n"
            "Trailing summary [4]."
        )
        res = V._parse(fenced_answer)
        self.assertEqual(len(res), 1)
        self.assertEqual(res[0]["target_file"], "DOC/x.md")

        # Prose `[1]` followed by fenced empty `[]` (0 findings under --no-structured)
        zero_fenced = "Note [1]: checked sections [1, 2], no drift found.\n```json\n[]\n```\n"
        self.assertEqual(V._parse(zero_fenced), [])

        # Prose `[1]` followed by unfenced `{"findings": []}`
        zero_wrapped = 'Note [1]: checked sections [1, 2].\n{"findings": []}'
        self.assertEqual(V._parse(zero_wrapped), [])

        # Decoy fenced non-finding array `[1, 2, 3]` followed by real unfenced findings array
        decoy_then_real = (
            "Example config list:\n```json\n[1, 2, 3]\n```\nActual result:\n"
            '[{"target_file": "DOC/real.md", "target_line": 9, "target_quote": "alpha beta gamma", '
            '"authority_file": "SPEC/real.md", "authority_line": 4, "authority_quote": "delta epsilon zeta", '
            '"what": "real finding", "confidence": "high"}]'
        )
        parsed_real = V._parse(decoy_then_real)
        self.assertEqual(len(parsed_real), 1)
        self.assertEqual(parsed_real[0]["target_file"], "DOC/real.md")

        # Invalid / truncated inputs raise ValueError
        for bad in (
            "",
            "   \n  ",
            "No JSON anywhere in this prose.",
            '{"error": "upstream timeout"}',
            '{"findings": "not-a-list"}',
            '[{"target_file": "DOC/a.md", "target_quo',
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    V._parse(bad)

    # ------------------------------------------------------------------
    # 2. BUG-03: REG-04, REG-05, Blank-Line & Divider Spans
    # ------------------------------------------------------------------

    def test_reg04_multiline_quote_across_blank_line_and_end_line_offset(self) -> None:
        """REG-04 (BUG-03): Blank line between l.10 and l.12 yields `[(10, 12)]` and `exact` at cited `line=12`."""
        lines = [f"Header filler line {i}." for i in range(1, 10)]
        lines.append("First paragraph normative sentence here.")   # l.10
        lines.append("")                                           # l.11 (blank line)
        lines.append("Second paragraph normative sentence here.")  # l.12
        lines.extend(f"Trailing footer line {i}." for i in range(13, 18))  # l.13..17

        fobj = V._File(lines)
        quote = "First paragraph normative sentence here.\n\nSecond paragraph normative sentence here."
        hits = fobj.find(quote, False)
        self.assertEqual(hits, [(10, 12)])
        self.assertEqual(hits, C.find_quote_spans_in_lines(lines, quote, "strict"))

        files = {"DOC/guide.md": fobj}
        for cited_ln in (10, 11, 12, 15):  # offsets 0, 0, 0, 3 -> all exact
            loc = V._locate(files, "DOC/guide.md", cited_ln, quote)
            self.assertEqual(loc["status"], "exact")
            self.assertEqual((loc["line"], loc["end_line"]), (10, 12))
            self.assertEqual(loc["file"], "DOC/guide.md")

        loc_near = V._locate(files, "DOC/guide.md", 16, quote)  # offset 4 from end_line=12 -> near
        self.assertEqual(loc_near["status"], "near")

    def test_reg05_markdown_divider_collapsed_under_loose_mode(self) -> None:
        """REG-05 (BUG-03): Markdown divider `***` on l.5 collapses cleanly under `loose=True` across l.4..6."""
        lines = [
            "Line one.",
            "Line two.",
            "Line three.",
            "Rule before thematic break.",  # l.4
            "***",                          # l.5 (normalizes to "" under loose)
            "Rule after thematic break.",   # l.6
            "Line seven.",
        ]
        fobj = V._File(lines)
        quote = "Rule before thematic break. Rule after thematic break."
        self.assertEqual(fobj.find(quote, False), [])
        self.assertEqual(fobj.find(quote, True), [(4, 6)])

        loc = V._locate({"SPEC/rules.md": fobj}, "SPEC/rules.md", 5, quote)
        self.assertEqual(loc.status, "exact")
        self.assertEqual((loc.line, loc.end_line), (4, 6))
        self.assertEqual(loc.how, "loose")

    def test_file_find_no_1000_hit_cap_and_same_line_multi_occurrence(self) -> None:
        """`_File.find` matches `contracts.find_quote_spans_in_lines` past 1,000 occurrences and on same-line repeats."""
        lines = ["repeated token alpha"] * 1205
        fobj = V._File(lines)
        hits = fobj.find("repeated token alpha", False)
        self.assertEqual(len(hits), 1205)
        self.assertEqual(hits[-1], (1205, 1205))
        self.assertEqual(hits, C.find_quote_spans_in_lines(lines, "repeated token alpha", "strict"))

        # Two occurrences on a single line -> len(hits) == 2 (not unique, cannot relocate!)
        dup_line = ["unique twenty char phrase and again unique twenty char phrase"] + ["filler"] * 100
        dup_files = {"SPEC/s.md": V._File(dup_line)}
        loc = V._locate(dup_files, "SPEC/s.md", 80, "unique twenty char phrase")
        self.assertEqual(loc.status, "far_ambiguous")

    # ------------------------------------------------------------------
    # 3. BUG-06: REG-09, REG-10, File-First Resolution & Short-Exact Rules
    # ------------------------------------------------------------------

    def test_reg09_short_quote_resolves_filename_first_and_verifies_short_exact(self) -> None:
        """REG-09 (BUG-06): `README.md` l.36 `'Only values'` (11 chars) resolves file first and certifies `short-exact`."""
        doc_lines = [f"Intro line {i}." for i in range(1, 36)]
        doc_lines.append("Only values without debug info use opaque pointers.")  # l.36
        impl_lines = ["  return ar::OpaqueType::create(this->_context);"]        # l.1

        with tempfile.TemporaryDirectory() as tmp:
            answer = json.dumps(
                {
                    "findings": [
                        {
                            "target_file": "README.md",
                            "target_line": 36,
                            "target_quote": "Only values",
                            "authority_file": "type.cpp",
                            "authority_line": 1,
                            "authority_quote": "return ar::OpaqueType::create(this->_context);",
                            "what": "Importer returns opaque pointee even with debug info present.",
                            "confidence": "high",
                        }
                    ]
                }
            )
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("IMPLEMENTATION", "authority", [("IMPLEMENTATION/frontend/type.cpp", impl_lines)]),
                    ("DOCUMENTATION", "target", [("DOCUMENTATION/README.md", doc_lines)]),
                ],
                answer,
            )
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self.assertEqual(len(rows), 1)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            r = rows[0]
            self.assertEqual(r["target_file_resolved"], "DOCUMENTATION/README.md")
            self.assertEqual(r["target_check"], "exact")
            self.assertEqual(r["target_how"], "short-exact")
            self.assertEqual((r["target_line_actual"], r["target_line_end_actual"]), (36, 36))
            self.assertEqual(r["verdict"], "cited")
            self.assertTrue(r["cited"])
            self.assertTrue(r["verified_quote"])
            self.assertEqual(r["problems"], [])

    def test_reg10_short_unmatched_quote_resolves_file_without_none_section_bug(self) -> None:
        """REG-10 (BUG-06): Unmatched 11-char and <8-char quotes on `README.md` resolve file cleanly with zero `None section`."""
        doc_lines = [f"Doc line {i}." for i in range(1, 40)]
        spec_lines = ["Authority specification rule statement here."]

        with tempfile.TemporaryDirectory() as tmp:
            answer = json.dumps(
                {
                    "findings": [
                        {
                            "target_file": "README.md",
                            "target_line": 36,
                            "target_quote": "invented11c",
                            "authority_file": "SPEC/rule.md",
                            "authority_line": 1,
                            "authority_quote": "Authority specification rule statement here.",
                            "what": "11-char invented quote test.",
                            "confidence": "low",
                        },
                        {
                            "target_file": "README.md",
                            "target_line": 36,
                            "target_quote": "tiny7ch",
                            "authority_file": "SPEC/rule.md",
                            "authority_line": 1,
                            "authority_quote": "Authority specification rule statement here.",
                            "what": "7-char too-short quote test.",
                            "confidence": "low",
                        },
                        {
                            "target_file": "MISSING.md",
                            "target_line": 1,
                            "target_quote": "tiny7ch",
                            "authority_file": "SPEC/rule.md",
                            "authority_line": 1,
                            "authority_quote": "Authority specification rule statement here.",
                            "what": "Missing file with short quote test.",
                            "confidence": "low",
                        },
                    ]
                }
            )
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("SPEC", "authority", [("SPEC/rule.md", spec_lines)]),
                    ("DOCUMENTATION", "target", [("DOCUMENTATION/README.md", doc_lines)]),
                ],
                answer,
            )
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            self.assertEqual(rows[0]["target_file_resolved"], "DOCUMENTATION/README.md")
            self.assertEqual(rows[0]["target_check"], "not found")
            self.assertEqual(rows[0]["problems"], ["target quote not found"])

            self.assertEqual(rows[1]["target_file_resolved"], "DOCUMENTATION/README.md")
            self.assertEqual(rows[1]["target_check"], "too short")
            self.assertEqual(rows[1]["problems"], ["target quote too short"])

            self.assertIsNone(rows[2]["target_file_resolved"])
            self.assertEqual(rows[2]["target_check"], "no such file")
            self.assertEqual(rows[2]["problems"], ["target quote no such file"])

            for r in rows:
                for p in r["problems"]:
                    self.assertNotIn("None section", p)

    def test_short_quote_offset_boundaries_and_nfkc_ellipsis_expansion(self) -> None:
        """6-char `'abcde…'` expands to 8 loose chars `'abcde...'`: exact at offset <=1, too short at offset >=2."""
        lines = ["line1", "line2", "abcde...", "line4", "line5", "line6"]
        files = {"DOC/a.md": V._File(lines)}

        for ok_line in (2, 3, 4):  # offset 1, 0, 1
            loc = V._locate(files, "DOC/a.md", ok_line, "abcde\u2026")
            self.assertEqual(loc.status, "exact")
            self.assertEqual(loc.how, "short-exact")
            self.assertEqual(loc.line, 3)

        loc_off2 = V._locate(files, "DOC/a.md", 5, "abcde\u2026")  # offset 2 -> too short
        self.assertEqual(loc_off2.status, "too short")
        self.assertIsNone(loc_off2.line)

        loc_noline = V._locate(files, "DOC/a.md", None, "abcde\u2026")  # cited is None -> bad line
        self.assertEqual(loc_noline.status, "bad line")
        self.assertIsNone(loc_noline.line)

    # ------------------------------------------------------------------
    # 4. BUG-07: REG-11, String-Range / Prefix Parsing
    # ------------------------------------------------------------------

    def test_reg11_string_line_ranges_and_prefixes(self) -> None:
        """REG-11 (BUG-07): `target_line='103-105'` and `authority_line='l.216'` parse cleanly and certify `exact`."""
        self.assertEqual(V._as_int("103-105"), 103)
        self.assertEqual(V._as_int("l.216"), 216)
        self.assertEqual(V._as_int("L.10"), 10)
        self.assertEqual(V._as_int("lines 10..12"), 10)
        for rejected in ("+1-500", "1\u2013500", "12-10", 0, -3, True, False, None, "line"):
            self.assertIsNone(V._as_int(rejected))

        t_lines = [f"doc filler {i}" for i in range(1, 103)] + [
            "functions by checked variants",
            "that the analyzer does not model.",
            "trailing sentence.",
        ]
        a_lines = [f"cpp filler {i}" for i in range(1, 216)] + ['} else if (name == "__memcpy_chk") {']

        with tempfile.TemporaryDirectory() as tmp:
            answer = json.dumps(
                [
                    {
                        "target_file": "DOC/TROUBLESHOOTING.md",
                        "target_line": "103-105",
                        "target_quote": "functions by checked variants that the analyzer does not model.",
                        "authority_file": "IMPL/library_function.cpp",
                        "authority_line": "l.216",
                        "authority_quote": '} else if (name == "__memcpy_chk") {',
                        "what": "Checked memcpy variants are modeled.",
                        "confidence": "high",
                    }
                ]
            )
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("IMPL", "authority", [("IMPL/library_function.cpp", a_lines)]),
                    ("DOC", "target", [("DOC/TROUBLESHOOTING.md", t_lines)]),
                ],
                answer,
            )
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            r = rows[0]
            self.assertEqual(r["target_line"], 103)
            self.assertEqual(r["authority_line"], 216)
            self.assertEqual(r["target_check"], "exact")
            self.assertEqual((r["target_line_actual"], r["target_line_end_actual"]), (103, 104))
            self.assertEqual(r["authority_check"], "exact")
            self.assertEqual(r["verdict"], "cited")

    # ------------------------------------------------------------------
    # 5. BUG-13: REG-17, Markup Normalization Tier (`loose:markup`)
    # ------------------------------------------------------------------

    def test_reg17_markup_normalization_rst_markdown_and_html(self) -> None:
        """REG-17 (BUG-13): rST `:ref:` role and Markdown `[label](url)` match plain quote with `how='loose:markup'`."""
        corpus_line = "See :ref:`constant expressions <valid-constant>` and [ranges](06_CONTROL.md)."
        plain_quote = "See constant expressions and ranges."

        fobj = V._File([corpus_line, "Also <code>inline_tag</code> value."])
        self.assertEqual(fobj.find(plain_quote, False), [])
        self.assertEqual(fobj.find(plain_quote, True), [])
        self.assertEqual(fobj.find(plain_quote, "markup"), [(1, 1)])
        self.assertEqual(fobj.find("Also inline_tag value.", "markup"), [(2, 2)])

        with tempfile.TemporaryDirectory() as tmp:
            answer = json.dumps(
                {
                    "findings": [
                        {
                            "target_file": "DOC/control.rst",
                            "target_line": 1,
                            "target_quote": plain_quote,
                            "authority_file": "SPEC/spec.md",
                            "authority_line": 1,
                            "authority_quote": "Constant expressions forbid ranges.",
                            "what": "Markup-stripped quote matches corpus line.",
                            "confidence": "medium",
                        }
                    ]
                }
            )
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("SPEC", "authority", [("SPEC/spec.md", ["Constant expressions forbid ranges."])]),
                    ("DOC", "target", [("DOC/control.rst", [corpus_line])]),
                ],
                answer,
            )
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            self.assertEqual(rows[0]["target_check"], "exact")
            self.assertEqual(rows[0]["target_how"], "loose:markup")
            self.assertEqual(rows[0]["verdict"], "cited")

    # ------------------------------------------------------------------
    # 6. Governing Rulings 1 & 2 + Extra REG-20 Stimulus (BUG-16)
    # ------------------------------------------------------------------

    def test_governing_rulings_1_and_2_past_eof_and_range_endpoints(self) -> None:
        """Verify Ruling 1 (past-EOF integer erased to None across all 4 table branches) & Ruling 2 (range start governs)."""
        t_lines = [
            "Unique target twenty-plus char claim at line one.",
            "Duplicate target twenty-plus char claim.",
            "Duplicate target twenty-plus char claim.",
            "12to19 medium quote",
            " filler5",
            " filler6",
            " filler7",
            " filler8",
            " filler9",
            "In-bounds target claim at line ten.",
        ]  # 10 lines total
        a_lines = ["Authority baseline rule twenty-plus characters."]

        findings = [
            # 1) Ruling 1: cited=500 (>10), unique L>=20 -> target_line=None, relocated
            {
                "target_file": "T/doc.md",
                "target_line": 500,
                "target_quote": "Unique target twenty-plus char claim at line one.",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Past-EOF unique >=20 quote relocates.",
                "confidence": "high",
            },
            # 2) Ruling 1: cited=500 (>10), duplicate L>=20 -> target_line=None, bad line, failed
            {
                "target_file": "T/doc.md",
                "target_line": 500,
                "target_quote": "Duplicate target twenty-plus char claim.",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Past-EOF duplicate >=20 quote fails as bad line.",
                "confidence": "low",
            },
            # 3) Ruling 1: cited=500 (>10), unique 12<=L<=19 -> target_line=None, bad line, failed
            {
                "target_file": "T/doc.md",
                "target_line": 500,
                "target_quote": "12to19 medium quote",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Past-EOF <20 quote fails as bad line.",
                "confidence": "low",
            },
            # 4) Ruling 1: cited=500 (>10), 0 hits -> target_line=None, not found, failed
            {
                "target_file": "T/doc.md",
                "target_line": 500,
                "target_quote": "Absent quote nowhere in target file.",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Past-EOF absent quote fails as not found.",
                "confidence": "low",
            },
            # 5) Ruling 1: cited=500 (>10), L<8 -> target_line=None, too short, failed
            {
                "target_file": "T/doc.md",
                "target_line": 500,
                "target_quote": "short",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Past-EOF <8 quote fails as too short.",
                "confidence": "low",
            },
            # 6) Ruling 2: range "10-500" (start=10 <= 10, end=500 > 10) -> start governs -> cited!
            {
                "target_file": "T/doc.md",
                "target_line": "10-500",
                "target_quote": "In-bounds target claim at line ten.",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Range with in-bounds start and past-EOF end certifies on start.",
                "confidence": "high",
            },
            # 7) Ruling 2 + Ruling 1: range "500-600" (start=500 > 10) -> falls under Ruling 1 -> relocated
            {
                "target_file": "T/doc.md",
                "target_line": "500-600",
                "target_quote": "Unique target twenty-plus char claim at line one.",
                "authority_file": "A/spec.md",
                "authority_line": 1,
                "authority_quote": "Authority baseline rule twenty-plus characters.",
                "what": "Range whose start exceeds EOF falls under Ruling 1.",
                "confidence": "medium",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("A", "authority", [("A/spec.md", a_lines)]),
                    ("T", "target", [("T/doc.md", t_lines)]),
                ],
                json.dumps(findings),
            )
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            self.assertEqual((rows[0]["target_line"], rows[0]["target_check"], rows[0]["verdict"]), (None, "relocated", "relocated"))
            self.assertEqual(rows[0]["target_line_actual"], 1)

            self.assertEqual((rows[1]["target_line"], rows[1]["target_check"], rows[1]["verdict"]), (None, "bad line", "failed"))
            self.assertEqual((rows[2]["target_line"], rows[2]["target_check"], rows[2]["verdict"]), (None, "bad line", "failed"))
            self.assertEqual((rows[3]["target_line"], rows[3]["target_check"], rows[3]["verdict"]), (None, "not found", "failed"))
            self.assertEqual((rows[4]["target_line"], rows[4]["target_check"], rows[4]["verdict"]), (None, "too short", "failed"))

            self.assertEqual((rows[5]["target_line"], rows[5]["target_check"], rows[5]["verdict"]), (10, "exact", "cited"))
            self.assertEqual((rows[6]["target_line"], rows[6]["target_check"], rows[6]["verdict"]), (None, "relocated", "relocated"))

    def test_extra_reg20_stimulus_16000_line_file_with_63_breadcrumbs_relocates_under_ruling1(self) -> None:
        """Extra test (REG-20 stimulus under Ruling 1): 16,000-line file, 63 CONT lines, l.15245 cited at l.24245 -> relocated."""
        decisions_16k = ["d"] * 16_000
        unique_46 = "`&` is three-valued AND (min), `|` is OR (max)"
        self.assertEqual(len(unique_46), 46)
        decisions_16k[15_245 - 1] = "`trit`/`nit`, `&` is three-valued AND (min), `|` is OR (max) — True=1,"
        doc_lines = ["With two no's, AND keeps the firmer one: −4 & −1 is −1."]

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(
                tmp,
                [
                    ("SPECIFICATION", "authority", [("SPECIFICATION/meta/specs/DECISIONS.md", decisions_16k)]),
                    ("DOCUMENTATION", "target", [("DOCUMENTATION/12_TERNARY_NONARY.md", doc_lines)]),
                ],
                json.dumps(
                    {
                        "findings": [
                            {
                                "target_file": "DOCUMENTATION/12_TERNARY_NONARY.md",
                                "target_line": 1,
                                "target_quote": "With two no's, AND keeps the firmer one: −4 & −1 is −1.",
                                "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
                                "authority_line": 24245,
                                "authority_quote": unique_46,
                                "what": "`&` is min, so −4 & −1 is −4, not −1.",
                                "confidence": "high",
                            }
                        ]
                    }
                ),
                breadcrumbs=True,
            )
            prefix_txt = _read_text(os.path.join(tmp, "corpus.prefix.md"))
            self.assertEqual(prefix_txt.count("===== CONT: SPECIFICATION/meta/specs/DECISIONS.md "), 63)

            loaded = V._load(tmp)
            self.assertEqual(len(loaded["SPECIFICATION/meta/specs/DECISIONS.md"].lines), 16_000)

            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            r = rows[0]
            self.assertIsNone(r["authority_line"])
            self.assertEqual(r["authority_check"], "relocated")
            self.assertEqual(r["authority_line_actual"], 15245)
            self.assertEqual(r["authority_line_end_actual"], 15245)
            self.assertEqual(r["verdict"], "relocated")
            self.assertTrue(r["verified_quote"])
            self.assertFalse(r["cited"])

    # ------------------------------------------------------------------
    # 7. Historical Replay Gate (nitpick run1 & run4-max, nikos low2, invented "macro" quote)
    # ------------------------------------------------------------------

    def test_historical_replay_decisions_15245_relocates_and_invented_macro_fails(self) -> None:
        """Historical replay: real `nitpick` run1/run4 `DECISIONS.md` l.15245 findings relocate; invented 'macro' quote fails."""
        run1_dir = os.path.join(REPO_ROOT, "results", "nitpick-2026-12-12-run1")
        run4_dir = os.path.join(REPO_ROOT, "results", "nitpick-2026-12-12-run4-max")
        nikos_low2_dir = os.path.join(REPO_ROOT, "results", "nikos-2026-12-15-low2")

        run1_answer = _read_text(os.path.join(run1_dir, "out", "answer.md"))
        run1_meta = json.loads(_read_text(os.path.join(run1_dir, "out", "meta.json")))
        run4_findings_v1 = json.loads(_read_text(os.path.join(run4_dir, "findings.json")))
        nikos_answer = _read_text(os.path.join(nikos_low2_dir, "out", "answer.md"))

        # Reconstruct 25,214-line DECISIONS.md (exact manifest line count, 100 CONT anchors) + cited files
        decisions_25k = ["d"] * 25_214
        decisions_25k[1023 - 1] = "**Libraries do not define `failsafe`.** It is required only for executables and"
        decisions_25k[12466 - 1] = '  TYPE, and a module is not a type, so `dyn_a.S` reports "there is no type named'
        decisions_25k[13265 - 1] = "`?!` site, PLUS the entire system family (heap integrity can fire anywhere,"
        decisions_25k[13269 - 1] = "`Error` parameter whose NAMED arms cover the computed set; **`(*)` is"
        decisions_25k[15245 - 1] = "`trit`/`nit`, `&` is three-valued AND (min), `|` is OR (max) — True=1,"

        op_ref = [f"op line {i}" for i in range(1, 481)]
        op_ref[452 - 1] = "| `..` | Inclusive Range | Inclusive range `[a, b]`. Used in `for` and `pick`. | `0..10` |"

        mod_ref = [f"mod ref line {i}" for i in range(1, 367)]
        mod_ref[85 - 1] = "    arm is `(*)`, an identifier bound to an error constant, or a two-segment"

        type_ref = [f"type ref line {i}" for i in range(1, 960)]
        type_ref[915 - 1] = "> `tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5), which is why"
        type_ref[952 - 1] = "value −29524..29524 in the carrier, so balanced order IS numeric order and the"

        macro_ref = [f"macro spec line {i}" for i in range(1, 100)]
        macro_ref[42 - 1] = "Hygiene: declarative macros expand before name resolution in the invoking module."

        doc_06 = [f"control doc line {i}" for i in range(1, 150)]
        doc_06[119 - 1] = (
            "- `(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10."
        )

        # Tutorial page `10_MODULES.md` deliberately NEVER mentions macros anywhere!
        doc_10 = [f"module tutorial line {i}" for i in range(1, 500)]
        doc_10[122 - 1] = (
            "A type can't be written that way: for a struct such as the later `Grade`, `gr.Grade:g` is refused "
            "(`NITPICK-PARSE-001`), so import a type by name or with a wildcard."
        )
        doc_10[478 - 1] = (
            "The root's `failsafe` must name every error that can reach it, or cover them with one `_` arm."
        )

        doc_12 = [f"ternary doc line {i}" for i in range(1, 420)]
        doc_12[31 - 1] = "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523."
        doc_12[402 - 1] = "- `a & b` is −2. With two no's, AND keeps the firmer one: −4 & −1 is −1."

        sections = [
            (
                "SPECIFICATION",
                "authority",
                [
                    ("SPECIFICATION/meta/specs/DECISIONS.md", decisions_25k),
                    ("SPECIFICATION/meta/specs/MACRO_REFERENCE.md", macro_ref),
                    ("SPECIFICATION/meta/specs/MODULE_REFERENCE.md", mod_ref),
                    ("SPECIFICATION/meta/specs/OP_REFERENCE.md", op_ref),
                    ("SPECIFICATION/meta/specs/TYPE_REFERENCE.md", type_ref),
                ],
            ),
            (
                "IMPLEMENTATION",
                "reference",
                [("IMPLEMENTATION/src/frontend/parser.npk", ["fn parse_module() -> Ast { ok }"])],
            ),
            (
                "DOCUMENTATION",
                "target",
                [
                    ("DOCUMENTATION/06_CONTROL.md", doc_06),
                    ("DOCUMENTATION/10_MODULES.md", doc_10),
                    ("DOCUMENTATION/12_TERNARY_NONARY.md", doc_12),
                ],
            ),
        ]

        # Combine run1's 4 real findings + run4's l.23245 finding + the invented "macro" finding from 2026-12-14 run2
        run1_parsed = V._parse(run1_answer)
        self.assertEqual(len(run1_parsed), 4)
        run4_item2 = {
            k: run4_findings_v1[1][k]
            for k in (
                "target_file",
                "target_line",
                "target_quote",
                "authority_file",
                "authority_line",
                "authority_quote",
                "what",
                "confidence",
            )
        }
        invented_macro_finding = {
            "target_file": "DOCUMENTATION/10_MODULES.md",
            "target_line": 210,
            "target_quote": "Macros expand after `use` aliases are bound in the importing module.",
            "authority_file": "SPECIFICATION/meta/specs/MACRO_REFERENCE.md",
            "authority_line": 42,
            "authority_quote": "declarative macros expand before name resolution in the invoking module.",
            "what": "Tutorial claims macro expansion happens after module alias binding.",
            "confidence": "medium",
        }
        replay_payload = {"findings": [*run1_parsed, run4_item2, invented_macro_finding]}

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(
                tmp,
                sections,
                json.dumps(replay_payload),
                title="Nitpick tutorial vs. its specification",
                plants=4,
                breadcrumbs=True,
                prompt_tokens=run1_meta["usage"]["prompt_tokens"],
                corpus_bytes_override=11_386_000,
            )
            rc, rows, stdout_txt, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self.assertIn("6 findings, 3 cited, 2 relocated; report.md written (a corpus with 4 PLANTED faults)", stdout_txt)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            # run1 findings #1, #2, #4 stay `cited`
            for idx in (0, 1, 3):
                self.assertEqual(rows[idx]["verdict"], "cited")
                self.assertTrue(rows[idx]["cited"])
                self.assertTrue(rows[idx]["verified_quote"])

            # run1 finding #3 (cited l.24245 -> actual l.15245) upgrades to `relocated`!
            r_run1_15245 = rows[2]
            self.assertEqual(r_run1_15245["authority_line"], 24245)
            self.assertEqual(r_run1_15245["authority_line_actual"], 15245)
            self.assertEqual(r_run1_15245["authority_check"], "relocated")
            self.assertEqual(r_run1_15245["verdict"], "relocated")
            self.assertTrue(r_run1_15245["verified_quote"])
            self.assertFalse(r_run1_15245["cited"])
            self.assertGreater(r_run1_15245["distance_bytes"], 0)
            self.assertEqual(
                r_run1_15245["distance_tokens"],
                C.estimate_token_distance(
                    r_run1_15245["distance_bytes"],
                    corpus_bytes=11_386_000,
                    prompt_tokens=3_619_049,
                ),
            )

            # run4 finding #2 (cited l.23245 -> actual l.15245) ALSO upgrades to `relocated`!
            r_run4_15245 = rows[4]
            self.assertEqual(r_run4_15245["authority_line"], 23245)
            self.assertEqual(r_run4_15245["authority_line_actual"], 15245)
            self.assertEqual(r_run4_15245["authority_check"], "relocated")
            self.assertEqual(r_run4_15245["verdict"], "relocated")
            self.assertTrue(r_run4_15245["verified_quote"])
            self.assertFalse(r_run4_15245["cited"])

            # Invented "macro" quote on a page that never mentions macros still FAILS!
            r_macro = rows[5]
            self.assertEqual(r_macro["target_file_resolved"], "DOCUMENTATION/10_MODULES.md")
            self.assertEqual(r_macro["target_check"], "not found")
            self.assertEqual(r_macro["authority_check"], "exact")
            self.assertEqual(r_macro["verdict"], "failed")
            self.assertFalse(r_macro["cited"])
            self.assertFalse(r_macro["verified_quote"])
            self.assertIsNone(r_macro["distance_bytes"])
            self.assertIsNone(r_macro["distance_tokens"])
            self.assertIn("target quote not found", r_macro["problems"])

        # Bonus historical check: nikos-low2 `answer.md` parses all 8 findings cleanly
        nikos_parsed = V._parse(nikos_answer)
        self.assertEqual(len(nikos_parsed), 8)
        self.assertEqual(nikos_parsed[0]["target_quote"], "Only values")

    # ------------------------------------------------------------------
    # 8. Role Diagnostics, Fallback Token Distance, Malformed Rows & CLI Exit Codes
    # ------------------------------------------------------------------

    def test_role_violation_diagnostics_malformed_items_and_exit_codes(self) -> None:
        """Verify role diagnostics (even on `not found`), malformed 7-key rows, fallback token density, and exit codes."""
        sections = [
            ("SPEC", "authority", [("SPEC/a.md", ["Authority rule twenty characters long."])]),
            ("REF", "reference", [("REF/r.md", ["Reference note twenty characters long."])]),
            ("DOC", "target", [("DOC/d.md", ["Target claim twenty characters long."])]),
        ]
        mixed_answer = json.dumps(
            [
                "non-object-fallback-item",
                # Target resolved into SPEC (authority role) AND quote not found -> must still emit section/role diagnostic!
                {
                    "target_file": "SPEC/a.md",
                    "target_line": 1,
                    "target_quote": "Nonexistent quote in wrong role section.",
                    "authority_file": "SPEC/a.md",
                    "authority_line": 1,
                    "authority_quote": "Authority rule twenty characters long.",
                    "what": "Wrong target role plus not found.",
                    "confidence": "low",
                },
                # Authority resolved into REF (reference role, exact quote) -> must fail with section/role diagnostic!
                {
                    "target_file": "DOC/d.md",
                    "target_line": 1,
                    "target_quote": "Target claim twenty characters long.",
                    "authority_file": "REF/r.md",
                    "authority_line": 1,
                    "authority_quote": "Reference note twenty characters long.",
                    "what": "Reference section cited as authority.",
                    "confidence": "medium",
                },
                # Valid cited finding (with no meta.json -> fallback `1 / 3.15` token distance)
                {
                    "target_file": "DOC/d.md",
                    "target_line": 1,
                    "target_quote": "Target claim twenty characters long.",
                    "authority_file": "SPEC/a.md",
                    "authority_line": 1,
                    "authority_quote": "Authority rule twenty characters long.",
                    "what": "Genuine contradiction.",
                    "confidence": "high",
                },
            ]
        )

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(tmp, sections, mixed_answer, write_meta=False)
            rc_ok, rows, _out, err = _run_check_quiet(tmp, fail_on_cited=False)
            self.assertEqual(rc_ok, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            # Row 1: 7-key malformed fallback row
            self.assertEqual(
                set(rows[0].keys()),
                {"n", "raw", "cited", "verdict", "verified_quote", "problem", "problems"},
            )
            self.assertEqual(rows[0]["verdict"], "failed")

            # Row 2 & Row 3: failed with section/role diagnostic
            for idx in (1, 2):
                self.assertEqual(rows[idx]["verdict"], "failed")
                self.assertTrue(any("section" in p.lower() or "role" in p.lower() for p in rows[idx]["problems"]))

            # Row 4: cited with `1 / 3.15` fallback distance_tokens
            self.assertEqual(rows[3]["verdict"], "cited")
            self.assertEqual(rows[3]["distance_tokens"], round(rows[3]["distance_bytes"] / C.BYTES_PER_SAVANT_TOKEN))

            # `--fail-on-cited` exits 2 when >=1 row is cited or relocated
            rc_fail2, _, _, _ = _run_check_quiet(tmp, fail_on_cited=True)
            self.assertEqual(rc_fail2, 2)

            # Tampering with `corpus.md` on disk triggers SHA mismatch -> exit 1
            with open(os.path.join(tmp, "corpus.md"), "a", encoding="utf-8") as fh:
                fh.write("tampered\n")
            rc_tamper, _, _, err_tamper = _run_check_quiet(tmp)
            self.assertEqual(rc_tamper, 1)
            self.assertIn("SHA-256", err_tamper)

        # `--fail-on-cited` exits 0 when ALL rows have verdict == "failed"
        with tempfile.TemporaryDirectory() as tmp_only_failed:
            _write_run_dir(tmp_only_failed, sections, json.dumps(["not-an-object"]))
            rc_zero, _, _, _ = _run_check_quiet(tmp_only_failed, fail_on_cited=True)
            self.assertEqual(rc_zero, 0)

        # Mismatched `out/meta.json` corpus_sha256 -> exit 1
        with tempfile.TemporaryDirectory() as tmp_bad_meta:
            _write_run_dir(tmp_bad_meta, sections, json.dumps({"findings": []}))
            with open(os.path.join(tmp_bad_meta, "out", "meta.json"), "w", encoding="utf-8") as fh:
                json.dump({"model": C.SAVANT_MODEL_DEFAULT, "corpus_sha256": "f" * 64}, fh)
            rc_bad_meta, _, _, err_meta = _run_check_quiet(tmp_bad_meta)
            self.assertEqual(rc_bad_meta, 1)
            self.assertIn("different corpus", err_meta)

    def test_file_by_quote_empty_file_echoed_prefix_and_extra_keys(self) -> None:
        """Verify `file by quote` candidate pool scoping, 0-line `.gitkeep` past-EOF erasure, echoed prefixes, and closed 26 keys."""
        shared_text = "Shared text present in one candidate and in spec."
        sections = [
            (
                "SPEC",
                "authority",
                [
                    ("SPEC/other.md", [shared_text, "Unique spec authority rule statement."]),
                ],
            ),
            (
                "DOC",
                "target",
                [
                    ("DOC/.gitkeep", []),
                    ("DOC/a/common.md", [shared_text, "Duplicate across both common files."]),
                    ("DOC/b/common.md", ["Only in b common file.", "Duplicate across both common files."]),
                    ("DOC/README.md", [f"line {i}" for i in range(1, 36)] + ["Only values use opaque pointers."]),
                ],
            ),
        ]
        findings = [
            # 1) Ambiguous path `common.md` (`cands = [DOC/a/common.md, DOC/b/common.md]`):
            # `shared_text` also appears in `SPEC/other.md`, but `pool` is scoped to `cands`, so `DOC/a/common.md` wins uniquely!
            {
                "target_file": "common.md",
                "target_line": 1,
                "target_quote": shared_text,
                "authority_file": "SPEC/other.md",
                "authority_line": 2,
                "authority_quote": "Unique spec authority rule statement.",
                "what": "Candidate-scoped file-by-quote disambiguation.",
                "confidence": "high",
                "extra_unstructured_field": "must be stripped to preserve closed 26-key schema",
            },
            # 2) Ambiguous path `common.md` where quote occurs in BOTH candidates -> `ambiguous file`
            {
                "target_file": "common.md",
                "target_line": 2,
                "target_quote": "Duplicate across both common files.",
                "authority_file": "SPEC/other.md",
                "authority_line": 2,
                "authority_quote": "Unique spec authority rule statement.",
                "what": "Ambiguous across both path candidates.",
                "confidence": "low",
            },
            # 3) 0 path candidates (`unknown.md`), unique quote across corpus -> `file by quote`
            {
                "target_file": "unknown.md",
                "target_line": 1,
                "target_quote": "Only in b common file.",
                "authority_file": "SPEC/other.md",
                "authority_line": 2,
                "authority_quote": "Unique spec authority rule statement.",
                "what": "Zero path candidates resolved uniquely by quote.",
                "confidence": "medium",
            },
            # 4) 0-line empty file `DOC/.gitkeep` cited at line 1 (1 > 0 past EOF) -> target_line erased to None, not found
            {
                "target_file": "DOC/.gitkeep",
                "target_line": 1,
                "target_quote": "Nonexistent quote on empty file.",
                "authority_file": "SPEC/other.md",
                "authority_line": 2,
                "authority_quote": "Unique spec authority rule statement.",
                "what": "Citation on 0-line file.",
                "confidence": "low",
            },
            # 5) Echoed corpus line prefix `"36: Only values"` -> stripped to 11 chars -> `short-exact`
            {
                "target_file": "DOC/README.md",
                "target_line": 36,
                "target_quote": "36: Only values",
                "authority_file": "SPEC/other.md",
                "authority_line": 2,
                "authority_quote": "Unique spec authority rule statement.",
                "what": "Echoed line-number prefix stripped before short-exact check.",
                "confidence": "high",
            },
        ]

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(tmp, sections, json.dumps(findings))
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            self.assertNotIn("extra_unstructured_field", rows[0])
            self.assertEqual(rows[0]["target_file_resolved"], "DOC/a/common.md")
            self.assertEqual(rows[0]["target_how"], "file by quote")
            self.assertEqual(rows[0]["verdict"], "cited")

            self.assertIsNone(rows[1]["target_file_resolved"])
            self.assertEqual(rows[1]["target_check"], "ambiguous file")
            self.assertEqual(rows[1]["verdict"], "failed")

            self.assertEqual(rows[2]["target_file_resolved"], "DOC/b/common.md")
            self.assertEqual(rows[2]["target_how"], "file by quote")
            self.assertEqual(rows[2]["verdict"], "cited")

            self.assertEqual(rows[3]["target_file_resolved"], "DOC/.gitkeep")
            self.assertIsNone(rows[3]["target_line"])
            self.assertEqual(rows[3]["target_check"], "not found")
            self.assertEqual(rows[3]["verdict"], "failed")

            self.assertEqual(rows[4]["target_check"], "exact")
            self.assertEqual(rows[4]["target_how"], "short-exact")
            self.assertEqual(rows[4]["verdict"], "cited")

    def test_exhaustive_9x9_status_and_role_swap_matrix_through_check(self) -> None:
        """Run all 81 `(target_check, authority_check)` pairs (normal: 4/5/72; swapped: 0/0/81) through live `check()`."""

        def _make_side_files(prefix: str) -> list[tuple[str, list[str]]]:
            main_lines = [f"{prefix} filler line {i}." for i in range(1, 71)]
            main_lines[0] = f"{prefix} unique twenty-char relocation target quote."
            main_lines[1] = f"{prefix} duplicate far quote text."
            main_lines[2] = f"{prefix} duplicate far quote text."
            main_lines[9] = f"{prefix} exact match twelve+ quote."
            return [
                (f"{prefix}/main.md", main_lines),
                (f"{prefix}/x/dup.md", [f"{prefix} dup file a"]),
                (f"{prefix}/y/dup.md", [f"{prefix} dup file b"]),
            ]

        def _stimuli_for(prefix: str) -> dict[str, tuple[str, Any, str]]:
            return {
                "exact": (f"{prefix}/main.md", 10, f"{prefix} exact match twelve+ quote."),
                "near": (f"{prefix}/main.md", 30, f"{prefix} exact match twelve+ quote."),
                "relocated": (f"{prefix}/main.md", 65, f"{prefix} unique twenty-char relocation target quote."),
                "far_ambiguous": (f"{prefix}/main.md", 65, f"{prefix} duplicate far quote text."),
                "not found": (f"{prefix}/main.md", 10, f"{prefix} quote absent everywhere."),
                "too short": (f"{prefix}/main.md", 10, "tiny"),
                "no such file": (f"{prefix}/missing.md", 1, "tiny"),
                "ambiguous file": ("dup.md", 1, "tiny"),
                "bad line": (f"{prefix}/main.md", "bad", f"{prefix} duplicate far quote text."),
            }

        sections = [
            ("AUTH", "authority", _make_side_files("AUTH")),
            ("TARG", "target", _make_side_files("TARG")),
        ]
        t_stim = _stimuli_for("TARG")
        a_stim = _stimuli_for("AUTH")

        normal_findings: list[dict[str, Any]] = []
        swapped_findings: list[dict[str, Any]] = []
        for t_exp in C.CHECK_STATUSES:
            tf, tl, tq = t_stim[t_exp]
            for a_exp in C.CHECK_STATUSES:
                af, al, aq = a_stim[a_exp]
                normal_findings.append(
                    {
                        "target_file": tf,
                        "target_line": tl,
                        "target_quote": tq,
                        "authority_file": af,
                        "authority_line": al,
                        "authority_quote": aq,
                        "what": f"Normal {t_exp} vs {a_exp}",
                        "confidence": "medium",
                    }
                )
                # Swapped: cite AUTH file as target and TARG file as authority
                swapped_findings.append(
                    {
                        "target_file": af,
                        "target_line": al,
                        "target_quote": aq,
                        "authority_file": tf,
                        "authority_line": tl,
                        "authority_quote": tq,
                        "what": f"Swapped {a_exp} vs {t_exp}",
                        "confidence": "medium",
                    }
                )

        with tempfile.TemporaryDirectory() as tmp:
            roles, c_lines = _write_run_dir(tmp, sections, json.dumps({"findings": normal_findings + swapped_findings}))
            rc, rows, _out, err = _run_check_quiet(tmp)
            self.assertEqual(rc, 0, msg=err)
            self.assertEqual(len(rows), 162)
            self._assert_valid_checked_rows(rows, roles, c_lines)

            normal_rows = rows[:81]
            swapped_rows = rows[81:]

            # Verify every single expected status pair and the exact 4 / 5 / 72 partition
            idx = 0
            for t_exp in C.CHECK_STATUSES:
                for a_exp in C.CHECK_STATUSES:
                    self.assertEqual((normal_rows[idx]["target_check"], normal_rows[idx]["authority_check"]), (t_exp, a_exp))
                    self.assertEqual((swapped_rows[idx]["target_check"], swapped_rows[idx]["authority_check"]), (a_exp, t_exp))
                    idx += 1

            self.assertEqual(sum(1 for r in normal_rows if r["verdict"] == "cited"), 4)
            self.assertEqual(sum(1 for r in normal_rows if r["verdict"] == "relocated"), 5)
            self.assertEqual(sum(1 for r in normal_rows if r["verdict"] == "failed"), 72)

            self.assertEqual(sum(1 for r in swapped_rows if r["verdict"] == "cited"), 0)
            self.assertEqual(sum(1 for r in swapped_rows if r["verdict"] == "relocated"), 0)
            self.assertEqual(sum(1 for r in swapped_rows if r["verdict"] == "failed"), 81)

    def test_legacy_manifest_stale_prefix_fails_closed(self) -> None:
        # P3 review (Astra HIGH): with a legacy manifest that lacks prefix_sha256,
        # the prefix file's bytes are verified against the prefix hash recorded in
        # out/meta.json before anything is certified from them. A stale prefix that
        # disagrees fails closed (exit 1); a prefix no recorded hash vouches for
        # fails closed too. The genuine prefix under the same legacy manifest is
        # still accepted and the row fails honestly (the quote is not in it).
        q = "The threshold is five."
        a = "The threshold is zero."
        sections = [("T", "target", [("T/x", [a])]), ("A", "authority", [("A/y", [a])])]
        row = dict(
            target_file="T/x", target_line=1, target_quote=q,
            authority_file="A/y", authority_line=1, authority_quote=a,
            confidence="high", what="Threshold mismatch",
        )
        with tempfile.TemporaryDirectory() as tmp:
            _write_run_dir(tmp, sections, json.dumps({"findings": [row]}))
            man_path = os.path.join(tmp, "manifest.json")
            man = json.loads(_read_text(man_path))
            del man["schema_version"], man["prefix_sha256"]
            with open(man_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(man, fh, indent=1)
            prefix_path = os.path.join(tmp, "corpus.prefix.md")
            genuine = _read_text(prefix_path)

            rc, rows, _out, err = _run_check_quiet(tmp, no_html=True)
            self.assertEqual(rc, 0, msg=err)
            self.assertEqual(rows[0]["verdict"], "failed")
            self.assertIs(rows[0]["verified_quote"], False)

            stale = genuine.replace(a, q, 1)
            self.assertIn(q, stale)
            with open(prefix_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(stale)
            rc, _rows, _out, err = _run_check_quiet(tmp, no_html=True)
            self.assertEqual(rc, 1)
            self.assertIn("disagrees with the recorded prefix_sha256", err)

            with open(prefix_path, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(genuine)
            meta_path = os.path.join(tmp, "out", "meta.json")
            meta = json.loads(_read_text(meta_path))
            del meta["prefix_sha256"]
            with open(meta_path, "w", encoding="utf-8", newline="\n") as fh:
                json.dump(meta, fh, indent=1)
            rc, _rows, _out, err = _run_check_quiet(tmp, no_html=True)
            self.assertEqual(rc, 1)
            self.assertIn("refusing to certify quotes from it", err)


if __name__ == "__main__":
    unittest.main()
