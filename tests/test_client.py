#!/usr/bin/env python3
"""tests/test_client.py — Offline loopback & unit test suite for driftlib/client.py (Track B).

Covers:
- REG-06 (BUG-04): 1920s socket timeout (`SAVANT_SOCKET_READ_TIMEOUT_SEC`), restored `meta.json`
  telemetry (`first_reasoning_s`, `first_text_s`, `prompt_bytes`, `cost_usd`), and progress ticker.
- REG-07 & REG-08 (BUG-05): `_diagnose()` hardening for mid-JSON `finish_reason == "length"`,
  missing `[DONE]` (including 30-min cut), abnormal finish reasons, empty answers, and redacted
  non-SSE HTTP 200 error bodies (`events == 0`).
- REG-12 (BUG-08): Key-first source-coordinate redaction before slicing (straddling 2000-byte HTTP
  error & 500-byte exception boundaries, echoed Bearer headers, partial key fragments).
- BUG-02 (client half) & BUG-16 (cache half): Exact 2-message cached payload shape,
  `prompt_cache_key` invariance under task edits, strict `SAVANT_RESPONSE_FORMAT`, `--no-structured`.
- BUG-17 (client half): Zero-content transient HTTP retry/backoff state machine sharing
  `SavantLaunchBudget` across initial launch and retries, exact-version model IDs
  (`subq-savant-1.4`, rejecting `-latest`), never sending `temperature`, and `_NoRedirect`.
- Stretch `ask`: Warm-cache follow-up question reusing `corpus.prefix.md` + `prompt_cache_key`.

Python 3.11+ standard library only; loopback mocks only (zero external network calls).
"""
from __future__ import annotations

import ast
import contextlib
import hashlib
import http.server
import io
import json
import os
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest import mock
import urllib.error

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from driftlib import client
from driftlib.contracts import (
    LensSpec,
    SAVANT_MAX_RETRIES,
    SAVANT_MODEL_DEFAULT,
    SAVANT_RESPONSE_FORMAT,
    SAVANT_SERVER_WALL_CAP_SEC,
    SAVANT_SOCKET_READ_TIMEOUT_SEC,
    SavantLaunchBudget,
    compute_savant_cost_usd,
    make_prompt_cache_key,
    validate_run_meta_v2_invariants,
)

SAMPLE_PREFIX = (
    "##### AUTHORITY #####\n\n"
    "===== FILE: SPEC/SPEC.md =====\n"
    "1: Max payload 1024.\n\n"
    "##### TARGET #####\n\n"
    "===== FILE: DOC/GUIDE.md =====\n"
    "1: Max payload 2048.\n\n"
    "##### END #####\n"
)
SAMPLE_TASK = (
    "TASK: find contradictions.\n\n"
    "ANSWER FORMAT: JSON object with findings array.\n"
)
SAMPLE_FINDING_JSON = json.dumps(
    {
        "findings": [
            {
                "target_file": "DOC/GUIDE.md",
                "target_line": 1,
                "target_quote": "Max payload 2048.",
                "authority_file": "SPEC/SPEC.md",
                "authority_line": 1,
                "authority_quote": "Max payload 1024.",
                "what": "Guide states max payload is 2048, contradicting spec limit 1024.",
                "confidence": "high",
            }
        ]
    }
)


def _sse_event(obj: dict) -> bytes:
    return f"data: {json.dumps(obj)}\n\n".encode("utf-8")


