"""driftlib/client.py — SubQ Savant streaming client for driftread v2 (Track B).

Implements:
- BUG-02 (client half) & BUG-16 (cache half): 2-message cached request payload via
  `build_savant_chat_request` with `prompt_cache_key` and strict `SAVANT_RESPONSE_FORMAT`.
- BUG-04: 1,920s socket read timeout (`SAVANT_SOCKET_READ_TIMEOUT_SEC`), restored
  `meta.json` telemetry (`first_reasoning_s`, `first_text_s`, `prompt_bytes`, `cost_usd`,
  `retries`, `prefix_sha256`, `prompt_cache_key`, `structured_output`, `lens`), and 15s
  TTY / `--progress` heartbeat ticker.
- BUG-05: Hardened `_diagnose()` catching every `finish_reason == "length"` truncation
  (including mid-JSON non-empty responses), every missing `[DONE]` cut, abnormal finish
  reasons, empty answers, and redacted non-SSE HTTP 200 error bodies when `events == 0`.
- BUG-08: Key-first source-coordinate redaction via `contracts.redact_secrets` BEFORE any
  slicing across HTTP errors, non-SSE 200 bodies, SSE error objects, and stream exceptions.
- BUG-17 (client half): Zero-content transient HTTP retry/backoff state machine sharing
  `SavantLaunchBudget` across initial launch and retries, exact-version model IDs
  (`subq-savant-1.4`, rejecting `-latest` aliases), and never sending `temperature`.
- Stretch (`ask`): Warm-cache follow-up question runner reusing `corpus.prefix.md`.

Python 3.11+ standard library only.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping
import contextlib
from datetime import datetime, timezone
import hashlib
import json
import math
import os
import sys
import threading
import time
from typing import Any
import urllib.error
import urllib.parse
import urllib.request

from driftlib.contracts import (
    BYTES_PER_SAVANT_TOKEN,
    LensSpec,
    SAVANT_CHAT_URL_DEFAULT,
    SAVANT_MAX_RETRIES,
    SAVANT_MODEL_DEFAULT,
    SAVANT_RETRY_CAP_SEC,
    SAVANT_SERVER_WALL_CAP_SEC,
    SAVANT_SOCKET_READ_TIMEOUT_SEC,
    SavantLaunchBudget,
    build_savant_chat_request,
    compute_retry_delay_sec,
    compute_savant_cost_usd,
    is_strict_int,
    redact_secrets,
    should_retry_savant_http,
    validate_run_meta_v2_invariants,
)

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_CONCURRENCY_POLL_SEC = 0.25


def _read_text(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def _write_text(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _write_json(path: str, obj: Any) -> None:
    _write_text(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def _key() -> str:
    """Read the SubQ API key from `$SUBQ_API_KEY` or `$SUBQ_KEY_FILE`.

    Never prints or writes the key. Raises `RuntimeError` if unavailable or empty.
    """
    env_key = (os.environ.get("SUBQ_API_KEY") or "").strip()
    if env_key:
        return env_key
    key_file = (os.environ.get("SUBQ_KEY_FILE") or "").strip()
    if key_file:
        path = os.path.expanduser(key_file)
        try:
            file_key = _read_text(path).strip()
        except OSError as exc:
            raise RuntimeError(f"cannot read SUBQ_KEY_FILE {path!r}: {exc}") from exc
        if file_key:
            return file_key
        raise RuntimeError(f"SUBQ_KEY_FILE is empty: {path!r}")
    raise RuntimeError("set SUBQ_API_KEY, or SUBQ_KEY_FILE to a file holding the key")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Refuse HTTP redirects so `Authorization: Bearer` headers cannot leak cross-host."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[override]
        return None


def _resolve_api_url(api_url: str | None = None) -> str:
    """Resolve and validate the Savant endpoint URL.

    Requires `https://` for all remote hosts; permits plain `http://` strictly for
    local loopback addresses (`127.0.0.1`, `localhost`, `::1`) used by offline mock servers.
    """
    url = (api_url if api_url is not None else (os.environ.get("SUBQ_API_URL") or SAVANT_CHAT_URL_DEFAULT)).strip()
    if not url or any(ch in url for ch in ("\r", "\n", " ", "\t")):
        raise ValueError(f"invalid SUBQ_API_URL: {url!r}")
    parsed = urllib.parse.urlsplit(url)
    scheme = parsed.scheme.lower()
    host = (parsed.hostname or "").lower()
    if scheme == "https" and host:
        return url
    if scheme == "http" and host in _LOOPBACK_HOSTS:
        return url
    raise ValueError(
        f"SUBQ_API_URL must use https:// (or http:// on loopback 127.0.0.1/localhost/::1): {url!r}"
    )


def _resolve_model(model: str | None = None) -> str:
    """Resolve exact-version Savant model ID, rejecting floating `-latest` aliases."""
    resolved = (model if model is not None else (os.environ.get("SUBQ_MODEL") or SAVANT_MODEL_DEFAULT)).strip()
    if not resolved or "\n" in resolved or "\r" in resolved:
        raise ValueError(f"model must be a single-line non-empty string (got {resolved!r})")
    if resolved.lower().endswith("-latest"):
        raise ValueError(
            f"model must be an exact-version ID (e.g. {SAVANT_MODEL_DEFAULT!r}), not a '-latest' alias: {resolved!r}"
        )
    return resolved


def _load_corpus_parts(
    corpus_dir: str,
    *,
    task_override: str | None = None,
    lens_spec: LensSpec | None = None,
) -> tuple[str, str, str, str, int | None]:
    """Load `(prefix_text, task_text, prefix_sha256, corpus_sha256, manifest_est_tokens)` from `corpus_dir`.

    Prefers the v2 2-file layout (`corpus.prefix.md` + `corpus.task.md`). Falls back cleanly
    to splitting a legacy v1 `corpus.md` around `##### END #####` if only `corpus.md` exists.
    """
    prefix_path = os.path.join(corpus_dir, "corpus.prefix.md")
    task_path = os.path.join(corpus_dir, "corpus.task.md")
    corpus_path = os.path.join(corpus_dir, "corpus.md")

    if os.path.exists(prefix_path) and os.path.exists(task_path):
        prefix_text = _read_text(prefix_path)
        task_text = _read_text(task_path)
        if os.path.exists(corpus_path):
            corpus_bytes_raw = _read_text(corpus_path).encode("utf-8")
        else:
            corpus_bytes_raw = (prefix_text + "\n" + task_text).encode("utf-8")
    elif os.path.exists(prefix_path) and task_override is not None:
        prefix_text = _read_text(prefix_path)
        task_text = task_override
        if os.path.exists(corpus_path):
            corpus_bytes_raw = _read_text(corpus_path).encode("utf-8")
        else:
            corpus_bytes_raw = (prefix_text + "\n" + task_text).encode("utf-8")
    elif os.path.exists(corpus_path):
        full_text = _read_text(corpus_path)
        corpus_bytes_raw = full_text.encode("utf-8")
        marker = "##### END #####\n"
        idx = full_text.find(marker)
        if idx != -1:
            split_at = idx + len(marker)
            prefix_text = full_text[:split_at]
            task_text = full_text[split_at:].lstrip("\n")
        else:
            prefix_text = full_text
            task_text = ""
    else:
        raise FileNotFoundError(
            f"missing corpus files in {corpus_dir!r} (expected corpus.prefix.md + corpus.task.md or corpus.md)"
        )

    if task_override is not None:
        task_text = task_override
    elif lens_spec is not None and lens_spec.focus_prompt.strip():
        sep = "\n\n" if task_text and not task_text.endswith("\n\n") else ""
        task_text = f"{task_text}{sep}FOCUS LENS ({lens_spec.name}): {lens_spec.focus_prompt.strip()}\n"

    prefix_sha256 = hashlib.sha256(prefix_text.encode("utf-8")).hexdigest()
    corpus_sha256 = hashlib.sha256(corpus_bytes_raw).hexdigest()

    manifest_est_tokens: int | None = None
    manifest_path = os.path.join(corpus_dir, "manifest.json")
    if os.path.exists(manifest_path):
        try:
            man = json.loads(_read_text(manifest_path))
            if isinstance(man, Mapping):
                est = man.get("est_tokens")
                if is_strict_int(est) and est > 0:
                    manifest_est_tokens = est
        except (OSError, json.JSONDecodeError):
            pass

    return prefix_text, task_text, prefix_sha256, corpus_sha256, manifest_est_tokens


def _sanitize_usage(raw_usage: Any) -> dict[str, Any] | None:
    """Normalize a streamed Savant `usage` dict, stripping `None` optional subkeys.

    Returns `None` when `raw_usage` is empty or lacks a non-null `prompt_tokens`.
    Raises `ValueError` if non-null fields fail strict integer validation via
    `compute_savant_cost_usd`.
    """
    if not isinstance(raw_usage, Mapping) or raw_usage.get("prompt_tokens") is None:
        return None
    cleaned: dict[str, Any] = {}
    for k, v in raw_usage.items():
        if v is None:
            continue
        if k in ("prompt_tokens_details", "completion_tokens_details"):
            if isinstance(v, Mapping):
                cleaned[k] = {sk: sv for sk, sv in v.items() if sv is not None}
            else:
                cleaned[k] = v
        else:
            cleaned[k] = v
    # Validate strict integer types immediately
    compute_savant_cost_usd(cleaned)
    return cleaned


def _parse_retry_after_sec(headers: Any) -> float | None:
    """Parse a numeric `Retry-After` header in seconds, returning None if absent or non-numeric."""
    if headers is None:
        return None
    raw = headers.get("Retry-After")
    if not raw:
        return None
    try:
        val = float(str(raw).strip())
    except ValueError:
        return None
    if not math.isfinite(val) or val < 0.0:
        return None
    return min(float(SAVANT_RETRY_CAP_SEC), val)


def _acquire_budget_slot(
    budget: SavantLaunchBudget,
    est_prompt_tokens: int,
    *,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    budget_lock: threading.Lock | None = None,
) -> int:
    """Block until `budget` permits launching `est_prompt_tokens` and return its launch ticket."""
    budget.validate_request_tokens(est_prompt_tokens)
    while True:
        lock_ctx = budget_lock if budget_lock is not None else contextlib.nullcontext()
        with lock_ctx:
            now = clock()
            wait = budget.seconds_until_launch_allowed(est_prompt_tokens, now)
            if wait == 0.0:
                try:
                    return budget.record_launch(est_prompt_tokens, now)
                except ValueError:
                    wait = _CONCURRENCY_POLL_SEC
        if wait is None:
            sleep(_CONCURRENCY_POLL_SEC)
        else:
            # Ensure even synthetic additive clocks advance strictly past float64 ULP edges
            min_step = math.ulp(float(now)) * 2.0 if math.isfinite(float(now)) else 0.0
            sleep(max(wait, min_step))


def _release_budget_slot(
    budget: SavantLaunchBudget,
    ticket_id: int,
    *,
    budget_lock: threading.Lock | None = None,
) -> None:
    lock_ctx = budget_lock if budget_lock is not None else contextlib.nullcontext()
    with lock_ctx:
        budget.record_completion(ticket_id)


def _start_progress_ticker(
    enabled: bool,
    interval_sec: float,
    start_t0: float,
    clock: Callable[[], float],
    state: dict[str, int],
    stream: Any,
) -> tuple[threading.Event, threading.Thread | None]:
    """Start a daemon progress-heartbeat thread emitting status every `interval_sec` seconds."""
    stop_event = threading.Event()
    if not enabled or interval_sec <= 0:
        return stop_event, None

    def _tick() -> None:
        while not stop_event.wait(interval_sec):
            elapsed = max(0.0, clock() - start_t0)
            try:
                stream.write(
                    f"[driftread] {elapsed:.0f}s elapsed | "
                    f"events={state['events']} reasoning={state['reasoning_chars']} chars "
                    f"content={state['content_chars']} chars\n"
                )
                stream.flush()
            except OSError:
                break

    thread = threading.Thread(target=_tick, name="driftread-progress", daemon=True)
    thread.start()
    return stop_event, thread


def _diagnose(meta: Mapping[str, Any], answer: str) -> str | None:
    """Return a plain diagnosis string if a run produced an unusable/incomplete answer, else None.

    BUG-05 hardened rules:
    - If `meta["error"]` is already set, return `None` (the HTTP/stream/non-SSE error already
      explains the failure and causes exit 1).
    - Every `finish_reason == "length"` fails (whether `answer` is empty or truncated mid-JSON).
    - Every missing `[DONE]` (`not meta.get("done_seen")`) fails, even if `finish_reason` or
      partial content arrived; durations >= `SAVANT_SERVER_WALL_CAP_SEC - 5` with no
      `finish_reason` are identified as SubQ's 30-minute wall cap.
    - Abnormal non-`"stop"` finish reasons (e.g. `"content_filter"`, `"error"`) fail.
    - Completed streams with empty/whitespace-only `answer` fail.
    """
    if meta.get("error"):
        return None
    finish = meta.get("finish_reason")
    ans = (answer or "").strip()
    if finish == "length":
        if not ans:
            return (
                "no answer (finish_reason=length): reasoning consumed all output tokens. "
                "Re-run without --max-tokens, or with a higher limit."
            )
        return (
            "truncated (finish_reason=length): output hit the token limit mid-response "
            "(likely truncated JSON). Re-run without --max-tokens, or with a higher limit."
        )
    if not meta.get("done_seen"):
        secs = meta.get("seconds") or 0
        if not finish and secs >= SAVANT_SERVER_WALL_CAP_SEC - 5:
            return (
                f"CUT: the stream ended after {secs} s with no finish_reason, no [DONE] and no error. "
                f"That matches SubQ's {SAVANT_SERVER_WALL_CAP_SEC // 60}-minute limit per request. "
                "Use a lower effort, or a smaller corpus."
            )
        return (
            f"CUT: the stream ended after {secs} s without [DONE] "
            f"(finish_reason={finish!r}). The answer, if any, is incomplete; run it again."
        )
    if finish not in (None, "stop"):
        return f"abnormal finish_reason={finish!r}: response did not finish cleanly with 'stop'."
    if not ans:
        return "empty answer: stream ended with [DONE] but emitted no response content."
    return None


def _execute_savant_stream(
    *,
    payload: dict[str, Any],
    api_url: str,
    api_key: str,
    req_model: str,
    effort: str,
    lens_name: str,
    max_tokens: int | None,
    structured_output: bool,
    corpus_sha256: str,
    prefix_sha256: str,
    prompt_bytes: int,
    est_prompt_tokens: int,
    budget: SavantLaunchBudget,
    budget_lock: threading.Lock | None,
    timeout: float,
    clock: Callable[[], float],
    sleep: Callable[[float], None],
    jitter_fn: Callable[[], float | None] | None,
    progress_enabled: bool,
    progress_interval_sec: float,
    progress_stream: Any,
) -> tuple[str, dict[str, Any]]:
    """Execute a Savant SSE chat completion with shared-budget zero-content HTTP retries."""
    if not isinstance(timeout, (int, float)) or isinstance(timeout, bool) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError(f"timeout must be a positive finite number (got {timeout!r})")

    req_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "Accept": "text/event-stream",
    }
    opener = urllib.request.build_opener(_NoRedirect)

    retries = 0
    attempt = 0

    text_chunks: list[str] = []
    clean_usage: dict[str, Any] | None = None
    finish: str | None = None
    resp_model: str | None = None
    done = False
    events = 0
    reasoning_chars = 0
    error: str | None = None
    first_reasoning_s: float | None = None
    first_text_s: float | None = None
    attempt_t0 = 0.0

    while True:
        ticket_id = _acquire_budget_slot(
            budget,
            est_prompt_tokens,
            clock=clock,
            sleep=sleep,
            budget_lock=budget_lock,
        )

        text_chunks = []
        clean_usage = None
        finish = None
        resp_model = None
        done = False
        events = 0
        reasoning_chars = 0
        committed_content_chars = 0
        error = None
        first_reasoning_s = None
        first_text_s = None
        non_sse_lines: list[str] = []
        non_sse_len = 0
        attempt_t0 = clock()
        progress_state = {"events": 0, "reasoning_chars": 0, "content_chars": 0}
        stop_event, ticker_thread = _start_progress_ticker(
            progress_enabled,
            progress_interval_sec,
            attempt_t0,
            clock,
            progress_state,
            progress_stream,
        )

        retry_delay: float | None = None
        retry_code: int | None = None
        req = urllib.request.Request(api_url, data=req_bytes, headers=headers, method="POST")

        try:
            with opener.open(req, timeout=timeout) as resp:
                for raw in resp:
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    stripped = line.strip()
                    if not stripped:
                        continue
                    if stripped.startswith(":"):
                        continue
                    if stripped.startswith(("event:", "id:", "retry:")):
                        continue
                    if not stripped.startswith("data:"):
                        # Doc 01 section 3.5: secret detection runs over the FULL body
                        # before any slicing, so non-SSE lines are accumulated whole.
                        # The only truncation is redact_secrets' final slice, applied
                        # after detection when the error text is built below.
                        non_sse_lines.append(stripped)
                        non_sse_len += len(stripped) + 1
                        continue
                    data = stripped[5:].strip()
                    if data == "[DONE]":
                        done = True
                        break
                    try:
                        ev = json.loads(data)
                    except json.JSONDecodeError:
                        continue
                    if not isinstance(ev, dict):
                        continue
                    if ev.get("error"):
                        err_blob = (
                            ev["error"]
                            if isinstance(ev["error"], str)
                            else json.dumps(ev["error"], ensure_ascii=False)
                        )
                        error = f"SSE error: {redact_secrets(err_blob, api_key=api_key, max_len=2000)}"
                        break
                    events += 1
                    progress_state["events"] = events
                    ev_model = ev.get("model")
                    if isinstance(ev_model, str) and ev_model.strip():
                        resp_model = ev_model.strip()
                    raw_u = ev.get("usage")
                    if isinstance(raw_u, Mapping) and raw_u:
                        try:
                            sanitized = _sanitize_usage(raw_u)
                            if sanitized is not None:
                                clean_usage = sanitized
                        except ValueError as uexc:
                            error = (
                                "Invalid usage payload: "
                                f"{redact_secrets(str(uexc), api_key=api_key, max_len=500)}"
                            )
                            break
                    for ch in ev.get("choices") or []:
                        if not isinstance(ch, Mapping):
                            continue
                        delta = ch.get("delta")
                        if isinstance(delta, Mapping):
                            r_part = delta.get("reasoning")
                            if not r_part:
                                r_part = delta.get("reasoning_content")
                            if isinstance(r_part, str) and r_part:
                                if first_reasoning_s is None:
                                    first_reasoning_s = round(max(0.0, clock() - attempt_t0), 1)
                                reasoning_chars += len(r_part)
                                progress_state["reasoning_chars"] = reasoning_chars
                            c_part = delta.get("content")
                            if isinstance(c_part, str) and c_part:
                                if first_text_s is None:
                                    first_text_s = round(max(0.0, clock() - attempt_t0), 1)
                                text_chunks.append(c_part)
                                committed_content_chars += len(c_part)
                                progress_state["content_chars"] = committed_content_chars
                        fr = ch.get("finish_reason")
                        if isinstance(fr, str) and fr:
                            finish = fr
        except urllib.error.HTTPError as exc:
            try:
                # Read the FULL error body: doc 01 section 3.5 requires secret
                # detection over the complete text before redact_secrets slices.
                raw_err_bytes = exc.read()
            except Exception:
                raw_err_bytes = b""
            finally:
                try:
                    exc.close()
                except Exception:
                    pass
            raw_err_text = raw_err_bytes.decode("utf-8", errors="replace")
            redacted = redact_secrets(raw_err_text, api_key=api_key, max_len=2000)
            error = f"HTTP {exc.code}: {redacted}"
            if should_retry_savant_http(exc.code, committed_content_chars, attempt):
                jitter = jitter_fn() if jitter_fn is not None else None
                delay = compute_retry_delay_sec(attempt, jitter=jitter)
                retry_after = _parse_retry_after_sec(exc.headers)
                if retry_after is not None and retry_after > delay:
                    delay = retry_after
                retry_delay = delay
                retry_code = exc.code
        except Exception as exc:
            error = f"{type(exc).__name__}: {redact_secrets(str(exc), api_key=api_key, max_len=500)}"
        finally:
            stop_event.set()
            if ticker_thread is not None:
                ticker_thread.join(timeout=2.0)
            _release_budget_slot(budget, ticket_id, budget_lock=budget_lock)

        if retry_delay is not None and retry_code is not None:
            print(
                f"driftread: HTTP {retry_code} (attempt {attempt + 1}/{SAVANT_MAX_RETRIES + 1}); "
                f"retrying in {retry_delay:.1f}s",
                file=sys.stderr,
            )
            sleep(retry_delay)
            retries += 1
            attempt += 1
            continue

        if error is None and events == 0 and non_sse_lines:
            raw_non_sse = "\n".join(non_sse_lines)
            error = (
                "Non-SSE HTTP 200 response (0 SSE events): "
                f"{redact_secrets(raw_non_sse, api_key=api_key, max_len=2000)}"
            )
        break

    answer = "".join(text_chunks)
    cost_usd = compute_savant_cost_usd(clean_usage) if clean_usage is not None else None
    meta: dict[str, Any] = {
        "schema_version": 2,
        "model": resp_model or req_model,
        "effort": effort,
        "lens": lens_name,
        "max_tokens": max_tokens,
        "structured_output": structured_output,
        "prompt_cache_key": payload["prompt_cache_key"],
        "corpus_sha256": corpus_sha256,
        "prefix_sha256": prefix_sha256,
        "prompt_bytes": prompt_bytes,
        "usage": clean_usage,
        "cost_usd": cost_usd,
        "seconds": round(max(0.0, clock() - attempt_t0), 1),
        "first_reasoning_s": first_reasoning_s,
        "first_text_s": first_text_s,
        "finish_reason": finish,
        "done_seen": done,
        "events": events,
        "reasoning_chars": reasoning_chars,
        "retries": retries,
        "error": error,
        "diagnosis": None,
    }
    why = _diagnose(meta, answer)
    if why is not None:
        meta["diagnosis"] = why
    validate_run_meta_v2_invariants(meta)
    return answer, meta


def _format_run_summary(meta: Mapping[str, Any]) -> str:
    usage = meta.get("usage") or {}
    cost = meta.get("cost_usd")
    cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens")
    cached_part = f" (cached {cached})" if cached else ""
    cost_part = f", est ${cost['total']:.4f}" if isinstance(cost, Mapping) else ""
    retry_part = f", retries {meta['retries']}" if meta.get("retries") else ""
    err = meta.get("error")
    err_part = f"; {err}" if err else ""
    return (
        f"{meta['model']}: {meta['seconds']} s, finish {meta.get('finish_reason')}, "
        f"[DONE] {'seen' if meta.get('done_seen') else 'MISSING'}, "
        f"prompt {usage.get('prompt_tokens')}{cached_part}, "
        f"output {usage.get('completion_tokens')}{cost_part}{retry_part}{err_part}"
    )


def run(
    args: Any,
    *,
    budget: SavantLaunchBudget | None = None,
    budget_lock: threading.Lock | None = None,
    api_url: str | None = None,
    model: str | None = None,
    timeout: float = SAVANT_SOCKET_READ_TIMEOUT_SEC,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    jitter_fn: Callable[[], float | None] | None = None,
    progress_interval_sec: float = 15.0,
    lens_spec: LensSpec | None = None,
) -> int:
    """Run one streamed SubQ Savant request over a built corpus directory.

    Writes `DIR/out/answer.md` and schema-validated `DIR/out/meta.json`.
    Returns `0` on clean completion, `1` on pre-flight, HTTP, stream, non-SSE, or
    diagnosis failure.
    """
    try:
        resolved_url = _resolve_api_url(api_url)
        resolved_model = _resolve_model(model)
        api_key = _key()
        effort = getattr(args, "effort", None) or (lens_spec.effort if lens_spec is not None else "low")
        max_tokens = getattr(args, "max_tokens", None)
        structured_output = not bool(getattr(args, "no_structured", False))
        raw_lens = getattr(args, "lens", None)
        if lens_spec is not None:
            lens_name = lens_spec.name
        elif raw_lens is not None:
            if not isinstance(raw_lens, str) or not raw_lens.strip():
                raise ValueError(f"--lens must be a non-empty string (got {raw_lens!r})")
            lens_name = raw_lens.strip()
        else:
            lens_name = "default"

        corpus_dir = args.dir
        prefix_text, task_text, prefix_sha256, corpus_sha256, manifest_est = _load_corpus_parts(
            corpus_dir,
            lens_spec=lens_spec,
        )
        payload = build_savant_chat_request(
            prefix_text,
            task_text,
            prefix_sha256=prefix_sha256,
            corpus_sha256=corpus_sha256,
            effort=effort,
            model=resolved_model,
            max_tokens=max_tokens,
            structured_output=structured_output,
            lens=lens_name,
        )
        prompt_bytes = len(prefix_text.encode("utf-8")) + len(task_text.encode("utf-8"))
        est_prompt_tokens = (
            manifest_est if manifest_est is not None else max(1, round(prompt_bytes / BYTES_PER_SAVANT_TOKEN))
        )
        active_budget = budget if budget is not None else SavantLaunchBudget()
        active_budget.validate_request_tokens(est_prompt_tokens)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"driftread: {exc}", file=sys.stderr)
        return 1

    out_dir = os.path.join(corpus_dir, "out")
    os.makedirs(out_dir, exist_ok=True)

    clk = clock if clock is not None else time.monotonic
    slp = sleep if sleep is not None else time.sleep
    progress_flag = bool(getattr(args, "progress", False))
    stderr_isatty = False
    try:
        stderr_isatty = bool(sys.stderr.isatty())
    except Exception:
        stderr_isatty = False
    progress_enabled = progress_flag or stderr_isatty

    answer, meta = _execute_savant_stream(
        payload=payload,
        api_url=resolved_url,
        api_key=api_key,
        req_model=resolved_model,
        effort=effort,
        lens_name=lens_name,
        max_tokens=max_tokens,
        structured_output=structured_output,
        corpus_sha256=corpus_sha256,
        prefix_sha256=prefix_sha256,
        prompt_bytes=prompt_bytes,
        est_prompt_tokens=est_prompt_tokens,
        budget=active_budget,
        budget_lock=budget_lock,
        timeout=timeout,
        clock=clk,
        sleep=slp,
        jitter_fn=jitter_fn,
        progress_enabled=progress_enabled,
        progress_interval_sec=progress_interval_sec,
        progress_stream=sys.stderr,
    )

    _write_text(os.path.join(out_dir, "answer.md"), answer)
    _write_json(os.path.join(out_dir, "meta.json"), meta)

    print(_format_run_summary(meta))
    if meta.get("diagnosis"):
        print(meta["diagnosis"])
    if meta.get("error") or meta.get("diagnosis"):
        return 1
    return 0


def ask(
    args: Any,
    *,
    budget: SavantLaunchBudget | None = None,
    budget_lock: threading.Lock | None = None,
    api_url: str | None = None,
    model: str | None = None,
    timeout: float = SAVANT_SOCKET_READ_TIMEOUT_SEC,
    clock: Callable[[], float] | None = None,
    sleep: Callable[[float], None] | None = None,
    jitter_fn: Callable[[], float | None] | None = None,
    progress_interval_sec: float = 15.0,
) -> int:
    """Stretch (`driftread ask DIR QUESTION`): warm-cache follow-up query reusing `corpus.prefix.md`.

    Writes `DIR/asks/<timestamp>-findings.json` (plus `-answer.md` and `-meta.json`) and prints a
    concise terminal summary. Returns `0` on success, `1` on API or JSON error.
    """
    try:
        resolved_url = _resolve_api_url(api_url)
        resolved_model = _resolve_model(model)
        api_key = _key()
        question = (getattr(args, "question", None) or "").strip()
        if not question:
            raise ValueError("question must be a non-empty string")
        effort = getattr(args, "effort", None) or "low"
        max_tokens = getattr(args, "max_tokens", None)

        task_text = (
            f"QUESTION: {question}\n\n"
            "TASK: Answer this question strictly by checking the UNDER REVIEW set against the AUTHORITY set "
            "above. Report only findings directly relevant to the question with exact verbatim quotes and "
            "1-based line numbers.\n\n"
            "ANSWER FORMAT: Reply with a JSON object matching the required findings schema "
            '({"findings": [...]}). If there are no contradictions relevant to the question, return {"findings": []}.\n'
        )
        corpus_dir = args.dir
        prefix_text, task_text, prefix_sha256, corpus_sha256, manifest_est = _load_corpus_parts(
            corpus_dir,
            task_override=task_text,
        )
        payload = build_savant_chat_request(
            prefix_text,
            task_text,
            prefix_sha256=prefix_sha256,
            corpus_sha256=corpus_sha256,
            effort=effort,
            model=resolved_model,
            max_tokens=max_tokens,
            structured_output=True,
            lens="ask",
        )
        prompt_bytes = len(prefix_text.encode("utf-8")) + len(task_text.encode("utf-8"))
        est_prompt_tokens = (
            manifest_est if manifest_est is not None else max(1, round(prompt_bytes / BYTES_PER_SAVANT_TOKEN))
        )
        active_budget = budget if budget is not None else SavantLaunchBudget()
        active_budget.validate_request_tokens(est_prompt_tokens)
    except (OSError, RuntimeError, ValueError) as exc:
        print(f"driftread: {exc}", file=sys.stderr)
        return 1

    asks_dir = os.path.join(corpus_dir, "asks")
    os.makedirs(asks_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    clk = clock if clock is not None else time.monotonic
    slp = sleep if sleep is not None else time.sleep
    stderr_isatty = False
    try:
        stderr_isatty = bool(sys.stderr.isatty())
    except Exception:
        stderr_isatty = False

    answer, meta = _execute_savant_stream(
        payload=payload,
        api_url=resolved_url,
        api_key=api_key,
        req_model=resolved_model,
        effort=effort,
        lens_name="ask",
        max_tokens=max_tokens,
        structured_output=True,
        corpus_sha256=corpus_sha256,
        prefix_sha256=prefix_sha256,
        prompt_bytes=prompt_bytes,
        est_prompt_tokens=est_prompt_tokens,
        budget=active_budget,
        budget_lock=budget_lock,
        timeout=timeout,
        clock=clk,
        sleep=slp,
        jitter_fn=jitter_fn,
        progress_enabled=stderr_isatty,
        progress_interval_sec=progress_interval_sec,
        progress_stream=sys.stderr,
    )

    _write_text(os.path.join(asks_dir, f"{stamp}-answer.md"), answer)
    _write_json(os.path.join(asks_dir, f"{stamp}-meta.json"), meta)
    print(_format_run_summary(meta))
    if meta.get("diagnosis"):
        print(meta["diagnosis"])
    if meta.get("error") or meta.get("diagnosis"):
        return 1

    try:
        parsed = json.loads(answer)
    except json.JSONDecodeError as exc:
        print(f"driftread ask: invalid JSON in answer: {exc}", file=sys.stderr)
        return 1
    if isinstance(parsed, Mapping) and isinstance(parsed.get("findings"), list):
        findings = parsed["findings"]
    elif isinstance(parsed, list):
        findings = parsed
    else:
        print("driftread ask: expected JSON object with 'findings' array", file=sys.stderr)
        return 1

    findings_path = os.path.join(asks_dir, f"{stamp}-findings.json")
    _write_json(findings_path, findings)
    print(f"ask: {len(findings)} finding(s) written to {findings_path}")
    for idx, item in enumerate(findings, 1):
        if isinstance(item, Mapping):
            print(
                f"  {idx}. {item.get('target_file')} l.{item.get('target_line')} "
                f"[{item.get('confidence', '?')}]: {item.get('what', '')}"
            )
    return 0