def _build_corpus_dir(
    root: str,
    *,
    prefix: str = SAMPLE_PREFIX,
    task: str = SAMPLE_TASK,
    est_tokens: int | None = None,
    legacy_only: bool = False,
) -> tuple[str, str, str]:
    combined = prefix + "\n" + task
    if legacy_only:
        with open(os.path.join(root, "corpus.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write(combined)
    else:
        with open(os.path.join(root, "corpus.prefix.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write(prefix)
        with open(os.path.join(root, "corpus.task.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write(task)
        with open(os.path.join(root, "corpus.md"), "w", encoding="utf-8", newline="") as fh:
            fh.write(combined)
    prefix_sha = hashlib.sha256(prefix.encode("utf-8")).hexdigest()
    corpus_sha = hashlib.sha256(combined.encode("utf-8")).hexdigest()
    if est_tokens is not None:
        with open(os.path.join(root, "manifest.json"), "w", encoding="utf-8", newline="") as fh:
            json.dump({"est_tokens": est_tokens, "corpus_sha256": corpus_sha}, fh)
    return root, prefix_sha, corpus_sha


class _FakeClock:
    """Deterministic monotonic clock + sleep pair for instant retry/budget tests."""

    def __init__(self, start: float = 0.0) -> None:
        self.now = float(start)
        self.sleeps: list[float] = []

    def clock(self) -> float:
        return self.now

    def advance(self, dt: float) -> None:
        self.now += dt

    def sleep(self, dt: float) -> None:
        self.sleeps.append(float(dt))
        self.now += float(dt)


class _LoopbackMockServer:
    """Thread-safe loopback HTTP/1.1 mock Savant server (`127.0.0.1`, ephemeral port)."""

    def __init__(self, responder):
        self.responder = responder
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        parent = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format, *args):  # noqa: A002
                return

            def do_POST(self):  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length) if length > 0 else b""
                try:
                    parsed_body = json.loads(raw_body.decode("utf-8"))
                except Exception:
                    parsed_body = None
                rec = {
                    "method": "POST",
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "raw_body": raw_body,
                    "json": parsed_body,
                }
                with parent._lock:
                    idx = len(parent.requests)
                    parent.requests.append(rec)
                parent.responder(self, idx, rec)

            def do_GET(self):  # noqa: N802
                rec = {
                    "method": "GET",
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "raw_body": b"",
                    "json": None,
                }
                with parent._lock:
                    idx = len(parent.requests)
                    parent.requests.append(rec)
                parent.responder(self, idx, rec)

        self._httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._httpd.daemon_threads = True
        self.port = self._httpd.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
        self._thread = threading.Thread(
            target=self._httpd.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    def __enter__(self) -> _LoopbackMockServer:
        self._thread.start()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()
        self._thread.join(timeout=2.0)


def _send_sse_ok(
    handler: http.server.BaseHTTPRequestHandler,
    *,
    content_chunks: list[str] | None = None,
    reasoning_chunks: list[str] | None = None,
    reasoning_field: str = "reasoning",
    finish_reason: str | None = "stop",
    include_done: bool = True,
    usage: dict | None = None,
    model: str = SAVANT_MODEL_DEFAULT,
    delay_between_chunks_sec: float = 0.0,
) -> None:
    chunks: list[bytes] = [b": keep-alive\n\n"]
    if reasoning_chunks:
        for rc in reasoning_chunks:
            chunks.append(
                _sse_event({"model": model, "choices": [{"delta": {reasoning_field: rc}}]})
            )
    if content_chunks is None:
        content_chunks = [SAMPLE_FINDING_JSON]
    for idx, cc in enumerate(content_chunks):
        ch: dict = {"delta": {"content": cc}}
        if idx == len(content_chunks) - 1 and finish_reason is not None:
            ch["finish_reason"] = finish_reason
        chunks.append(_sse_event({"model": model, "choices": [ch]}))
    if not content_chunks and finish_reason is not None:
        chunks.append(_sse_event({"model": model, "choices": [{"delta": {}, "finish_reason": finish_reason}]}))
    if usage is not None:
        chunks.append(_sse_event({"model": model, "choices": [], "usage": usage}))
    if include_done:
        chunks.append(b"data: [DONE]\n\n")

    body = b"".join(chunks)
    handler.send_response(200)
    handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    handler.end_headers()
    for part in chunks:
        if delay_between_chunks_sec > 0:
            time.sleep(delay_between_chunks_sec)
        handler.wfile.write(part)
        handler.wfile.flush()


def _send_raw(
    handler: http.server.BaseHTTPRequestHandler,
    status: int,
    body: bytes,
    *,
    content_type: str = "application/json",
    extra_headers: dict[str, str] | None = None,
) -> None:
    handler.send_response(status)
    handler.send_header("Content-Type", content_type)
    handler.send_header("Content-Length", str(len(body)))
    handler.send_header("Connection", "close")
    for k, v in (extra_headers or {}).items():
        handler.send_header(k, v)
    handler.end_headers()
    handler.wfile.write(body)
    handler.wfile.flush()


class TestClientHygieneAndGuardrails(unittest.TestCase):
    """Stdlib-only check, API key loading, URL scheme rules, exact model ID rules."""

    def test_client_uses_stdlib_only_and_no_unused_imports(self):
        client_path = os.path.join(ROOT, "driftlib", "client.py")
        with open(client_path, encoding="utf-8") as fh:
            tree = ast.parse(fh.read(), filename=client_path)
        allowed_roots = set(sys.stdlib_module_names) | {"driftlib"}
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root_mod = alias.name.split(".")[0]
                    self.assertIn(root_mod, allowed_roots, f"Non-stdlib import: {alias.name}")
            elif isinstance(node, ast.ImportFrom) and node.module:
                root_mod = node.module.split(".")[0]
                self.assertIn(root_mod, allowed_roots, f"Non-stdlib import: {node.module}")

    def test_key_reads_env_then_file_and_rejects_missing(self):
        with mock.patch.dict(os.environ, {"SUBQ_API_KEY": "  sk-test-env-key-12345  "}, clear=True):
            self.assertEqual(client._key(), "sk-test-env-key-12345")

        with tempfile.TemporaryDirectory() as tmp:
            kf = os.path.join(tmp, "subq.key")
            with open(kf, "w", encoding="utf-8") as fh:
                fh.write("  sk-test-file-key-98765 \n")
            with mock.patch.dict(os.environ, {"SUBQ_KEY_FILE": kf}, clear=True):
                self.assertEqual(client._key(), "sk-test-file-key-98765")

            empty_kf = os.path.join(tmp, "empty.key")
            with open(empty_kf, "w", encoding="utf-8") as fh:
                fh.write("   \n")
            with mock.patch.dict(os.environ, {"SUBQ_KEY_FILE": empty_kf}, clear=True):
                with self.assertRaises(RuntimeError):
                    client._key()

        with mock.patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                client._key()

    def test_url_scheme_validation(self):
        self.assertEqual(
            client._resolve_api_url("https://api.subq.ai/v1/chat/completions"),
            "https://api.subq.ai/v1/chat/completions",
        )
        for loopback in (
            "http://127.0.0.1:8080/v1/chat/completions",
            "http://localhost:8080/v1/chat/completions",
            "http://[::1]:8080/v1/chat/completions",
        ):
            self.assertEqual(client._resolve_api_url(loopback), loopback)
        for bad in (
            "http://api.subq.ai/v1/chat/completions",
            "http://127.0.0.1.evil.com/v1/chat/completions",
            "file:///etc/passwd",
            "https://",
            "https://api.subq.ai/v1\nX-Injected: 1",
            "",
        ):
            with self.assertRaises(ValueError, msg=f"Should reject {bad!r}"):
                client._resolve_api_url(bad)

    def test_exact_version_model_id_enforced(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(client._resolve_model(), "subq-savant-1.4")
            self.assertEqual(client._resolve_model(), SAVANT_MODEL_DEFAULT)
        for bad_model in ("subq-savant-latest", "SUBQ-SAVANT-LATEST", "", "   ", "subq-savant-1.4\nbad"):
            with self.assertRaises(ValueError, msg=f"Should reject model={bad_model!r}"):
                client._resolve_model(bad_model)


class TestLoopbackPayloadAndTelemetry(unittest.TestCase):
    """Loopback mock-SSE suite asserting exact 2-message payload shape, no temperature, and REG-06."""

    def test_exact_2_message_payload_shape_no_temperature_and_valid_meta_v2(self):
        usage = {
            "prompt_tokens": 1_535_558,
            "completion_tokens": 64_338,
            "total_tokens": 1_599_896,
            "prompt_tokens_details": {"cached_tokens": 1_535_488},
            "completion_tokens_details": {"reasoning_tokens": 63_167},
        }
        # Deterministic sequence of client-side clock() calls:
        # 1) budget acquire (100.0), 2) attempt_t0 (100.0),
        # 3) first_reasoning_s (112.3), 4) first_text_s (116.5), 5) final seconds (121.0)
        clock_steps = iter([100.0, 100.0, 112.3, 116.5, 121.0])
        last_t = [100.0]

        def step_clock() -> float:
            val = next(clock_steps, last_t[0])
            last_t[0] = val
            return val

        def responder(handler, _idx, _rec):
            _send_sse_ok(
                handler,
                reasoning_chunks=["Checking SPEC vs GUIDE..."],
                content_chunks=[SAMPLE_FINDING_JSON[:40], SAMPLE_FINDING_JSON[40:]],
                finish_reason="stop",
                include_done=True,
                usage=usage,
            )

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, prefix_sha, corpus_sha = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(
                dir=cdir,
                effort=None,  # CLI default in driftread.py is None -> resolves to "low"
                max_tokens=None,
                lens=None,
                no_structured=False,
                progress=False,
            )
            out_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-loopback-secret-key-0001"}, clear=True),
                contextlib.redirect_stdout(out_buf),
            ):
                rc = client.run(args, api_url=srv.url, clock=step_clock, sleep=lambda _d: None)

            self.assertEqual(rc, 0)
            self.assertEqual(len(srv.requests), 1)
            rec = srv.requests[0]
            self.assertEqual(rec["headers"]["authorization"], "Bearer sk-loopback-secret-key-0001")
            self.assertEqual(rec["headers"]["content-type"], "application/json")

            payload = rec["json"]
            self.assertIsInstance(payload, dict)
            # Exact 2-message cached payload shape & absence of temperature
            self.assertNotIn("temperature", payload)
            self.assertEqual(payload["model"], "subq-savant-1.4")
            self.assertEqual(
                payload["messages"],
                [
                    {"role": "user", "content": SAMPLE_PREFIX},
                    {"role": "user", "content": SAMPLE_TASK},
                ],
            )
            self.assertIs(payload["stream"], True)
            self.assertEqual(payload["stream_options"], {"include_usage": True})
            self.assertEqual(payload["reasoning_effort"], "low")
            self.assertEqual(payload["prompt_cache_key"], make_prompt_cache_key(prefix_sha))
            self.assertEqual(
                payload["metadata"],
                {
                    "app": "driftread-v2",
                    "corpus_sha256": corpus_sha,
                    "effort": "low",
                    "lens": "default",
                },
            )
            self.assertEqual(payload["response_format"], SAVANT_RESPONSE_FORMAT)
            self.assertNotIn("max_tokens", payload)

            # Verify written answer.md and schema-valid meta.json (REG-06)
            with open(os.path.join(cdir, "out", "answer.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), SAMPLE_FINDING_JSON)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["schema_version"], 2)
            self.assertEqual(meta["model"], "subq-savant-1.4")
            self.assertEqual(meta["effort"], "low")
            self.assertEqual(meta["lens"], "default")
            self.assertIsNone(meta["max_tokens"])
            self.assertIs(meta["structured_output"], True)
            self.assertEqual(meta["prompt_cache_key"], make_prompt_cache_key(prefix_sha))
            self.assertEqual(meta["corpus_sha256"], corpus_sha)
            self.assertEqual(meta["prefix_sha256"], prefix_sha)
            self.assertEqual(
                meta["prompt_bytes"],
                len(SAMPLE_PREFIX.encode("utf-8")) + len(SAMPLE_TASK.encode("utf-8")),
            )
            self.assertEqual(meta["first_reasoning_s"], 12.3)
            self.assertEqual(meta["first_text_s"], 16.5)
            self.assertEqual(meta["seconds"], 21.0)
            self.assertEqual(meta["usage"], usage)
            self.assertEqual(meta["cost_usd"], compute_savant_cost_usd(usage))
            self.assertEqual(meta["finish_reason"], "stop")
            self.assertIs(meta["done_seen"], True)
            self.assertEqual(meta["events"], 4)
            self.assertEqual(meta["reasoning_chars"], len("Checking SPEC vs GUIDE..."))
            self.assertEqual(meta["retries"], 0)
            self.assertIsNone(meta["error"])
            self.assertIsNone(meta["diagnosis"])

    def test_no_structured_max_tokens_lens_and_prefix_cache_invariance(self):
        def responder(handler, _idx, _rec):
            _send_sse_ok(handler, reasoning_field="reasoning_content", reasoning_chunks=["Thinking"])

        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2, _LoopbackMockServer(responder) as srv:
            cdir1, prefix_sha1, _ = _build_corpus_dir(tmp1, prefix=SAMPLE_PREFIX, task=SAMPLE_TASK)
            edited_task = SAMPLE_TASK + "EXTRA NOTE: one word changed.\n"
            cdir2, prefix_sha2, _ = _build_corpus_dir(tmp2, prefix=SAMPLE_PREFIX, task=edited_task)
            self.assertEqual(prefix_sha1, prefix_sha2)

            args1 = types.SimpleNamespace(
                dir=cdir1, effort="high", max_tokens=150_000, lens="security", no_structured=True, progress=False
            )
            args2 = types.SimpleNamespace(
                dir=cdir2, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False
            )
            lens_spec = LensSpec(name="security-focus", focus_prompt="Focus on bounds checks.", effort="high")

            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-test-cache-key-0002"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc1 = client.run(args1, api_url=srv.url)
                rc2 = client.run(args2, api_url=srv.url, lens_spec=lens_spec)

            self.assertEqual(rc1, 0)
            self.assertEqual(rc2, 0)
            p1, p2 = srv.requests[0]["json"], srv.requests[1]["json"]
            # BUG-16: Identical Message 1 + prompt_cache_key even when task/lens changed
            self.assertEqual(p1["messages"][0], p2["messages"][0])
            self.assertEqual(p1["prompt_cache_key"], p2["prompt_cache_key"])
            self.assertNotEqual(p1["messages"][1]["content"], p2["messages"][1]["content"])
            self.assertNotIn("temperature", p1)
            self.assertNotIn("temperature", p2)
            self.assertNotIn("response_format", p1)
            self.assertEqual(p1["max_tokens"], 150_000)
            self.assertEqual(p1["metadata"]["lens"], "security")
            self.assertIn("response_format", p2)
            self.assertEqual(p2["metadata"]["lens"], "security-focus")
            self.assertIn("Focus on bounds checks.", p2["messages"][1]["content"])

            with open(os.path.join(cdir1, "out", "meta.json"), encoding="utf-8") as fh:
                m1 = json.load(fh)
            validate_run_meta_v2_invariants(m1)
            self.assertIs(m1["structured_output"], False)
            self.assertEqual(m1["max_tokens"], 150_000)
            self.assertEqual(m1["reasoning_chars"], len("Thinking"))

    def test_reg06_socket_timeout_is_1920s_and_progress_ticker_emits_heartbeat(self):
        self.assertGreaterEqual(SAVANT_SOCKET_READ_TIMEOUT_SEC, SAVANT_SERVER_WALL_CAP_SEC + 120)
        self.assertEqual(SAVANT_SOCKET_READ_TIMEOUT_SEC, 1920)

        captured_timeouts: list[float] = []
        real_build_opener = client.urllib.request.build_opener

        def spy_build_opener(*handlers):
            opener = real_build_opener(*handlers)
            real_open = opener.open

            def wrapped_open(req, data=None, timeout=None):
                captured_timeouts.append(timeout)
                return real_open(req, data=data, timeout=timeout)

            opener.open = wrapped_open  # type: ignore[method-assign]
            return opener

        def slow_responder(handler, _idx, _rec):
            time.sleep(0.08)
            _send_sse_ok(handler, reasoning_chunks=["thinking..."])

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(slow_responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(
                dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=True
            )
            err_buf = io.StringIO()
            secret = "sk-progress-secret-do-not-print-9999"
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": secret}, clear=True),
                mock.patch.object(client.urllib.request, "build_opener", side_effect=spy_build_opener),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(err_buf),
            ):
                rc = client.run(args, api_url=srv.url, progress_interval_sec=0.02)

            self.assertEqual(rc, 0)
            self.assertEqual(captured_timeouts, [1920])
            stderr_out = err_buf.getvalue()
            self.assertIn("[driftread]", stderr_out)
            self.assertIn("elapsed", stderr_out)
            self.assertNotIn(secret, stderr_out)

    def test_legacy_v1_corpus_md_fallback_splits_into_2_messages(self):
        def responder(handler, _idx, _rec):
            _send_sse_ok(handler)

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, prefix_sha, corpus_sha = _build_corpus_dir(tmp, legacy_only=True)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-legacy-fallback-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 0)
            payload = srv.requests[0]["json"]
            self.assertEqual(len(payload["messages"]), 2)
            self.assertEqual(payload["messages"][0]["content"], SAMPLE_PREFIX)
            self.assertEqual(payload["messages"][1]["content"], SAMPLE_TASK)
            self.assertEqual(payload["prompt_cache_key"], make_prompt_cache_key(prefix_sha))
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["corpus_sha256"], corpus_sha)


class TestDiagnoseAndBug05(unittest.TestCase):
    """REG-07, REG-08, and full `_diagnose` hardening tests (BUG-05)."""

    def test_reg07_diagnose_catches_mid_json_length_truncation_unit_and_e2e(self):
        # Unit check matching test_regressions_v1.py::test_reg07_diagnose_catches_mid_json_length_truncation
        meta = {"error": None, "finish_reason": "length", "done_seen": True, "seconds": 412.0}
        partial_answer = '[{"target_file": "DOC/a.md", "target_line": 12, "target_quo'
        diag = client._diagnose(meta, partial_answer)
        self.assertIsNotNone(diag)
        self.assertIn("length", diag)

        # Empty answer with finish_reason="length" also diagnosed
        diag_empty = client._diagnose(meta, "")
        self.assertIsNotNone(diag_empty)
        self.assertIn("length", diag_empty)

        # End-to-end loopback SSE returning truncated mid-JSON with finish_reason="length" + [DONE]
        def responder(handler, _idx, _rec):
            _send_sse_ok(
                handler,
                content_chunks=['{"findings":[{"target_file":"DOC/GUIDE.md","target_quo'],
                finish_reason="length",
                include_done=True,
            )

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=64, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-reg07-test-key-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                saved_meta = json.load(fh)
            validate_run_meta_v2_invariants(saved_meta)
            self.assertEqual(saved_meta["finish_reason"], "length")
            self.assertIs(saved_meta["done_seen"], True)
            self.assertIsNotNone(saved_meta["diagnosis"])

    def test_diagnose_fails_missing_done_even_with_stop_and_detects_30min_cut(self):
        # Missing [DONE] WITH finish_reason="stop" MUST still fail
        diag_stop_no_done = client._diagnose(
            {"error": None, "finish_reason": "stop", "done_seen": False, "seconds": 210.0},
            SAMPLE_FINDING_JSON,
        )
        self.assertIsNotNone(diag_stop_no_done)
        self.assertIn("[DONE]", diag_stop_no_done)

        # 30-minute silent cut (>= 1795s, no finish_reason, no [DONE])
        diag_30min = client._diagnose(
            {"error": None, "finish_reason": None, "done_seen": False, "seconds": 1800.4},
            "",
        )
        self.assertIsNotNone(diag_30min)
        self.assertIn("30-minute", diag_30min)

        # Abnormal finish_reason and empty completed answer
        self.assertIsNotNone(
            client._diagnose(
                {"error": None, "finish_reason": "content_filter", "done_seen": True, "seconds": 10.0},
                "blocked",
            )
        )
        self.assertIsNotNone(
            client._diagnose(
                {"error": None, "finish_reason": "stop", "done_seen": True, "seconds": 10.0},
                "   ",
            )
        )
        # Clean completion returns None
        self.assertIsNone(
            client._diagnose(
                {"error": None, "finish_reason": "stop", "done_seen": True, "seconds": 10.0},
                SAMPLE_FINDING_JSON,
            )
        )
        # Existing error returns None (already reported)
        self.assertIsNone(
            client._diagnose(
                {"error": "HTTP 401: bad key", "finish_reason": None, "done_seen": False, "seconds": 0.1},
                "",
            )
        )

        # End-to-end loopback SSE dropping without [DONE] after partial content
        def responder(handler, _idx, _rec):
            _send_sse_ok(
                handler,
                content_chunks=[SAMPLE_FINDING_JSON],
                finish_reason="stop",
                include_done=False,
            )

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-no-done-test-key-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                saved_meta = json.load(fh)
            validate_run_meta_v2_invariants(saved_meta)
            self.assertIs(saved_meta["done_seen"], False)
            self.assertIsNotNone(saved_meta["diagnosis"])

    def test_reg08_non_sse_http_200_error_body_captured_redacted_and_exits_1(self):
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)
        body_obj = {"error": {"message": "upstream gateway timeout"}}
        body_bytes = json.dumps(body_obj).encode("utf-8")

        def responder(handler, _idx, _rec):
            _send_raw(handler, 200, body_bytes, content_type="application/json")

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["events"], 0)
            self.assertIs(meta["done_seen"], False)
            self.assertIsNotNone(meta["error"])
            self.assertIn("upstream gateway timeout", meta["error"])

    def test_reg08_non_sse_http_200_straddling_secret_redacted_and_sse_error_event(self):
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)
        leaked_bearer = "sk-subq-99112233445566778899"
        non_sse_payload = (
            ("E" * 1980) + fake_key + f" Authorization: Bearer {leaked_bearer} " + ("Z" * 300)
        ).encode("utf-8")

        def responder(handler, idx, _rec):
            if idx == 0:
                _send_raw(handler, 200, non_sse_payload, content_type="text/plain")
            else:
                ev = _sse_event({"error": {"message": f"bad auth Bearer {leaked_bearer} key={fake_key}"}})
                _send_raw(handler, 200, ev, content_type="text/event-stream")

        with tempfile.TemporaryDirectory() as tmp1, tempfile.TemporaryDirectory() as tmp2, _LoopbackMockServer(responder) as srv:
            cdir1, _, _ = _build_corpus_dir(tmp1)
            cdir2, _, _ = _build_corpus_dir(tmp2)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc1 = client.run(
                    types.SimpleNamespace(dir=cdir1, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False),
                    api_url=srv.url,
                )
                rc2 = client.run(
                    types.SimpleNamespace(dir=cdir2, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False),
                    api_url=srv.url,
                )
            self.assertEqual(rc1, 1)
            self.assertEqual(rc2, 1)
            for cdir in (cdir1, cdir2):
                with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                    meta = json.load(fh)
                validate_run_meta_v2_invariants(meta)
                err = meta["error"] or ""
                self.assertNotIn(fake_key, err)
                self.assertNotIn(fake_key[:12], err)
                self.assertNotIn(leaked_bearer, err)


class TestReg12Redaction(unittest.TestCase):
    """REG-12 (BUG-08): Key-first redaction on HTTP errors and stream exceptions."""

    def test_reg12_http_401_boundary_straddle_at_byte_1980_and_bearer_echo(self):
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)  # 48 chars
        self.assertEqual(len(fake_key), 48)
        echoed_bearer = "sk-subq-99112233445566778899"
        # Put Bearer header echo early + 48-char key straddling byte 2000 (starts at 1980)
        prefix_part = f"Authorization: Bearer {echoed_bearer} "
        pad_len = 1980 - len(prefix_part)
        err_body = (prefix_part + ("X" * pad_len) + fake_key + ("Y" * 500)).encode("utf-8")
        self.assertGreater(len(err_body), 2500)

        def responder(handler, _idx, _rec):
            _send_raw(handler, 401, err_body, content_type="text/plain")

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            stdout_buf, stderr_buf = io.StringIO(), io.StringIO()
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                contextlib.redirect_stdout(stdout_buf),
                contextlib.redirect_stderr(stderr_buf),
            ):
                rc = client.run(args, api_url=srv.url)

            self.assertEqual(rc, 1)
            self.assertEqual(len(srv.requests), 1)  # 401 is fatal, never retried
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                raw_meta_text = fh.read()
                meta = json.loads(raw_meta_text)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["retries"], 0)
            self.assertTrue(meta["error"].startswith("HTTP 401: "))
            self.assertIn("<redacted-token>", meta["error"])
            self.assertIn("<redacted-key>", meta["error"])

            # Zero leakage in meta.json, stdout, or stderr (including any 8-char fragment!)
            combined_output = raw_meta_text + "\n" + stdout_buf.getvalue() + "\n" + stderr_buf.getvalue()
            self.assertNotIn(echoed_bearer, combined_output)
            self.assertNotIn(fake_key[:12], combined_output)
            for i in range(len(fake_key) - 7):
                self.assertNotIn(fake_key[i : i + 8], combined_output)

    def test_reg12_stream_exception_straddling_500_byte_boundary_redacted(self):
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)
        exc_msg = ("E" * 485) + fake_key + " tail"

        class FailingOpener:
            def open(self, req, timeout=None):
                raise urllib.error.URLError(exc_msg)

        with tempfile.TemporaryDirectory() as tmp:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                mock.patch.object(client.urllib.request, "build_opener", return_value=FailingOpener()),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url="https://api.subq.ai/v1/chat/completions")

            self.assertEqual(rc, 1)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertNotIn(fake_key[:12], meta["error"])
            for i in range(len(fake_key) - 7):
                self.assertNotIn(fake_key[i : i + 8], meta["error"])

    def test_reg12_non_sse_secret_straddling_old_buffer_limit_fully_redacted(self):
        # Doc 01 section 3.5 stage order (P3 review, Sol HIGH): the non-SSE accumulator
        # used to cut the body at 65,536 chars BEFORE secret detection, so a key
        # straddling that cut was only ever seen as a fragment. Detection now runs
        # over the full body, so the key below (starting at char 65,520, straddling
        # the old 65,536 cut) must be recognised whole: <redacted-key>, never
        # <redacted-key-fragment>, and no 8-char fragment of it may survive.
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)  # 48 chars
        self.assertEqual(len(fake_key), 48)
        token_rep = "Bearer " + ("A" * 8000) + " "  # 8,008 chars; redacts to 24
        filler = token_rep * 8  # 64,064 chars
        pad = "P" * (65_520 - len(filler))
        body = (filler + pad + fake_key + " tail").encode("utf-8")
        self.assertEqual(body.index(fake_key.encode("utf-8")), 65_520)

        def responder(handler, _idx, _rec):
            _send_raw(handler, 200, body, content_type="text/plain")

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            err = meta["error"] or ""
            self.assertIn("<redacted-key>", err)
            self.assertNotIn("<redacted-key-fragment>", err)
            for i in range(len(fake_key) - 7):
                self.assertNotIn(fake_key[i : i + 8], err)

    def test_reg12_http_401_secret_straddling_old_read_cap_fully_redacted(self):
        # Same stage-order fault on the HTTPError path: the body used to be read
        # with a 1,048,576-byte cap before detection. The key below starts at byte
        # 1,048,560, straddling that cap; read whole and detected over the full
        # body it must come out as <redacted-key>, not <redacted-key-fragment>.
        fake_key = "ZXCVBNMASDFG" + ("7890" * 9)  # 48 chars
        self.assertEqual(len(fake_key), 48)
        token_rep = "Bearer " + ("A" * 16000) + " "  # 16,008 chars; redacts to 24
        filler = token_rep * 65  # 1,040,520 chars
        last_rep = "Bearer " + ("A" * 8032) + " "  # 8,040 chars; total 1,048,560
        body = (filler + last_rep + fake_key + " tail").encode("utf-8")
        self.assertEqual(body.index(fake_key.encode("utf-8")), 1_048_560)

        def responder(handler, _idx, _rec):
            _send_raw(handler, 401, body, content_type="text/plain")

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": fake_key}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            self.assertEqual(len(srv.requests), 1)  # 401 is fatal, never retried
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            err = meta["error"] or ""
            self.assertTrue(err.startswith("HTTP 401: "))
            self.assertIn("<redacted-key>", err)
            self.assertNotIn("<redacted-key-fragment>", err)
            for i in range(len(fake_key) - 7):
                self.assertNotIn(fake_key[i : i + 8], err)


class TestRetryBackoffBudgetAndNoRedirect(unittest.TestCase):
    """BUG-17 client half: retry/backoff state machine, shared SavantLaunchBudget, and _NoRedirect."""

    def test_retry_429_503_to_200_with_exact_backoff_and_shared_budget(self):
        clk = _FakeClock(start=0.0)
        budget = SavantLaunchBudget()

        def responder(handler, idx, _rec):
            if idx == 0:
                _send_raw(handler, 429, b'{"error":"rate limited"}')
            elif idx == 1:
                _send_raw(handler, 503, b'{"error":"service unavailable"}')
            else:
                _send_sse_ok(handler, usage={"prompt_tokens": 500, "completion_tokens": 50})

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-retry-test-key-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = client.run(
                    args,
                    budget=budget,
                    api_url=srv.url,
                    clock=clk.clock,
                    sleep=clk.sleep,
                    jitter_fn=lambda: 1.0,
                )

            self.assertEqual(rc, 0)
            self.assertEqual(len(srv.requests), 3)
            # Backoff delays: attempt 0 -> 2^0 * 8 + 1 = 9.0s; attempt 1 -> 2^1 * 8 + 1 = 17.0s
            self.assertEqual(clk.sleeps, [9.0, 17.0])
            self.assertEqual(budget.in_flight_requests(), 0)
            self.assertEqual(budget.tokens_used_in_window(clk.clock()), 3_000)
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["retries"], 2)
            self.assertIsNone(meta["error"])

    def test_retry_respects_rolling_60s_tpm_budget_on_2_6m_token_corpus(self):
        clk = _FakeClock(start=0.0)
        budget = SavantLaunchBudget()
        launch_times: list[float] = []

        def responder(handler, idx, _rec):
            launch_times.append(clk.clock())
            # Rolling window tokens must NEVER exceed 94% safe TPM (4,700,000)
            self.assertLessEqual(budget.tokens_used_in_window(clk.clock()), budget.safe_tpm)
            if idx == 0:
                _send_raw(handler, 429, b'{"error":"429 retry me"}')
            else:
                _send_sse_ok(handler)

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=2_600_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-tpm-retry-key-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = client.run(
                    args,
                    budget=budget,
                    api_url=srv.url,
                    clock=clk.clock,
                    sleep=clk.sleep,
                    jitter_fn=lambda: 1.0,
                )

            self.assertEqual(rc, 0)
            self.assertEqual(len(launch_times), 2)
            self.assertEqual(launch_times[0], 0.0)
            # Backoff was 9.0s, then SavantLaunchBudget held attempt 1 until >= 60.0s!
            self.assertGreaterEqual(launch_times[1], 60.0)
            self.assertEqual(budget.in_flight_requests(), 0)

    def test_retry_exhaustion_caps_at_savant_max_retries_4(self):
        clk = _FakeClock(start=0.0)

        def responder(handler, _idx, _rec):
            _send_raw(handler, 529, b'{"error":"overloaded"}')

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-exhaust-key-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = client.run(
                    args,
                    api_url=srv.url,
                    clock=clk.clock,
                    sleep=clk.sleep,
                    jitter_fn=lambda: 2.0,
                )

            self.assertEqual(rc, 1)
            self.assertEqual(len(srv.requests), SAVANT_MAX_RETRIES + 1)
            # Attempts 0,1,2,3 -> min(90, 8+2=10), 16+2=18, 32+2=34, 64+2=66
            self.assertEqual(clk.sleeps, [10.0, 18.0, 34.0, 66.0])
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["retries"], SAVANT_MAX_RETRIES)
            self.assertTrue(meta["error"].startswith("HTTP 529:"))

    def test_fatal_and_unlisted_http_codes_never_retry(self):
        for code in (400, 401, 402, 403, 413, 422, 500):
            clk = _FakeClock(start=0.0)

            def responder(handler, _idx, _rec, status=code):
                _send_raw(handler, status, b'{"error":"fatal"}')

            with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
                cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
                args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
                with (
                    mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-fatal-key-0001"}, clear=True),
                    contextlib.redirect_stdout(io.StringIO()),
                    contextlib.redirect_stderr(io.StringIO()),
                ):
                    rc = client.run(args, api_url=srv.url, clock=clk.clock, sleep=clk.sleep)
                self.assertEqual(rc, 1, f"HTTP {code} must fail")
                self.assertEqual(len(srv.requests), 1, f"HTTP {code} must not retry")
                self.assertEqual(clk.sleeps, [], f"HTTP {code} must not sleep")

    def test_no_redirect_refuses_302_without_leaking_auth_header(self):
        def responder(handler, _idx, rec):
            if rec["path"] == "/v1/chat/completions":
                _send_raw(
                    handler,
                    302,
                    b"Moved",
                    content_type="text/plain",
                    extra_headers={"Location": "/stolen"},
                )
            else:
                _send_raw(handler, 200, b"SHOULD NEVER BE CALLED", content_type="text/plain")

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-noredirect-secret-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url)
            self.assertEqual(rc, 1)
            self.assertEqual([r["path"] for r in srv.requests], ["/v1/chat/completions"])
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertTrue(meta["error"].startswith("HTTP 302:"))

    def test_preflight_rejects_latest_model_and_oversize_corpus(self):
        with tempfile.TemporaryDirectory() as tmp:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=4_500_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            err_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-preflight-0001"}, clear=True),
                contextlib.redirect_stderr(err_buf),
            ):
                rc_oversize = client.run(args, api_url="http://127.0.0.1:9/v1/chat/completions")
            self.assertEqual(rc_oversize, 1)
            self.assertIn("exceeds", err_buf.getvalue())

        with tempfile.TemporaryDirectory() as tmp:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            err_buf = io.StringIO()
            with (
                mock.patch.dict(
                    os.environ,
                    {"SUBQ_API_KEY": "sk-preflight-0002", "SUBQ_MODEL": "subq-savant-latest"},
                    clear=True,
                ),
                contextlib.redirect_stderr(err_buf),
            ):
                rc_latest = client.run(args, api_url="http://127.0.0.1:9/v1/chat/completions")
            self.assertEqual(rc_latest, 1)
            self.assertIn("-latest", err_buf.getvalue())

    def test_retry_after_header_honored_and_capped_at_90s(self):
        clk = _FakeClock(start=0.0)

        def responder(handler, idx, _rec):
            if idx == 0:
                _send_raw(handler, 429, b'{"error":"slow down"}', extra_headers={"Retry-After": "30"})
            elif idx == 1:
                _send_raw(handler, 429, b'{"error":"way too fast"}', extra_headers={"Retry-After": "300"})
            else:
                _send_sse_ok(handler)

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-retryafter-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
                contextlib.redirect_stderr(io.StringIO()),
            ):
                rc = client.run(
                    args,
                    api_url=srv.url,
                    clock=clk.clock,
                    sleep=clk.sleep,
                    jitter_fn=lambda: 1.0,
                )
            self.assertEqual(rc, 0)
            self.assertEqual(clk.sleeps, [30.0, 90.0])

    def test_partial_stream_disconnect_is_never_retried_and_preserves_answer(self):
        clk = _FakeClock(start=0.0)

        def responder(handler, _idx, _rec):
            partial = _sse_event({"model": SAVANT_MODEL_DEFAULT, "choices": [{"delta": {"content": '{"findings": ['}}]})
            handler.send_response(200)
            handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
            handler.send_header("Connection", "close")
            handler.end_headers()
            handler.wfile.write(partial)
            handler.wfile.flush()

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, _, _ = _build_corpus_dir(tmp, est_tokens=1_000)
            args = types.SimpleNamespace(dir=cdir, effort="low", max_tokens=None, lens=None, no_structured=False, progress=False)
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-partial-drop-0001"}, clear=True),
                contextlib.redirect_stdout(io.StringIO()),
            ):
                rc = client.run(args, api_url=srv.url, clock=clk.clock, sleep=clk.sleep)
            self.assertEqual(rc, 1)
            self.assertEqual(len(srv.requests), 1)
            self.assertEqual(clk.sleeps, [])
            with open(os.path.join(cdir, "out", "answer.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), '{"findings": [')
            with open(os.path.join(cdir, "out", "meta.json"), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["retries"], 0)
            self.assertIs(meta["done_seen"], False)
            self.assertIsNotNone(meta["diagnosis"])


class TestAskStretch(unittest.TestCase):
    """Stretch `ask` subcommand: warm-cache follow-up reusing `corpus.prefix.md`."""

    def test_ask_reuses_prefix_cache_key_and_writes_findings_json(self):
        def responder(handler, _idx, _rec):
            _send_sse_ok(handler, usage={"prompt_tokens": 200, "completion_tokens": 40})

        with tempfile.TemporaryDirectory() as tmp, _LoopbackMockServer(responder) as srv:
            cdir, prefix_sha, _ = _build_corpus_dir(tmp)
            args = types.SimpleNamespace(
                dir=cdir,
                question="Does GUIDE.md contradict SPEC.md on max payload?",
                effort="low",
                max_tokens=None,
            )
            out_buf = io.StringIO()
            with (
                mock.patch.dict(os.environ, {"SUBQ_API_KEY": "sk-ask-test-key-0001"}, clear=True),
                contextlib.redirect_stdout(out_buf),
            ):
                rc = client.ask(args, api_url=srv.url)
            self.assertEqual(rc, 0)
            payload = srv.requests[0]["json"]
            self.assertNotIn("temperature", payload)
            self.assertEqual(payload["messages"][0]["content"], SAMPLE_PREFIX)
            self.assertIn("Does GUIDE.md contradict SPEC.md on max payload?", payload["messages"][1]["content"])
            self.assertEqual(payload["prompt_cache_key"], make_prompt_cache_key(prefix_sha))
            self.assertEqual(payload["metadata"]["lens"], "ask")
            self.assertEqual(payload["response_format"], SAVANT_RESPONSE_FORMAT)

            asks_dir = os.path.join(cdir, "asks")
            files = sorted(os.listdir(asks_dir))
            findings_files = [f for f in files if f.endswith("-findings.json")]
            meta_files = [f for f in files if f.endswith("-meta.json")]
            self.assertEqual(len(findings_files), 1)
            self.assertEqual(len(meta_files), 1)
            with open(os.path.join(asks_dir, findings_files[0]), encoding="utf-8") as fh:
                findings = json.load(fh)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["target_file"], "DOC/GUIDE.md")
            with open(os.path.join(asks_dir, meta_files[0]), encoding="utf-8") as fh:
                meta = json.load(fh)
            validate_run_meta_v2_invariants(meta)
            self.assertEqual(meta["lens"], "ask")


if __name__ == "__main__":
    unittest.main()
