#!/usr/bin/env python3
"""driftlib/contracts.py — Frozen Phase-0 Contracts, Constants & Schemas for driftread v2 (Rev 7).

Golden Rule for Parallel Multi-Agent Workstreams (Tracks A-E):
Once Phase 0 freezes `v2.0.0-contracts`, no parallel track may alter function signatures,
dataclass fields, JSON keys, or SubQ wire schemas defined here without an explicit
Contract Change Request (CCR). Python 3.11+ standard library ONLY (zero third-party deps).

Provisional External Service Notice:
All Subquadratic endpoint URLs, model IDs, context windows, organization quotas, list prices,
and wire behaviors below encode December 2026 design assumptions and remain provisional
until confirmed against live authenticated provider traces in Phase 4.
"""
from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import asdict, dataclass
from fractions import Fraction
import hashlib
import json
import math
import random
import re
from typing import Any, Literal
import unicodedata

# ---------------------------------------------------------------------------
# 1. Subquadratic Savant 1.4 & Snap 1.3 Platform Constants (Provisional, Dec 2026)
# ---------------------------------------------------------------------------

SAVANT_CHAT_URL_DEFAULT = "https://api.subq.ai/v1/chat/completions"
SNAP_DECISIONS_URL_DEFAULT = "https://api.subq.ai/v1/systemone"

SAVANT_MODEL_DEFAULT = "subq-savant-1.4"
SNAP_MODEL_DEFAULT = "subq-snap-1.3"

# Savant context window, server timeout & organization quota assumptions
SAVANT_RAW_BINARY_WINDOW_TOKENS = 4_194_304
SAVANT_WINDOW_TOKENS = 4_000_000
SAVANT_SAFETY_OUTPUT_RESERVE = 200_000
SAVANT_SERVER_WALL_CAP_SEC = 1800
SAVANT_SOCKET_READ_TIMEOUT_SEC = 1920
SAVANT_ORG_TPM_INPUT = 5_000_000
SAVANT_TPM_WINDOW_SEC = 60.0
SAVANT_ORG_CONCURRENT_INPUT = 5_000_000
SAVANT_ORG_CONCURRENT_REQS = 10
SAVANT_CONCURRENT_SAFETY_FACTOR = 0.94

# Savant retry & exponential backoff constants (zero-content transient faults only)
SAVANT_RETRYABLE_HTTP_CODES: tuple[int, ...] = (429, 502, 503, 504, 529)
SAVANT_FATAL_HTTP_CODES: tuple[int, ...] = (400, 401, 402, 403, 413, 422)
SAVANT_MAX_RETRIES = 4
SAVANT_RETRY_BASE_SEC = 8.0
SAVANT_RETRY_CAP_SEC = 90.0
SAVANT_RETRY_JITTER_MIN_SEC = 0.5
SAVANT_RETRY_JITTER_MAX_SEC = 4.0

# Snap context window, batching policy, overflow recovery & organization quota assumptions
SNAP_WINDOW_TOKENS = 384_000
SNAP_BATCH_TOKEN_BUDGET = 300_000
BYTES_PER_SNAP_TOKEN = 3.0
SNAP_MAX_QUESTIONS_PER_CALL = 256
SNAP_QUESTIONS_PER_FINDING = 3
SNAP_MAX_FINDINGS_PER_BATCH = 80
SNAP_CONTEXT_WINDOW_RADIUS = 35
SNAP_EXCERPT_MAX_CHARS = 8_000
SNAP_OVERFLOW_HTTP_CODES: tuple[int, ...] = (400, 413)
SNAP_ORG_RPM = 1_200
SNAP_ORG_TPM = 6_000_000

# List pricing estimates (USD per 1,000,000 tokens, Dec 2026)
SAVANT_PRICE_IN_UNCACHED = 0.10
SAVANT_PRICE_IN_CACHED = 0.01
SAVANT_PRICE_OUT = 0.50
SNAP_PRICE_TEXT_IN = 0.04
SNAP_PRICE_OUT = 0.00

# Corpus layout, SSA breadcrumbs & token-density estimation constants
BYTES_PER_SAVANT_TOKEN = 3.15
BREADCRUMB_INTERVAL_LINES = 250
BREADCRUMB_MIN_FILE_LINES = 300
PROMPT_CACHE_KEY_PREFIX = "driftread-"
PROMPT_CACHE_KEY_HEX_LEN = 24
ZERO_SHA256 = "0" * 64

# Domain value tuples (canonical order)
ROLES: tuple[str, ...] = ("authority", "reference", "target")
EFFORTS: tuple[str, ...] = ("low", "high", "max")
CONFIDENCES: tuple[str, ...] = ("high", "medium", "low")
QUOTE_NORM_MODES: tuple[str, ...] = ("strict", "loose", "markup")
CHECK_STATUSES: tuple[str, ...] = (
    "exact",
    "near",
    "relocated",
    "far_ambiguous",
    "not found",
    "too short",
    "no such file",
    "ambiguous file",
    "bad line",
)
VERDICTS: tuple[str, ...] = ("cited", "relocated", "failed")
HOW_TAGS: tuple[str, ...] = ("file by quote", "short-exact", "loose", "loose:markup")
SNAP_CLASSIFICATIONS: tuple[str, ...] = (
    "spec_contradiction",
    "doc_overclaim",
    "code_defect",
    "authority_ambiguity",
    "false_positive_scope",
    "wording_nit",
)

# Quote verification tolerances, merge clustering thresholds & secret scrubbing floor
EXACT_SHORT_LINE_FLOOR = 8
SHORT_QUOTE_LINE_TOLERANCE = 1
MIN_QUOTE_NORM_CHARS = 12
EXACT_LINE_TOLERANCE = 3
NEAR_LINE_TOLERANCE = 50
RELOCATED_MIN_QUOTE_CHARS = 20
MERGE_TARGET_LINE_TOLERANCE = 3
MERGE_AUTHORITY_LINE_TOLERANCE = 25
MERGE_TEXT_SIMILARITY_THRESHOLD = 0.55
SECRET_MIN_FRAGMENT_LEN = 8

# Static typing Literal aliases (exact parity with domain tuples above)
Role = Literal["authority", "reference", "target"]
Effort = Literal["low", "high", "max"]
Confidence = Literal["high", "medium", "low"]
QuoteNormMode = Literal["strict", "loose", "markup"]
SnapOversizePolicy = Literal["error", "skip"]
CheckStatus = Literal[
    "exact",
    "near",
    "relocated",
    "far_ambiguous",
    "not found",
    "too short",
    "no such file",
    "ambiguous file",
    "bad line",
]
Verdict = Literal["cited", "relocated", "failed"]
SnapClassification = Literal[
    "spec_contradiction",
    "doc_overclaim",
    "code_defect",
    "authority_ambiguity",
    "false_positive_scope",
    "wording_nit",
]

# Compiled wire & validation regular expressions (evaluated via .fullmatch for wire identifiers)
HEX64_RE = re.compile(r"^[0-9a-f]{64}$")
PROMPT_CACHE_KEY_RE = re.compile(r"^driftread-[0-9a-f]{24}$")
SNAP_TAG_RE = re.compile(r"^f[0-9]{3,4}$")
CITED_LINE_PREFIX_RE = re.compile(
    r"^[ \t]*(?:[Ll](?:ines?)?\.?[ \t]*)?([1-9][0-9]*)(?:[ \t]*(?:-|\.\.)[ \t]*([1-9][0-9]*))?[ \t]*$"
)
ECHOED_LINE_PREFIX_RE = re.compile(r"^\s*\d+:\s+")
HOW_STRING_RE = re.compile(
    r"^(?:file by quote(?:, short-exact)?(?:, loose(?::markup)?)?"
    r"|short-exact(?:, loose(?::markup)?)?"
    r"|loose(?::markup)?)?$"
)
BEARER_TOKEN_RE = re.compile(r'(Bearer[ \t]+)[^\s"\'<>]+', re.IGNORECASE)
MARKUP_INLINE_RE = re.compile(
    r":[a-zA-Z0-9_+-]+:`([^`<]+?)(?:\s*<[^`>]+>)?`"
    r"|\[([^\[\]]+)\]\([^()\s]+\)"
    r"|</?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^<>]*)?>"
)


# ---------------------------------------------------------------------------
# 2. SubQ Savant Raw Structured Output Schema & Request Builders
# ---------------------------------------------------------------------------

SAVANT_RAW_FINDINGS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "required": ["findings"],
    "properties": {
        "findings": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": [
                    "target_file",
                    "target_line",
                    "target_quote",
                    "authority_file",
                    "authority_line",
                    "authority_quote",
                    "what",
                    "confidence",
                ],
                "properties": {
                    "target_file": {"type": "string"},
                    "target_line": {"type": "integer"},
                    "target_quote": {"type": "string"},
                    "authority_file": {"type": "string"},
                    "authority_line": {"type": "integer"},
                    "authority_quote": {"type": "string"},
                    "what": {"type": "string"},
                    "confidence": {
                        "type": "string",
                        "enum": ["high", "medium", "low"],
                    },
                },
            },
        }
    },
}

SAVANT_RESPONSE_FORMAT: dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "driftread_findings_v2",
        "strict": True,
        "schema": SAVANT_RAW_FINDINGS_SCHEMA,
    },
}


def is_strict_int(val: Any) -> bool:
    """Return True iff `val` is an `int` and NOT a `bool` (`isinstance(True, int)` is True in Python)."""
    return isinstance(val, int) and not isinstance(val, bool)


def is_valid_nonplaceholder_sha256(val: Any) -> bool:
    """Return True iff `val` is a 64-char lowercase hex string and NOT the all-zero placeholder."""
    return isinstance(val, str) and bool(HEX64_RE.fullmatch(val)) and val != ZERO_SHA256


def make_prompt_cache_key(prefix_sha256: str) -> str:
    """Derive deterministic SubQ `prompt_cache_key` (`driftread-<24-hex>`) from exact 64-hex `prefix_sha256`."""
    if not is_valid_nonplaceholder_sha256(prefix_sha256):
        raise ValueError(f"prefix_sha256 must be 64 non-placeholder lowercase hex chars (got {prefix_sha256!r})")
    return f"{PROMPT_CACHE_KEY_PREFIX}{prefix_sha256[:PROMPT_CACHE_KEY_HEX_LEN]}"


def build_savant_chat_request(
    prefix_text: str,
    task_text: str,
    *,
    prefix_sha256: str,
    corpus_sha256: str,
    effort: Effort = "low",
    model: str = SAVANT_MODEL_DEFAULT,
    max_tokens: int | None = None,
    structured_output: bool = True,
    lens: str = "default",
) -> dict[str, Any]:
    """Construct the 2-message cached Savant `/v1/chat/completions` JSON payload (never sets temperature)."""
    if not isinstance(model, str) or not model.strip() or "\n" in model or "\r" in model:
        raise ValueError("model must be a single-line non-empty string")
    if effort not in EFFORTS:
        raise ValueError(f"effort must be one of {EFFORTS} (got {effort!r})")
    if not is_valid_nonplaceholder_sha256(corpus_sha256):
        raise ValueError(f"corpus_sha256 must be 64 non-placeholder lowercase hex chars (got {corpus_sha256!r})")
    if max_tokens is not None:
        if not is_strict_int(max_tokens) or max_tokens < 1:
            raise ValueError(f"max_tokens must be a positive integer or None (got {max_tokens!r})")
    cache_key = make_prompt_cache_key(prefix_sha256)
    body: dict[str, Any] = {
        "model": model.strip(),
        "messages": [
            {"role": "user", "content": prefix_text},
            {"role": "user", "content": task_text},
        ],
        "stream": True,
        "stream_options": {"include_usage": True},
        "reasoning_effort": effort,
        "prompt_cache_key": cache_key,
        "metadata": {
            "app": "driftread-v2",
            "corpus_sha256": corpus_sha256,
            "effort": effort,
            "lens": lens or "default",
        },
    }
    if structured_output:
        body["response_format"] = SAVANT_RESPONSE_FORMAT
    if max_tokens is not None:
        body["max_tokens"] = max_tokens
    return body


def should_retry_savant_http(
    status_code: int,
    committed_content_chars: int,
    attempt: int,
) -> bool:
    """Return True iff an HTTP failure is transient, `committed_content_chars == 0`, and retries remain.

    `attempt` is 0-based (`0 <= attempt < SAVANT_MAX_RETRIES` may retry; negative or `>= SAVANT_MAX_RETRIES` returns False).
    Non-zero `committed_content_chars` (both positive and negative) never retries.
    """
    if not is_strict_int(status_code) or not is_strict_int(committed_content_chars) or not is_strict_int(attempt):
        raise ValueError("status_code, committed_content_chars, and attempt must be integers")
    if committed_content_chars != 0 or attempt < 0 or attempt >= SAVANT_MAX_RETRIES:
        return False
    if status_code in SAVANT_FATAL_HTTP_CODES:
        return False
    return status_code in SAVANT_RETRYABLE_HTTP_CODES


def compute_retry_delay_sec(attempt: int, jitter: float | None = None) -> float:
    """Compute bounded exponential backoff delay for 0-based retry `attempt`."""
    if not is_strict_int(attempt) or attempt < 0:
        raise ValueError(f"attempt must be a non-negative integer (got {attempt!r})")
    if isinstance(jitter, bool):
        raise ValueError("jitter must not be a boolean")
    j = (
        random.uniform(SAVANT_RETRY_JITTER_MIN_SEC, SAVANT_RETRY_JITTER_MAX_SEC)
        if jitter is None
        else float(jitter)
    )
    if j < 0.0 or not math.isfinite(j):
        raise ValueError(f"jitter must be finite and >= 0 (got {jitter!r})")
    return min(SAVANT_RETRY_CAP_SEC, (2 ** attempt) * SAVANT_RETRY_BASE_SEC + j)


# ---------------------------------------------------------------------------
# 3. SubQ Snap 1.3 Typed Decision Builders, Window Trimming, Batching & Parser (/v1/systemone)
# ---------------------------------------------------------------------------

def find_normalized_char_span(
    body: str,
    raw_quote: str,
    *,
    start_line: int | None = None,
    end_line: int | None = None,
    cited_line: int | None = None,
) -> tuple[int, int] | None:
    """Locate half-open character span `(start, end)` in `body` for the selected/verified `raw_quote` occurrence.

    Executes the exact locator normalization order across `strict`, `loose`, and `markup` modes on the
    unnumbered source view first (stripping synthetic `<lineno>: ` labels and skipping `===== CONT: ... =====`
    anchors before matching, so quotes echoing line labels like `'36: 36: alpha text'` never match synthetic
    line prefixes), applies whole-string `NFKC` cluster span mapping and `:role:` -> `[label](url)` -> `<tag>`
    reductions, enumerates all normalized occurrences with their `(hit_start_line, hit_end_line)` spans,
    selects the occurrence matching `(start_line, end_line)` (or resolving competing spans by `cited_line`
    offset), and maps the chosen occurrence back to half-open character coordinates in `body`.

    Unnumbered bodies (no `<lineno>: ` label and no `===== CONT: ... =====` anchor on any line) carry no
    absolute line coordinates, so the verified occurrence is selected by its physical line shape instead.
    Each normalized occurrence is tagged with the physical lines it covers in `body`, and the physical line
    an occurrence starts on is taken as `start_line`. With `end_line`, only occurrences covering exactly
    `end_line - start_line + 1` physical lines qualify. Qualifying occurrences that all start on ONE physical
    line are then ranked exactly like numbered text (exact `[start_line, end_line]` span first, else the
    minimum `line_offset(cited_line, start, end)`, else a span at least as long as the quote; ties go to the
    earliest character position). Qualifying occurrences that start on DIFFERENT physical lines cannot be
    anchored to `start_line` and raise `ValueError` instead of silently returning the earliest copy. With
    no `start_line`, occurrences on more than one physical line span raise the same way. With no
    `start_line`, `end_line`, or `cited_line` at all, no verified occurrence was requested and the first
    occurrence is returned.
    """
    if start_line is not None and (not is_strict_int(start_line) or start_line < 1):
        raise ValueError(f"start_line must be a positive strict integer or None (got {start_line!r})")
    if end_line is not None:
        if not is_strict_int(end_line) or end_line < 1:
            raise ValueError(f"end_line must be a positive strict integer or None (got {end_line!r})")
        if start_line is not None and end_line < start_line:
            raise ValueError(f"end_line ({end_line}) must be >= start_line ({start_line})")
    if cited_line is not None and (not is_strict_int(cited_line) or cited_line < 1):
        raise ValueError(f"cited_line must be a positive strict integer or None (got {cited_line!r})")
    if not isinstance(body, str) or not isinstance(raw_quote, str) or not body or not raw_quote:
        return None
    q_clean = strip_echoed_line_prefix(raw_quote).strip()
    if not q_clean:
        return None

    rst_role_re = re.compile(r":[a-zA-Z0-9_+-]+:`([^`<]+?)(?:\s*<[^`>]+>)?`")
    md_link_re = re.compile(r"\[([^\[\]]+)\]\([^()\s]+\)")
    html_tag_re = re.compile(r"</?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^<>]*)?>")
    cont_hdr_re = re.compile(r"^===== CONT: .+ =====$")
    num_pre_re = re.compile(r"^(\s*(\d+):\s?)")

    def _is_nfkc_continuation(ch: str) -> bool:
        cp = ord(ch)
        if unicodedata.combining(ch) != 0:
            return True
        if (0x1160 <= cp <= 0x11FF) or (0xD7B0 <= cp <= 0xD7FF):
            return True
        decomp = unicodedata.normalize("NFKC", ch)
        if decomp:
            c0 = decomp[0]
            cp0 = ord(c0)
            if unicodedata.combining(c0) != 0 or (0x1160 <= cp0 <= 0x11FF) or (0xD7B0 <= cp0 <= 0xD7FF):
                return True
        return False

    def _nfkc_with_spans(s: str, spans: list[tuple[int, int]]) -> tuple[str, list[tuple[int, int]]]:
        if not s:
            return "", []
        if s.isascii():
            return s, list(spans)
        whole = unicodedata.normalize("NFKC", s)
        clusters: list[list[Any]] = []
        n_len = len(s)
        i = 0
        while i < n_len:
            j = i + 1
            while j < n_len and _is_nfkc_continuation(s[j]):
                j += 1
            clusters.append([s[i:j], spans[i][0], spans[j - 1][1], unicodedata.normalize("NFKC", s[i:j])])
            i = j
        if "".join(c[3] for c in clusters) != whole:
            merged_c: list[list[Any]] = [clusters[0]]
            for nxt in clusters[1:]:
                prev = merged_c[-1]
                comb_raw = prev[0] + nxt[0]
                comb_norm = unicodedata.normalize("NFKC", comb_raw)
                if comb_norm != prev[3] + nxt[3]:
                    prev[0] = comb_raw
                    prev[2] = nxt[2]
                    prev[3] = comb_norm
                else:
                    merged_c.append(nxt)
            clusters = merged_c
        out_chars: list[str] = []
        out_spans: list[tuple[int, int]] = []
        for _raw_piece, rs, re_, norm_piece in clusters:
            for ch in norm_piece:
                out_chars.append(ch)
                out_spans.append((rs, re_))
        return "".join(out_chars), out_spans

    def _sub_with_spans(
        pattern: re.Pattern[str],
        s: str,
        spans: list[tuple[int, int]],
        *,
        keep_group1: bool,
    ) -> tuple[str, list[tuple[int, int]]]:
        if not s:
            return "", []
        out_c: list[str] = []
        out_sp: list[tuple[int, int]] = []
        cur = 0
        for m in pattern.finditer(s):
            ms, me = m.start(), m.end()
            if cur < ms:
                out_c.append(s[cur:ms])
                out_sp.extend(spans[cur:ms])
            if keep_group1:
                g1s, g1e = m.start(1), m.end(1)
                if g1s != -1 and g1s < g1e:
                    sub_sp = list(spans[g1s:g1e])
                    if me - ms <= 512:
                        sub_sp[0] = (min(sub_sp[0][0], spans[ms][0]), sub_sp[0][1])
                        sub_sp[-1] = (sub_sp[-1][0], max(sub_sp[-1][1], spans[me - 1][1]))
                    out_c.append(s[g1s:g1e])
                    out_sp.extend(sub_sp)
            cur = me
        if cur < len(s):
            out_c.append(s[cur:])
            out_sp.extend(spans[cur:])
        return "".join(out_c), out_sp

    def _normalize_line_with_spans(
        s: str,
        spans: list[tuple[int, int]],
        mode: QuoteNormMode,
    ) -> tuple[str, list[tuple[int, int]]]:
        s1, sp1 = _nfkc_with_spans(s, spans)
        if mode == "markup":
            s1, sp1 = _sub_with_spans(rst_role_re, s1, sp1, keep_group1=True)
            s1, sp1 = _sub_with_spans(md_link_re, s1, sp1, keep_group1=True)
            s1, sp1 = _sub_with_spans(html_tag_re, s1, sp1, keep_group1=False)
        norm_chars: list[str] = []
        norm_spans: list[tuple[int, int]] = []
        in_ws = True
        for ch, sp in zip(s1, sp1):
            if ch in "\u2010\u2011\u2012\u2013\u2014\u2015\u2212":
                ech_seq = "-"
            elif ch in "\u2018\u2019\u201a\u201b":
                ech_seq = "'"
            elif ch in "\u201c\u201d\u201e\u201f":
                ech_seq = '"'
            elif ch == "\u2026":
                ech_seq = "..."
            else:
                ech_seq = ch
            for subch in ech_seq:
                if mode in ("loose", "markup") and subch in "`*_":
                    continue
                if subch.isspace():
                    if not in_ws and norm_chars:
                        norm_chars.append(" ")
                        norm_spans.append(sp)
                        in_ws = True
                else:
                    norm_chars.append(subch)
                    norm_spans.append(sp)
                    in_ws = False
        if norm_chars and norm_chars[-1] == " ":
            norm_chars.pop()
            norm_spans.pop()
        return "".join(norm_chars), norm_spans

    raw_line_slices: list[tuple[str, int, int]] = []
    cursor = 0
    for piece in body.splitlines(keepends=True):
        stripped_eol = piece.rstrip("\r\n")
        ls = cursor
        le = cursor + len(stripped_eol)
        raw_line_slices.append((stripped_eol, ls, le))
        cursor += len(piece)

    plain_views: list[tuple[str, list[tuple[int, int]], int | None]] = [
        (ln_str, [(k, k + 1) for k in range(ls, le)], None) for ln_str, ls, le in raw_line_slices
    ]
    has_numbered_or_cont = any(
        bool(num_pre_re.match(ln_str)) or bool(cont_hdr_re.match(ln_str)) for ln_str, _, _ in raw_line_slices
    )
    unnumbered_views: list[tuple[str, list[tuple[int, int]], int | None]] = []
    if has_numbered_or_cont:
        last_lno: int | None = None
        for ln_str, ls, le in raw_line_slices:
            if cont_hdr_re.match(ln_str):
                continue
            m_pre = num_pre_re.match(ln_str)
            if m_pre:
                pre_len = len(m_pre.group(1))
                cur_lno: int | None = int(m_pre.group(2))
                last_lno = cur_lno
            else:
                pre_len = 0
                cur_lno = last_lno
            unnumbered_views.append(
                (ln_str[pre_len:], [(k, k + 1) for k in range(ls + pre_len, le)], cur_lno)
            )

    # Unnumbered bodies: tag each physical line with its 0-based index so a hit's physical line span is known
    # (the only coordinate an unnumbered window has), and select by that shape whenever the caller supplied
    # any line coordinate. Numbered bodies and coordinate-free lookups keep the absolute/first-hit paths.
    relative_mode = (not has_numbered_or_cont) and (
        start_line is not None or end_line is not None or cited_line is not None
    )
    if relative_mode:
        relative_views: list[tuple[str, list[tuple[int, int]], int | None]] = [
            (ln_str, sp, rel_idx) for rel_idx, (ln_str, sp, _none) in enumerate(plain_views)
        ]
        candidate_views = [relative_views]
    else:
        candidate_views = [unnumbered_views, plain_views] if has_numbered_or_cont else [plain_views]
    q_line_count = max(1, len(q_clean.splitlines()))

    def _relative_pick(
        hits: list[tuple[int, int, int | None, int | None]],
        *,
        require_shape: bool,
    ) -> tuple[int, int] | None:
        """Select the verified occurrence in an unnumbered body, or raise when physical lines cannot anchor it."""
        def _n_lines(h: tuple[int, int, int | None, int | None]) -> int:
            return int(h[3]) - int(h[2]) + 1  # type: ignore[arg-type]

        if start_line is None:
            if len({(h[2], h[3]) for h in hits}) > 1:
                raise _ambiguous_unnumbered(len(hits))
            return (hits[0][0], hits[0][1])
        if end_line is not None:
            want = end_line - start_line + 1
            exact = [h for h in hits if _n_lines(h) == want]
            if exact:
                if len({h[2] for h in exact}) > 1:
                    raise _ambiguous_unnumbered(len(exact))
                return (exact[0][0], exact[0][1])
            if require_shape:
                return None
        if len({h[2] for h in hits}) > 1:
            raise _ambiguous_unnumbered(len(hits))
        if cited_line is not None:
            best_r = min(
                hits,
                key=lambda h: (line_offset(cited_line, start_line, start_line + _n_lines(h) - 1), h[0]),
            )
        else:
            best_r = min(hits, key=lambda h: (0 if _n_lines(h) >= q_line_count else 1, h[0]))
        return (best_r[0], best_r[1])

    def _ambiguous_unnumbered(n_hits: int) -> ValueError:
        return ValueError(
            f"Ambiguous quote occurrence in unnumbered text: {n_hits} normalized occurrences on different physical "
            f"lines cannot be told apart by start_line={start_line!r}, end_line={end_line!r}, "
            f"cited_line={cited_line!r}; refusing to pick the earliest copy (supply numbered `<line>: ...` text so "
            "the verified occurrence can be selected)"
        )

    def _pick_occurrence(
        hits: list[tuple[int, int, int | None, int | None]],
    ) -> tuple[int, int] | None:
        if not hits:
            return None
        has_line_tags = any(h[2] is not None and h[3] is not None for h in hits)
        if has_line_tags and start_line is not None and end_line is not None:
            exact_hits = [h for h in hits if h[2] == start_line and h[3] == end_line]
            if exact_hits:
                if cited_line is not None:
                    best_e = min(
                        exact_hits,
                        key=lambda h: (line_offset(cited_line, int(h[2]), int(h[3])), int(h[2]), h[0]),
                    )
                    return (best_e[0], best_e[1])
                return (exact_hits[0][0], exact_hits[0][1])
        if has_line_tags and start_line is not None:
            s_hits = [h for h in hits if h[2] == start_line and h[3] is not None]
            if s_hits:
                if cited_line is not None:
                    best_s = min(
                        s_hits,
                        key=lambda h: (line_offset(cited_line, int(h[2]), int(h[3])), int(h[2]), h[0]),
                    )
                else:
                    best_s = min(
                        s_hits,
                        key=lambda h: (0 if (int(h[3]) - int(h[2]) + 1) >= q_line_count else 1, h[0]),
                    )
                return (best_s[0], best_s[1])
        if has_line_tags and end_line is not None:
            e_hits = [h for h in hits if h[3] == end_line]
            if e_hits:
                return (e_hits[0][0], e_hits[0][1])
        if has_line_tags and cited_line is not None:
            num_hits = [h for h in hits if h[2] is not None and h[3] is not None]
            if num_hits:
                best_c = min(
                    num_hits,
                    key=lambda h: (line_offset(cited_line, int(h[2]), int(h[3])), int(h[2]), h[0]),
                )
                return (best_c[0], best_c[1])
        return (hits[0][0], hits[0][1])

    for line_views in candidate_views:
        first_tier_hits: list[tuple[int, int, int | None, int | None]] | None = None
        for mode in QUOTE_NORM_MODES:
            q_norm = normalize_quote(q_clean, mode)
            if not q_norm:
                continue
            hay_parts: list[str] = []
            hay_spans: list[tuple[int, int]] = []
            hay_lines: list[int | None] = []
            for seg_str, seg_sp, seg_lno in line_views:
                ln_norm, ln_sp = _normalize_line_with_spans(seg_str, seg_sp, mode)
                if not ln_norm:
                    continue
                if hay_parts:
                    hay_parts.append(" ")
                    hay_spans.append((hay_spans[-1][1], ln_sp[0][0]))
                    hay_lines.append(seg_lno)
                hay_parts.append(ln_norm)
                hay_spans.extend(ln_sp)
                hay_lines.extend([seg_lno] * len(ln_sp))
            if not hay_parts:
                continue
            hay = "".join(hay_parts)
            hits: list[tuple[int, int, int | None, int | None]] = []
            pos = hay.find(q_norm)
            while pos != -1:
                end_pos = pos + len(q_norm) - 1
                hits.append((hay_spans[pos][0], hay_spans[end_pos][1], hay_lines[pos], hay_lines[end_pos]))
                pos = hay.find(q_norm, pos + 1)
            if not hits:
                continue
            if first_tier_hits is None:
                first_tier_hits = hits
            if relative_mode:
                picked_rel = _relative_pick(hits, require_shape=True)
                if picked_rel is not None:
                    return picked_rel
                continue
            if start_line is not None and end_line is not None and any(h[2] is not None for h in hits):
                if any(h[2] == start_line and h[3] == end_line for h in hits):
                    picked = _pick_occurrence(hits)
                    if picked is not None:
                        return picked
                continue
            picked = _pick_occurrence(hits)
            if picked is not None:
                return picked
        if first_tier_hits is not None:
            if relative_mode:
                # No occurrence has the supplied `[start_line, end_line]` shape in any mode: fall back to the
                # shape-free ranking, which still refuses occurrences that start on different physical lines.
                return _relative_pick(first_tier_hits, require_shape=False)
            picked_fallback = _pick_occurrence(first_tier_hits)
            if picked_fallback is not None:
                return picked_fallback

    first_q_line = q_clean.splitlines()[0].strip()
    if first_q_line:
        active_views = unnumbered_views if has_numbered_or_cont else plain_views
        for seg_str, seg_sp, seg_lno in active_views:
            if start_line is not None and seg_lno is not None and seg_lno != start_line:
                continue
            sub_idx = seg_str.find(first_q_line)
            if sub_idx != -1 and seg_sp:
                end_sub = min(len(seg_sp) - 1, sub_idx + len(first_q_line) - 1)
                return (seg_sp[sub_idx][0], seg_sp[end_sub][1])
        for seg_str, seg_sp, _seg_lno in active_views:
            sub_idx = seg_str.find(first_q_line)
            if sub_idx != -1 and seg_sp:
                end_sub = min(len(seg_sp) - 1, sub_idx + len(first_q_line) - 1)
                return (seg_sp[sub_idx][0], seg_sp[end_sub][1])
    return None


def trim_snap_window(
    window: str,
    *,
    actual_line: int,
    actual_end_line: int | None = None,
    cited_line: int | None = None,
    quote: str = "",
    max_chars: int = SNAP_EXCERPT_MAX_CHARS,
) -> str:
    """Trim an excerpt window to at most `max_chars` while preserving the verified source occurrence.

    Trimming contract:
      1. If `len(window) <= max_chars`, returns `window` unchanged.
      2. For numbered windows (`<line>: ...`), identifies the resolved line span `[actual_line, end_line]`
         (using `actual_end_line` when supplied, or enumerating all unnumbered normalized `quote` occurrences
         starting at `actual_line` and resolving competing spans via `cited_line` offset identically to
         `classify_quote_match`) and expands symmetrically outward line-by-line within `max_chars`. If the raw
         resolved span itself fits `<= max_chars`, preserves 100% of `core_raw` intact.
      3. When `len(core_raw) > max_chars` (or `window` is unnumbered), locates the verified occurrence matching
         `(actual_line, inferred_end)` in the unnumbered source view via `find_normalized_char_span`, maps its
         interval back to the numbered `core_raw`, preserves the active leading `<line>: ` prefix, and centers
         the remaining budget around that chosen occurrence without cutting matched evidence.
      4. An unnumbered `window` has no line labels, so `find_normalized_char_span` selects the occurrence by
         physical line shape (see its docstring) and the same verified interval is carried into the clip. If
         copies of `quote` on different physical lines cannot be told apart, this raises `ValueError` instead
         of clipping around the earliest copy. Windows of at most `max_chars` are still returned unchanged.
    """
    if not is_strict_int(actual_line) or actual_line < 1:
        raise ValueError(f"actual_line must be >= 1 (got {actual_line!r})")
    if actual_end_line is not None and (not is_strict_int(actual_end_line) or actual_end_line < actual_line):
        raise ValueError(f"actual_end_line must be >= actual_line or None (got {actual_end_line!r})")
    if cited_line is not None and (not is_strict_int(cited_line) or cited_line < 1):
        raise ValueError(f"cited_line must be >= 1 or None (got {cited_line!r})")
    if not is_strict_int(max_chars) or max_chars < 32:
        raise ValueError(f"max_chars must be >= 32 (got {max_chars!r})")
    if not isinstance(window, str) or not isinstance(quote, str):
        raise ValueError("window and quote must be strings")
    if len(window) <= max_chars:
        return window

    def _clip_core(core_text: str, top_cut: bool, bot_cut: bool, *, span_end_line: int | None) -> str:
        raw_span = (
            find_normalized_char_span(
                core_text,
                quote,
                start_line=actual_line,
                end_line=span_end_line,
                cited_line=cited_line,
            )
            if quote
            else None
        )
        prefix_m = re.match(r"^\s*\d+:\s?", core_text)
        prefix = prefix_m.group(0) if (prefix_m and len(prefix_m.group(0)) <= 20) else ""
        body = core_text[len(prefix) :]
        if raw_span is not None:
            focus_s = max(0, raw_span[0] - len(prefix))
            focus_e = max(focus_s, raw_span[1] - len(prefix))
        elif prefix:
            focus_s, focus_e = 0, 0
        else:
            mid = len(body) // 2
            focus_s, focus_e = mid, mid

        budget = max_chars - len(prefix)
        span_len = focus_e - focus_s

        if 0 < span_len <= budget and span_len > budget - 6:
            rem_exact = budget - span_len
            need_l = top_cut or (focus_s > 0)
            need_r = bot_cut or (focus_e < len(body))
            l_mark = "..." if (need_l and rem_exact >= 3) else ""
            rem_after_l = rem_exact - len(l_mark)
            r_mark = "..." if (need_r and rem_after_l >= 3) else ""
            extra = rem_after_l - len(r_mark)
            s = max(0, focus_s - (extra // 2))
            e = min(len(body), focus_e + (extra - (focus_s - s)))
            s_raw = len(prefix) + s
            nl_before = core_text.rfind("\n", 0, s_raw)
            if nl_before != -1:
                k_start = nl_before + 1
                m_k = re.match(r"^\s*\d+:\s?", core_text[k_start:])
                if m_k and len(m_k.group(0)) <= 20:
                    k_pre = m_k.group(0)
                    lead = "...\n" + k_pre + ("..." if s_raw > k_start + len(k_pre) else "")
                    e_raw = len(prefix) + e
                    s_adj = max(s_raw, k_start + len(k_pre))
                    max_body = max(0, max_chars - len(lead) - len(r_mark))
                    if e_raw - s_adj > max_body:
                        s_adj = min(max(s_adj, raw_span[0] if raw_span else s_adj), max(s_adj, e_raw - max_body))
                        e_raw = min(len(core_text), s_adj + max_body)
                    return (lead + core_text[s_adj:e_raw] + r_mark)[:max_chars]
            return (prefix + l_mark + body[s:e] + r_mark)[:max_chars]

        if span_len > budget:
            s = focus_s
            s_raw = len(prefix) + s
            nl_before = core_text.rfind("\n", 0, s_raw)
            if nl_before != -1:
                k_start = nl_before + 1
                m_k = re.match(r"^\s*\d+:\s?", core_text[k_start:])
                if m_k and len(m_k.group(0)) <= 20:
                    k_pre = m_k.group(0)
                    lead = "...\n" + k_pre + ("..." if s_raw > k_start + len(k_pre) else "")
                    r_mark = "..."
                    s_adj = max(s_raw, k_start + len(k_pre))
                    take_k = max(0, max_chars - len(lead) - len(r_mark))
                    return (lead + core_text[s_adj : s_adj + take_k] + r_mark)[:max_chars]
            need_l = top_cut or (s > 0)
            l_mark = "..." if need_l else ""
            r_mark = "..."
            take = max(0, budget - len(l_mark) - len(r_mark))
            return (prefix + l_mark + body[s : s + take] + r_mark)[:max_chars]

        rem = max(0, budget - span_len - 6)
        s = max(0, focus_s - (rem // 2))
        e = min(len(body), focus_e + (rem - (focus_s - s)))
        if e - s < budget - 6:
            if s == 0:
                e = min(len(body), budget - 6)
            elif e == len(body):
                s = max(0, len(body) - (budget - 6))
        l_mark = "..." if (top_cut or s > 0) else ""
        r_mark = "..." if (bot_cut or e < len(body)) else ""
        allowed = budget - len(l_mark) - len(r_mark)
        if e - s > allowed:
            if e - focus_s <= allowed:
                s = e - allowed
            elif focus_e - s <= allowed:
                e = s + allowed
            else:
                s = focus_s
                e = s + allowed
        s_raw = len(prefix) + s
        nl_before = core_text.rfind("\n", 0, s_raw)
        if nl_before != -1:
            k_start = nl_before + 1
            m_k = re.match(r"^\s*\d+:\s?", core_text[k_start:])
            if m_k and len(m_k.group(0)) <= 20:
                k_pre = m_k.group(0)
                lead = "...\n" + k_pre + ("..." if s_raw > k_start + len(k_pre) else "")
                e_raw = len(prefix) + e
                s_adj = max(s_raw, k_start + len(k_pre))
                max_body = max(0, max_chars - len(lead) - len(r_mark))
                if e_raw - s_adj > max_body:
                    raw_fs = raw_span[0] if raw_span is not None else s_adj
                    raw_fe = raw_span[1] if raw_span is not None else e_raw
                    if e_raw - raw_fs <= max_body:
                        s_adj = e_raw - max_body
                    elif raw_fe - s_adj <= max_body:
                        e_raw = s_adj + max_body
                    else:
                        s_adj = raw_fs
                        e_raw = min(len(core_text), s_adj + max_body)
                return (lead + core_text[s_adj:e_raw] + r_mark)[:max_chars]
        return (prefix + l_mark + body[s:e] + r_mark)[:max_chars]

    lines = window.splitlines()
    cont_line_re = re.compile(r"^===== CONT: .+ =====$")
    numbered: list[tuple[int, int | None]] = []
    for idx, ln in enumerate(lines):
        m = re.match(r"^\s*(\d+):", ln)
        numbered.append((idx, int(m.group(1)) if m else None))

    if actual_end_line is not None:
        inferred_end = actual_end_line
    else:
        q_clean = strip_echoed_line_prefix(quote).strip() if quote else ""
        q_line_cnt = max(1, len(q_clean.splitlines())) if q_clean else 1
        inferred_end = actual_line + q_line_cnt - 1
        start_indices = [idx for idx, lno in numbered if lno == actual_line]
        if q_clean and start_indices:
            s_idx = start_indices[0]
            for mode in QUOTE_NORM_MODES:
                q_norm = normalize_quote(q_clean, mode)
                if not q_norm:
                    continue
                parts_acc: list[str] = []
                ranges_acc: list[tuple[int, int, int]] = []
                cur_c = 0
                last_seen_lno = actual_line
                for idx in range(s_idx, len(lines)):
                    if cont_line_re.match(lines[idx]):
                        continue
                    lno = numbered[idx][1]
                    eff_lno = lno if lno is not None else last_seen_lno
                    last_seen_lno = eff_lno
                    raw_body = re.sub(r"^\s*\d+:\s?", "", lines[idx], count=1) if lno is not None else lines[idx]
                    part_norm = normalize_quote(raw_body, mode)
                    if not part_norm:
                        continue
                    if parts_acc:
                        cur_c += 1
                    sc = cur_c
                    ec = cur_c + len(part_norm)
                    parts_acc.append(part_norm)
                    ranges_acc.append((sc, ec, eff_lno))
                    cur_c = ec
                if not parts_acc:
                    continue
                hay_acc = " ".join(parts_acc)
                span_candidates: list[tuple[int, int, int]] = []
                pos_a = hay_acc.find(q_norm)
                while pos_a != -1:
                    end_a = pos_a + len(q_norm) - 1
                    s_l = next(ln_no for sc, ec, ln_no in ranges_acc if ec > pos_a)
                    e_l = next(ln_no for sc, ec, ln_no in reversed(ranges_acc) if sc <= end_a)
                    if s_l == actual_line:
                        span_candidates.append((s_l, e_l, pos_a))
                    pos_a = hay_acc.find(q_norm, pos_a + 1)
                if span_candidates:
                    if cited_line is not None:
                        chosen_sp = min(
                            span_candidates,
                            key=lambda sp: (line_offset(cited_line, sp[0], sp[1]), sp[0], sp[2]),
                        )
                    else:
                        chosen_sp = min(
                            span_candidates,
                            key=lambda sp: (0 if (sp[1] - sp[0] + 1) >= q_line_cnt else 1, sp[2]),
                        )
                    inferred_end = max(actual_line, chosen_sp[1])
                    break

    hit_indices = [idx for idx, lno in numbered if lno is not None and actual_line <= lno <= inferred_end]
    if not hit_indices and actual_end_line is None:
        hit_indices = [idx for idx, lno in numbered if lno == actual_line]

    if not hit_indices:
        return _clip_core(window, top_cut=False, bot_cut=False, span_end_line=actual_end_line)

    lo = min(hit_indices)
    hi = max(hit_indices)
    top_marker = "...[truncated]\n"
    bot_marker = "\n...[truncated]"

    def _render(i_lo: int, i_hi: int) -> str:
        body = "\n".join(lines[i_lo : i_hi + 1])
        pre = top_marker if i_lo > 0 else ""
        post = bot_marker if i_hi < len(lines) - 1 else ""
        return pre + body + post

    core_raw = "\n".join(lines[lo : hi + 1])
    if len(core_raw) > max_chars:
        return _clip_core(core_raw, top_cut=(lo > 0), bot_cut=(hi < len(lines) - 1), span_end_line=inferred_end)

    core_rendered = _render(lo, hi)
    if len(core_rendered) > max_chars:
        rem_m = max_chars - len(core_raw)
        pre_s = "...\n" if (lo > 0 and rem_m >= 4) else ""
        rem_m -= len(pre_s)
        post_s = "\n..." if (hi < len(lines) - 1 and rem_m >= 4) else ""
        return pre_s + core_raw + post_s

    while lo > 0 or hi < len(lines) - 1:
        grew = False
        if lo > 0 and len(_render(lo - 1, hi)) <= max_chars:
            lo -= 1
            grew = True
        if hi < len(lines) - 1 and len(_render(lo, hi + 1)) <= max_chars:
            hi += 1
            grew = True
        if not grew:
            break
    return _render(lo, hi)


@dataclass(frozen=True)
class SnapFindingExcerpt:
    """Verified finding context window prepared for SubQ Snap `/v1/systemone` batch triage."""
    tag: str
    finding_n: int
    savant_claim: str
    target_file: str
    target_cited_line: int | None
    target_actual_line: int
    target_quote: str
    target_window: str
    authority_file: str
    authority_cited_line: int | None
    authority_actual_line: int
    authority_quote: str
    authority_window: str
    target_actual_end_line: int | None = None
    authority_actual_end_line: int | None = None

    def to_state_entry(self) -> dict[str, Any]:
        """Serialize to closed `state.findings[tag]`, preserving the verified `[start, end]` occurrence under `SNAP_EXCERPT_MAX_CHARS`."""
        if not isinstance(self.tag, str) or not SNAP_TAG_RE.fullmatch(self.tag):
            raise ValueError(f"Invalid Snap finding tag: {self.tag!r}")
        if not is_strict_int(self.finding_n) or self.finding_n < 1:
            raise ValueError(f"finding_n must be a positive integer (got {self.finding_n!r})")
        if self.target_cited_line is not None and (
            not is_strict_int(self.target_cited_line) or self.target_cited_line < 1
        ):
            raise ValueError(f"target_cited_line must be >= 1 or None (got {self.target_cited_line!r})")
        if self.authority_cited_line is not None and (
            not is_strict_int(self.authority_cited_line) or self.authority_cited_line < 1
        ):
            raise ValueError(f"authority_cited_line must be >= 1 or None (got {self.authority_cited_line!r})")
        t_end = self.target_actual_end_line if self.target_actual_end_line is not None else None
        a_end = self.authority_actual_end_line if self.authority_actual_end_line is not None else None
        return {
            "finding_n": self.finding_n,
            "savant_claim": self.savant_claim,
            "target_file": self.target_file,
            "target_cited_line": self.target_cited_line,
            "target_actual_line": self.target_actual_line,
            "target_quote": self.target_quote,
            "target_window": trim_snap_window(
                self.target_window,
                actual_line=self.target_actual_line,
                actual_end_line=t_end,
                cited_line=self.target_cited_line,
                quote=self.target_quote,
                max_chars=SNAP_EXCERPT_MAX_CHARS,
            ),
            "authority_file": self.authority_file,
            "authority_cited_line": self.authority_cited_line,
            "authority_actual_line": self.authority_actual_line,
            "authority_quote": self.authority_quote,
            "authority_window": trim_snap_window(
                self.authority_window,
                actual_line=self.authority_actual_line,
                actual_end_line=a_end,
                cited_line=self.authority_cited_line,
                quote=self.authority_quote,
                max_chars=SNAP_EXCERPT_MAX_CHARS,
            ),
        }


def build_snap_questions_for_finding(tag: str) -> dict[str, dict[str, Any]]:
    """Build 3 typed Decisions API questions (`noul`, `choice`, `score`) for finding `tag` (e.g. `'f001'`)."""
    if not isinstance(tag, str) or not SNAP_TAG_RE.fullmatch(tag):
        raise ValueError(f"Snap finding tag must full-match ^f[0-9]{{3,4}}$ (got {tag!r})")
    return {
        f"{tag}_genuine": {
            "type": "noul",
            "instructions": (
                f"Evaluate item '{tag}' in state.findings. Does the TARGET excerpt make a factual claim "
                "or implement behavior that genuinely contradicts the AUTHORITY excerpt (rather than "
                "merely omitting detail, using narrower tutorial scope, or pointing at ambiguity in "
                "the authority itself)?"
            ),
            "criteria": {
                "true": "Target states or implements something directly incompatible with Authority.",
                "false": "Target and Authority are compatible once scope, context, or defaults are read accurately.",
            },
        },
        f"{tag}_class": {
            "type": "choice",
            "instructions": f"Classify item '{tag}' in state.findings into the single best category.",
            "criteria": {
                "spec_contradiction": "Target prose directly contradicts an explicit rule in Authority.",
                "doc_overclaim": "Target documentation promises stronger guarantees or broader behavior than Authority implements.",
                "code_defect": "Target source code violates an explicit validation, boundary, or execution rule in Authority.",
                "authority_ambiguity": "Authority itself contains conflicting or un-narrowed wording rather than a Target fault.",
                "false_positive_scope": "No real contradiction; Target describes a narrower example or executable-only context.",
                "wording_nit": "Technically imprecise phrasing or boundary off-by-one in prose with negligible reader impact.",
            },
        },
        f"{tag}_severity": {
            "type": "score",
            "instructions": f"Rate the practical engineering severity of item '{tag}' if genuine.",
            "criteria": [
                "1: Non-issue / false positive",
                "2: Minor wording or cosmetic boundary nit",
                "3: Confusing documentation drift that misleads users",
                "4: Clear specification contradiction or broken CLI/API contract",
                "5: Critical soundness, memory-safety, or spec-compliance bug",
            ],
        },
    }


def estimate_snap_payload_tokens(payload: Mapping[str, Any]) -> int:
    """Conservative UTF-8 token estimate for a `/v1/systemone` request payload."""
    raw_bytes = len(json.dumps(dict(payload), ensure_ascii=False).encode("utf-8"))
    return max(1, math.ceil(raw_bytes / BYTES_PER_SNAP_TOKEN))


def bisect_snap_excerpts(
    excerpts: Sequence[SnapFindingExcerpt],
) -> tuple[list[SnapFindingExcerpt], list[SnapFindingExcerpt]]:
    """Split a multi-finding Snap batch of size `N >= 2` into floor (`N // 2`) and remainder (`N - N // 2`) halves."""
    items = list(excerpts)
    if len(items) < 2:
        raise ValueError("Cannot bisect a Snap batch with fewer than 2 excerpts")
    mid = len(items) // 2
    return items[:mid], items[mid:]


def build_snap_triage_batches(
    corpus_title: str,
    excerpts: Sequence[SnapFindingExcerpt],
    *,
    model: str = SNAP_MODEL_DEFAULT,
    max_findings_per_batch: int = SNAP_MAX_FINDINGS_PER_BATCH,
    token_budget: int = SNAP_BATCH_TOKEN_BUDGET,
    on_oversize: SnapOversizePolicy = "error",
) -> list[dict[str, Any]]:
    """Pack verified finding excerpts into 1+ `/v1/systemone` request payloads obeying frozen policy ceilings.

    Enforces BOTH:
      1. Policy finding cap: `1 <= max_findings_per_batch <= SNAP_MAX_FINDINGS_PER_BATCH` (80 -> 240 <= 256 questions).
      2. Policy context budget: `1_000 <= token_budget <= SNAP_BATCH_TOKEN_BUDGET` (300,000 < 384,000 window).
    Downward overrides are permitted for testing/conservative retry; upward overrides above 80 or 300,000 raise `ValueError`.
    Empty `excerpts` returns `[]`. Single items exceeding `token_budget` raise `ValueError` (`on_oversize='error'`)
    or are skipped (`on_oversize='skip'`) without aborting remaining excerpts.
    """
    if not isinstance(model, str) or not model.strip() or "\n" in model or "\r" in model:
        raise ValueError("model must be a single-line non-empty string")
    if not is_strict_int(max_findings_per_batch) or not (1 <= max_findings_per_batch <= SNAP_MAX_FINDINGS_PER_BATCH):
        raise ValueError(
            f"max_findings_per_batch must be in 1..{SNAP_MAX_FINDINGS_PER_BATCH} (got {max_findings_per_batch!r})"
        )
    if not is_strict_int(token_budget) or not (1_000 <= token_budget <= SNAP_BATCH_TOKEN_BUDGET):
        raise ValueError(
            f"token_budget must be in 1000..{SNAP_BATCH_TOKEN_BUDGET} (got {token_budget!r})"
        )
    if on_oversize not in ("error", "skip"):
        raise ValueError(f"on_oversize must be 'error' or 'skip' (got {on_oversize!r})")

    seen_tags: set[str] = set()
    for ex in excerpts:
        if not isinstance(ex.tag, str) or not SNAP_TAG_RE.fullmatch(ex.tag):
            raise ValueError(f"Invalid Snap finding tag: {ex.tag!r}")
        if ex.tag in seen_tags:
            raise ValueError(f"Duplicate Snap finding tag: {ex.tag!r}")
        if not is_strict_int(ex.finding_n) or ex.finding_n < 1:
            raise ValueError(f"finding_n must be >= 1 (got {ex.finding_n!r})")
        if ex.target_cited_line is not None and (not is_strict_int(ex.target_cited_line) or ex.target_cited_line < 1):
            raise ValueError(f"target_cited_line must be >= 1 or None (got {ex.target_cited_line!r})")
        if ex.authority_cited_line is not None and (
            not is_strict_int(ex.authority_cited_line) or ex.authority_cited_line < 1
        ):
            raise ValueError(f"authority_cited_line must be >= 1 or None (got {ex.authority_cited_line!r})")
        if not is_strict_int(ex.target_actual_line) or ex.target_actual_line < 1:
            raise ValueError(f"target_actual_line must be >= 1 (got {ex.target_actual_line!r})")
        if not is_strict_int(ex.authority_actual_line) or ex.authority_actual_line < 1:
            raise ValueError(f"authority_actual_line must be >= 1 (got {ex.authority_actual_line!r})")
        if ex.target_actual_end_line is not None and (
            not is_strict_int(ex.target_actual_end_line) or ex.target_actual_end_line < ex.target_actual_line
        ):
            raise ValueError(
                f"target_actual_end_line must be >= target_actual_line or None (got {ex.target_actual_end_line!r})"
            )
        if ex.authority_actual_end_line is not None and (
            not is_strict_int(ex.authority_actual_end_line) or ex.authority_actual_end_line < ex.authority_actual_line
        ):
            raise ValueError(
                f"authority_actual_end_line must be >= authority_actual_line or None (got {ex.authority_actual_end_line!r})"
            )
        seen_tags.add(ex.tag)

    if not excerpts:
        return []

    def _assemble(items: list[SnapFindingExcerpt]) -> dict[str, Any]:
        findings_map: dict[str, Any] = {}
        questions_map: dict[str, Any] = {}
        for item in items:
            findings_map[item.tag] = item.to_state_entry()
            questions_map.update(build_snap_questions_for_finding(item.tag))
        return {
            "model": model.strip(),
            "state": {
                "corpus_title": corpus_title,
                "findings": findings_map,
            },
            "questions": questions_map,
        }

    batches: list[dict[str, Any]] = []
    current: list[SnapFindingExcerpt] = []
    for ex in excerpts:
        single_payload = _assemble([ex])
        if estimate_snap_payload_tokens(single_payload) > token_budget:
            if on_oversize == "skip":
                continue
            raise ValueError(f"Single Snap excerpt {ex.tag!r} exceeds token_budget ({token_budget})")
        candidate = current + [ex]
        if len(candidate) <= max_findings_per_batch and estimate_snap_payload_tokens(_assemble(candidate)) <= token_budget:
            current = candidate
        else:
            batches.append(_assemble(current))
            current = [ex]
    if current:
        batches.append(_assemble(current))
    return batches


def parse_snap_triage_response(
    response_obj: Mapping[str, Any],
    tag: str,
    *,
    model: str = SNAP_MODEL_DEFAULT,
) -> dict[str, Any]:
    """Extract and normalize `(genuine_prob, classification, classification_confidence, severity_score)` for `tag`."""
    if not isinstance(tag, str) or not SNAP_TAG_RE.fullmatch(tag):
        raise ValueError(f"Invalid Snap finding tag: {tag!r}")
    answers = response_obj.get("decisions") or response_obj.get("answers") or response_obj.get("results") or response_obj
    if not isinstance(answers, Mapping):
        raise ValueError("Snap response does not contain a decisions mapping")

    def _finite_num(val: Any, label: str) -> float:
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val):
            raise ValueError(f"Non-finite or non-numeric Snap score for {label}: {val!r}")
        return float(val)

    def _dist(qkey: str) -> Mapping[str, Any]:
        entry = answers.get(qkey)
        if not isinstance(entry, Mapping):
            raise ValueError(f"Missing Snap decision for {qkey!r}")
        inner = entry.get("probabilities") or entry.get("distribution") or entry.get("scores") or entry
        if not isinstance(inner, Mapping):
            raise ValueError(f"Malformed probability mapping for {qkey!r}")
        return inner

    gen_entry = answers.get(f"{tag}_genuine")
    if isinstance(gen_entry, (int, float)) and not isinstance(gen_entry, bool):
        genuine_prob = _finite_num(gen_entry, f"{tag}_genuine")
    else:
        gdist = _dist(f"{tag}_genuine")
        if "true" in gdist:
            genuine_prob = _finite_num(gdist["true"], f"{tag}_genuine.true")
        elif "probability" in gdist:
            genuine_prob = _finite_num(gdist["probability"], f"{tag}_genuine.probability")
        else:
            raise ValueError(f"Cannot extract 'true' probability for {tag}_genuine")
    genuine_prob = round(min(1.0, max(0.0, genuine_prob)), 6)

    cdist = _dist(f"{tag}_class")
    best_cls: str | None = None
    best_conf = -1.0
    for cls_name in SNAP_CLASSIFICATIONS:
        if cls_name in cdist:
            p = _finite_num(cdist[cls_name], f"{tag}_class.{cls_name}")
            if p > best_conf:
                best_conf = p
                best_cls = cls_name
    if best_cls is None:
        raw_choice = answers.get(f"{tag}_class", {})
        if isinstance(raw_choice, Mapping) and raw_choice.get("choice") in SNAP_CLASSIFICATIONS:
            best_cls = str(raw_choice["choice"])
            best_conf = _finite_num(raw_choice.get("confidence", 1.0), f"{tag}_class.confidence")
        else:
            raise ValueError(f"No valid classification in {SNAP_CLASSIFICATIONS} for {tag}_class")
    cls_conf = round(min(1.0, max(0.0, best_conf)), 6)

    sev_entry = answers.get(f"{tag}_severity")
    if isinstance(sev_entry, (int, float)) and not isinstance(sev_entry, bool):
        sev_score = _finite_num(sev_entry, f"{tag}_severity")
    elif isinstance(sev_entry, Mapping) and "expected" in sev_entry and sev_entry["expected"] is not None:
        sev_score = _finite_num(sev_entry["expected"], f"{tag}_severity.expected")
    elif isinstance(sev_entry, Mapping) and "score" in sev_entry and sev_entry["score"] is not None:
        sev_score = _finite_num(sev_entry["score"], f"{tag}_severity.score")
    else:
        sdist = _dist(f"{tag}_severity")
        weighted, total_w = 0.0, 0.0
        for k, v in sdist.items():
            m = re.match(r"^\s*([1-5])\b", str(k))
            if m:
                w = _finite_num(v, f"{tag}_severity.{k}")
                if w < 0.0:
                    raise ValueError(f"Negative probability weight {w} in {tag}_severity")
                weighted += int(m.group(1)) * w
                total_w += w
        if total_w <= 0.0:
            raise ValueError(f"Cannot derive 1..5 severity score for {tag}_severity")
        sev_score = weighted / total_w
    sev_score = round(min(5.0, max(1.0, sev_score)), 6)

    resolved_model = str(response_obj.get("model") or model).strip() or SNAP_MODEL_DEFAULT
    return {
        "model": resolved_model,
        "genuine_prob": genuine_prob,
        "classification": best_cls,
        "classification_confidence": cls_conf,
        "severity_score": sev_score,
    }


# ---------------------------------------------------------------------------
# 4. Shared Security, Billing, Rolling-TPM Budget, Quote-Boundary & Distance Helpers
# ---------------------------------------------------------------------------

def find_key_intervals(text: str, key: str, min_frag: int) -> list[tuple[int, int, bool]]:
    """Compute merged `(start, end, covers_full_key)` intervals of `key` / `>= min_frag` fragments on `text`."""
    n = len(key)
    if not key or not text:
        return []
    tlen = len(text)
    if n < min_frag:
        intervals = [(i, i + n, True) for i in range(tlen - n + 1) if text[i : i + n] == key]
    else:
        seeds: set[str] = {key[i : i + min_frag] for i in range(n - min_frag + 1)}
        intervals = []
        for pos in range(tlen - min_frag + 1):
            window = text[pos : pos + min_frag]
            if window not in seeds:
                continue
            best_len = min_frag
            start_idx = key.find(window)
            while start_idx != -1:
                ext = min_frag
                while start_idx + ext < n and pos + ext < tlen and key[start_idx + ext] == text[pos + ext]:
                    ext += 1
                if ext > best_len:
                    best_len = ext
                start_idx = key.find(window, start_idx + 1)
            intervals.append((pos, pos + best_len, best_len == n))
    if not intervals:
        return []

    merged: list[tuple[int, int, bool]] = []
    cur_s, cur_e, cur_full = intervals[0]
    for s, e, is_full in intervals[1:]:
        if s < cur_e:
            if e > cur_e:
                cur_e = e
            cur_full = cur_full or is_full
        else:
            merged.append((cur_s, cur_e, cur_full))
            cur_s, cur_e, cur_full = s, e, is_full
    merged.append((cur_s, cur_e, cur_full))
    return merged


def redact_key_fragments(text: str, key: str, min_frag: int = SECRET_MIN_FRAGMENT_LEN) -> str:
    """Scrub the exact union of all contiguous `key` substrings of length `>= min_frag` in `text`.

    Finds every maximal match interval `[pos, pos + best_len)` on the original `text` across all
    positions `pos` BEFORE substitution, merges overlapping intervals (`next_start < cur_end`),
    and emits `<redacted-key>` when a merged interval covers a full `key` match (`best_len == len(key)`)
    or `<redacted-key-fragment>` otherwise. Guarantees zero leaked tail characters on overlapping
    keys or overlapping `>= min_frag` fragments.
    """
    if not is_strict_int(min_frag) or min_frag < 1:
        raise ValueError(f"min_frag must be >= 1 (got {min_frag!r})")
    if len(key) < min_frag or not text:
        return text
    merged = find_key_intervals(text, key, min_frag)
    if not merged:
        return text
    out: list[str] = []
    cursor = 0
    for s, e, is_full in merged:
        if cursor < s:
            out.append(text[cursor:s])
        out.append("<redacted-key>" if is_full else "<redacted-key-fragment>")
        cursor = e
    if cursor < len(text):
        out.append(text[cursor:])
    return "".join(out)


def redact_secrets(raw_text: str, api_key: str | None = None, max_len: int = 2000) -> str:
    r"""Scrub Bearer tokens and the union of full/partial `api_key` matches BEFORE character slicing.

    Source-coordinate interval-union algorithm (protects emitted markers while covering `Bearer` boundaries):
      1. Locate all unquoted `Bearer <token>` token spans `[m.end(1), m.end())` (`[^\s"'<>]+`) AND all
         configured `api_key.strip()` full-key / `>= SECRET_MIN_FRAGMENT_LEN` (8-char) fragment intervals
         directly on the original `raw_text` BEFORE emitting any replacement markers — so synthetic keys
         containing marker words (`"redacted-token"`) never match generated markers, AND keys/fragments
         intersecting the retained `"Bearer "` scheme prefix (e.g. `"ABCDEBearer"`, `"ABCDEBearerZZZZ"`)
         are still detected and scrubbed completely.
      2. Merge strictly overlapping intervals on `raw_text`: any key/fragment interval completely contained
         inside a `Bearer <token>` value span (`[m.end(1), m.end())`) is subsumed by `<redacted-token>`,
         leaving `"Bearer <redacted-token>"`; any key/fragment interval outside or crossing a `Bearer `
         prefix boundary emits `<redacted-key>` (if covering a full key) or `<redacted-key-fragment>`.
      3. Slice the scrubbed string last to at most `max_len` Unicode code points (`len(result) <= max_len`).
    """
    if not is_strict_int(max_len) or max_len < 0:
        raise ValueError(f"max_len must be a non-negative integer (got {max_len!r})")
    src = raw_text or ""
    key = (api_key or "").strip()

    token_spans = [(m.end(1), m.end()) for m in BEARER_TOKEN_RE.finditer(src)]
    key_spans = find_key_intervals(src, key, SECRET_MIN_FRAGMENT_LEN) if key else []

    events: list[tuple[int, int, str]] = [(ts, te, "token") for ts, te in token_spans]
    for ks, ke, is_full in key_spans:
        events.append((ks, ke, "key" if is_full else "frag"))
    if not events:
        return src[:max_len]

    events.sort(key=lambda ev: (ev[0], -ev[1], 0 if ev[2] == "token" else 1))
    merged_ev: list[list[Any]] = [
        [
            events[0][0],
            events[0][1],
            {events[0][2]},
            (events[0][0], events[0][1]) if events[0][2] == "token" else None,
        ]
    ]
    for s, e, kind in events[1:]:
        cur = merged_ev[-1]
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
            merged_ev.append([s, e, {kind}, (s, e) if kind == "token" else None])

    parts: list[str] = []
    pos = 0
    for s, e, kinds, tok_exact in merged_ev:
        if pos < s:
            parts.append(src[pos:s])
        if tok_exact is not None:
            parts.append("<redacted-token>")
        elif "key" in kinds:
            parts.append("<redacted-key>")
        elif "frag" in kinds:
            parts.append("<redacted-key-fragment>")
        else:
            parts.append("<redacted-token>")
        pos = e
    if pos < len(src):
        parts.append(src[pos:])
    return "".join(parts)[:max_len]


def compute_savant_cost_usd(usage: Mapping[str, Any] | None) -> dict[str, float] | None:
    """Compute list-price USD cost estimate and prefix-cache savings from a Savant `usage` block.

    - Returns `None` if `usage` is `None`, empty `{}`, or lacks a non-null `prompt_tokens` key.
    - Raises `ValueError` if any present count (`prompt_tokens`, `completion_tokens`, `total_tokens`,
      `prompt_tokens_details.cached_tokens`, `completion_tokens_details.reasoning_tokens`) is boolean,
      non-integer (including integral floats like `100.0`, which Python `is_strict_int` rejects even
      though JSON Schema Draft 2020-12 mathematical `integer` accepts `100.0`), `None` when key is
      explicitly present, or negative.
    - Charges `completion_tokens` once at `SAVANT_PRICE_OUT` ($0.50/M), covering reasoning + visible output.
    """
    if usage is None:
        return None
    if not isinstance(usage, Mapping):
        raise ValueError("usage must be a mapping or None")
    if not usage or usage.get("prompt_tokens") is None:
        return None

    def _nonneg_int(val: Any, field_name: str) -> int:
        if not is_strict_int(val) or val < 0:
            raise ValueError(f"{field_name} must be a non-negative integer (got {val!r})")
        return val

    prompt_toks = _nonneg_int(usage["prompt_tokens"], "prompt_tokens")
    comp_toks = _nonneg_int(usage["completion_tokens"], "completion_tokens") if "completion_tokens" in usage else 0
    if "total_tokens" in usage:
        _nonneg_int(usage["total_tokens"], "total_tokens")

    p_details = usage.get("prompt_tokens_details")
    if "prompt_tokens_details" in usage and p_details is None:
        raise ValueError("prompt_tokens_details must be an object when present")
    if p_details is not None:
        if not isinstance(p_details, Mapping):
            raise ValueError("prompt_tokens_details must be a mapping")
        cached_raw_int = (
            _nonneg_int(p_details["cached_tokens"], "cached_tokens") if "cached_tokens" in p_details else 0
        )
    else:
        cached_raw_int = 0

    c_details = usage.get("completion_tokens_details")
    if "completion_tokens_details" in usage and c_details is None:
        raise ValueError("completion_tokens_details must be an object when present")
    if c_details is not None:
        if not isinstance(c_details, Mapping):
            raise ValueError("completion_tokens_details must be a mapping")
        if "reasoning_tokens" in c_details:
            _nonneg_int(c_details["reasoning_tokens"], "reasoning_tokens")

    cached_toks = min(prompt_toks, cached_raw_int)
    uncached_toks = prompt_toks - cached_toks

    uncached_cost = (uncached_toks / 1_000_000.0) * SAVANT_PRICE_IN_UNCACHED
    cached_cost = (cached_toks / 1_000_000.0) * SAVANT_PRICE_IN_CACHED
    out_cost = (comp_toks / 1_000_000.0) * SAVANT_PRICE_OUT
    baseline_uncached = (prompt_toks / 1_000_000.0) * SAVANT_PRICE_IN_UNCACHED
    total = uncached_cost + cached_cost + out_cost
    return {
        "uncached_input": round(uncached_cost, 6),
        "cached_input": round(cached_cost, 6),
        "output": round(out_cost, 6),
        "total": round(total, 6),
        "cache_savings": round(max(0.0, baseline_uncached - (uncached_cost + cached_cost)), 6),
    }


def max_safe_concurrent_runs(
    est_prompt_tokens: int,
    *,
    window_tokens: int = SAVANT_WINDOW_TOKENS,
    concurrent_input_limit: int = SAVANT_ORG_CONCURRENT_INPUT,
    max_concurrent_reqs: int = SAVANT_ORG_CONCURRENT_REQS,
) -> int:
    """Compute max simultaneous Savant requests staying within `94%` of the 5M Concurrent Input pool.

    Raises `ValueError` for non-positive estimates, estimates exceeding `window_tokens` (4M),
    or estimates exceeding the safety-margined concurrent-input pool (`4.7M`).
    """
    if not is_strict_int(window_tokens) or window_tokens < 1:
        raise ValueError(f"window_tokens must be a positive integer (got {window_tokens!r})")
    if not is_strict_int(concurrent_input_limit) or concurrent_input_limit < 1:
        raise ValueError(f"concurrent_input_limit must be a positive integer (got {concurrent_input_limit!r})")
    if not is_strict_int(max_concurrent_reqs) or max_concurrent_reqs < 1:
        raise ValueError(f"max_concurrent_reqs must be a positive integer (got {max_concurrent_reqs!r})")
    if not is_strict_int(est_prompt_tokens) or est_prompt_tokens <= 0:
        raise ValueError(f"est_prompt_tokens must be a positive integer (got {est_prompt_tokens!r})")
    if est_prompt_tokens > window_tokens:
        raise ValueError(
            f"est_prompt_tokens ({est_prompt_tokens}) exceeds model window ({window_tokens})"
        )
    safe_pool = int(concurrent_input_limit * SAVANT_CONCURRENT_SAFETY_FACTOR)
    if est_prompt_tokens > safe_pool:
        raise ValueError(
            f"est_prompt_tokens ({est_prompt_tokens}) exceeds 94% concurrent input pool ({safe_pool})"
        )
    workers = min(max_concurrent_reqs, safe_pool // est_prompt_tokens)
    if workers < 1:
        raise ValueError(f"Cannot schedule request of size {est_prompt_tokens} (workers={workers})")
    return workers


def min_launch_spacing_seconds(
    est_prompt_tokens: int,
    *,
    window_tokens: int = SAVANT_WINDOW_TOKENS,
    tpm_input_limit: int = SAVANT_ORG_TPM_INPUT,
) -> float:
    """Compute exact steady-state inter-launch spacing (seconds) for `94%` of `tpm_input_limit`.

    Raises `ValueError` when `est_prompt_tokens` is non-positive, exceeds `window_tokens`, or exceeds
    the 60-second safety-margined TPM budget (`int(tpm_input_limit * 0.94)`). Never rounds positive
    token counts down to `0.0`; callers MUST still enforce rolling-window TPM via `SavantLaunchBudget`.
    """
    if not is_strict_int(window_tokens) or window_tokens < 1:
        raise ValueError(f"window_tokens must be a positive integer (got {window_tokens!r})")
    if not is_strict_int(tpm_input_limit) or tpm_input_limit < 1:
        raise ValueError(f"tpm_input_limit must be a positive integer (got {tpm_input_limit!r})")
    if not is_strict_int(est_prompt_tokens) or est_prompt_tokens <= 0:
        raise ValueError(f"est_prompt_tokens must be a positive integer (got {est_prompt_tokens!r})")
    if est_prompt_tokens > window_tokens:
        raise ValueError(
            f"est_prompt_tokens ({est_prompt_tokens}) exceeds model window ({window_tokens})"
        )
    safe_tpm = int(tpm_input_limit * SAVANT_CONCURRENT_SAFETY_FACTOR)
    if safe_tpm <= 0:
        raise ValueError("tpm_input_limit too small after safety factor")
    if est_prompt_tokens > safe_tpm:
        raise ValueError(
            f"Single request ({est_prompt_tokens} tokens) exceeds 94% per-minute TPM budget ({safe_tpm})"
        )
    return (est_prompt_tokens / safe_tpm) * SAVANT_TPM_WINDOW_SEC


class SavantLaunchBudget:
    """Independent rolling-60s TPM + in-flight concurrent-pool launch gate for `run` and `sweep`.

    Prevents quota overruns across fast completions, retries, and nonzero timestamp origins:
      - Completed runs free their in-flight worker slot via `record_completion`, while every launched
        request (initial start AND every HTTP retry) remains active in the rolling window until exact
        rational elapsed time satisfies `Fraction(now) - Fraction(launch_time) >= Fraction(tpm_window_sec)`
        (closing float64 subtraction rounding at nonzero origins such as `start = 2.09`,
        `now = math.nextafter(start + 60.0, 0.0)` where `now - start` rounds to `60.0` with `~3.55 fs` left).
      - All configured limits (`window_tokens`, `safe_tpm`, `safe_concurrent_pool`, `max_concurrent_reqs`,
        `tpm_window_sec`, `enforce_spacing`) are read-only `@property` attributes backed by `__slots__`,
        preventing post-construction mutation (such as `tpm_window_sec = 30` or `NaN`).
      - Admission rejects EVERY positive wait (`wait > 0.0`, zero tolerance) and enforces
        `tokens_used_in_window(now) + est_prompt_tokens <= safe_tpm`.
    """

    __slots__ = (
        "_window_tokens",
        "_safe_tpm",
        "_safe_concurrent_pool",
        "_max_concurrent_reqs",
        "_tpm_window_sec",
        "_tpm_window_q",
        "_enforce_spacing",
        "_history",
        "_active",
        "_next_ticket",
    )

    def __init__(
        self,
        *,
        window_tokens: int = SAVANT_WINDOW_TOKENS,
        tpm_input_limit: int = SAVANT_ORG_TPM_INPUT,
        concurrent_input_limit: int = SAVANT_ORG_CONCURRENT_INPUT,
        max_concurrent_reqs: int = SAVANT_ORG_CONCURRENT_REQS,
        tpm_window_sec: float = SAVANT_TPM_WINDOW_SEC,
        enforce_spacing: bool = True,
    ) -> None:
        if not is_strict_int(window_tokens) or window_tokens < 1:
            raise ValueError("window_tokens must be a positive integer")
        if not is_strict_int(tpm_input_limit) or tpm_input_limit < 1:
            raise ValueError("tpm_input_limit must be a positive integer")
        if not is_strict_int(concurrent_input_limit) or concurrent_input_limit < 1:
            raise ValueError("concurrent_input_limit must be a positive integer")
        if not is_strict_int(max_concurrent_reqs) or max_concurrent_reqs < 1:
            raise ValueError("max_concurrent_reqs must be a positive integer")
        if not isinstance(enforce_spacing, bool):
            raise ValueError("enforce_spacing must be a boolean")
        if isinstance(tpm_window_sec, bool) or not isinstance(tpm_window_sec, (int, float)):
            raise ValueError(
                f"tpm_window_sec must be a finite number >= {SAVANT_TPM_WINDOW_SEC} (got {tpm_window_sec!r})"
            )
        try:
            win_f = float(tpm_window_sec)
        except OverflowError as exc:
            raise ValueError(
                f"tpm_window_sec must be a finite number >= {SAVANT_TPM_WINDOW_SEC} (got {tpm_window_sec!r})"
            ) from exc
        if not math.isfinite(win_f):
            raise ValueError(
                f"tpm_window_sec must be a finite number >= {SAVANT_TPM_WINDOW_SEC} (got {tpm_window_sec!r})"
            )
        win_q = Fraction(tpm_window_sec)
        if win_q < Fraction(SAVANT_TPM_WINDOW_SEC):
            raise ValueError(
                f"tpm_window_sec must be >= {SAVANT_TPM_WINDOW_SEC} (got {tpm_window_sec!r})"
            )
        safe_tpm = int(tpm_input_limit * SAVANT_CONCURRENT_SAFETY_FACTOR)
        safe_concurrent_pool = int(concurrent_input_limit * SAVANT_CONCURRENT_SAFETY_FACTOR)
        if safe_tpm < 1 or safe_concurrent_pool < 1:
            raise ValueError("tpm_input_limit and concurrent_input_limit must yield >= 1 token after safety factor")
        self._window_tokens = window_tokens
        self._safe_tpm = safe_tpm
        self._safe_concurrent_pool = safe_concurrent_pool
        self._max_concurrent_reqs = max_concurrent_reqs
        self._tpm_window_sec = win_f
        self._tpm_window_q = win_q
        self._enforce_spacing = enforce_spacing
        self._history: list[tuple[int | float, Fraction, int]] = []
        self._active: dict[int, int] = {}
        self._next_ticket = 1

    @property
    def window_tokens(self) -> int:
        return self._window_tokens

    @property
    def safe_tpm(self) -> int:
        return self._safe_tpm

    @property
    def safe_concurrent_pool(self) -> int:
        return self._safe_concurrent_pool

    @property
    def max_concurrent_reqs(self) -> int:
        return self._max_concurrent_reqs

    @property
    def tpm_window_sec(self) -> float:
        return self._tpm_window_sec

    @property
    def enforce_spacing(self) -> bool:
        return self._enforce_spacing

    def _check_now(self, now: float) -> tuple[int | float, Fraction]:
        if isinstance(now, bool) or not isinstance(now, (int, float)):
            raise ValueError(f"now must be a finite non-negative timestamp (got {now!r})")
        if isinstance(now, float) and not math.isfinite(now):
            raise ValueError(f"now must be a finite non-negative timestamp (got {now!r})")
        if now < 0:
            raise ValueError(f"now must be a finite non-negative timestamp (got {now!r})")
        now_q = Fraction(now)
        if self._history and now_q < self._history[-1][1]:
            raise ValueError(f"Monotonic clock regression: now={now} < last_launch={self._history[-1][0]}")
        return now, now_q

    @staticmethod
    def _positive_wait_float(rem_q: Fraction) -> float:
        """Convert exact positive `Fraction` wait `rem_q > 0` to a strictly positive float `>= rem_q`."""
        w = float(rem_q)
        if w <= 0.0:
            return math.ulp(0.0)
        if math.isfinite(w) and Fraction(w) < rem_q:
            w = math.nextafter(w, math.inf)
        return w

    def validate_request_tokens(self, est_prompt_tokens: int) -> None:
        """Raise `ValueError` if `est_prompt_tokens` violates window, concurrent-pool, or per-minute limits."""
        if not is_strict_int(est_prompt_tokens) or est_prompt_tokens <= 0:
            raise ValueError(f"est_prompt_tokens must be a positive integer (got {est_prompt_tokens!r})")
        if est_prompt_tokens > self._window_tokens:
            raise ValueError(f"est_prompt_tokens ({est_prompt_tokens}) exceeds model window ({self._window_tokens})")
        if est_prompt_tokens > self._safe_concurrent_pool:
            raise ValueError(
                f"est_prompt_tokens ({est_prompt_tokens}) exceeds 94% concurrent pool ({self._safe_concurrent_pool})"
            )
        if est_prompt_tokens > self._safe_tpm:
            raise ValueError(
                f"est_prompt_tokens ({est_prompt_tokens}) exceeds 94% per-minute TPM budget ({self._safe_tpm})"
            )

    def in_flight_requests(self) -> int:
        return len(self._active)

    def in_flight_tokens(self) -> int:
        return sum(self._active.values())

    def tokens_used_in_window(self, now: float) -> int:
        """Return total input tokens active in `(now - tpm_window_sec, now]` using exact rational arithmetic."""
        _now_f, now_q = self._check_now(now)
        return sum(toks for _ts_f, ts_q, toks in self._history if (now_q - ts_q) < self._tpm_window_q)

    def seconds_until_launch_allowed(self, est_prompt_tokens: int, now: float) -> float | None:
        """Return `0.0` iff launchable immediately, `> 0.0` seconds to wait for TPM/spacing, or `None` if in-flight full."""
        self.validate_request_tokens(est_prompt_tokens)
        _now_f, now_q = self._check_now(now)
        if self.in_flight_requests() >= self._max_concurrent_reqs:
            return None
        if self.in_flight_tokens() + est_prompt_tokens > self._safe_concurrent_pool:
            return None

        wait_sec = 0.0
        if self._enforce_spacing and self._history:
            _last_f, last_q, last_toks = self._history[-1]
            spacing_f = (last_toks / self._safe_tpm) * self._tpm_window_sec
            spacing_q = Fraction(spacing_f)
            elapsed_last_q = now_q - last_q
            if elapsed_last_q < spacing_q:
                wait_sec = max(wait_sec, self._positive_wait_float(spacing_q - elapsed_last_q))

        recent = [(ts_f, ts_q, toks) for ts_f, ts_q, toks in self._history if (now_q - ts_q) < self._tpm_window_q]
        running = sum(toks for _, _, toks in recent)
        idx = 0
        while running + est_prompt_tokens > self._safe_tpm and idx < len(recent):
            rem_q = self._tpm_window_q - (now_q - recent[idx][1])
            wait_sec = max(wait_sec, self._positive_wait_float(rem_q))
            running -= recent[idx][2]
            idx += 1
        return max(0.0, wait_sec)

    def record_launch(self, est_prompt_tokens: int, now: float) -> int:
        """Acquire both an in-flight slot and rolling-60s TPM budget at `now` (rejects ANY `wait > 0.0`)."""
        wait = self.seconds_until_launch_allowed(est_prompt_tokens, now)
        if wait is None:
            raise ValueError("In-flight concurrency limit reached; wait for an active run to complete")
        if wait > 0.0:
            raise ValueError(f"Rolling TPM / pacing budget requires waiting {wait:.12g}s before launch")
        now_f, now_q = self._check_now(now)
        active_entries = [
            (ts_f, ts_q, toks) for ts_f, ts_q, toks in self._history if (now_q - ts_q) < self._tpm_window_q
        ]
        active_window_sum = sum(toks for _, _, toks in active_entries)
        if active_window_sum + est_prompt_tokens > self._safe_tpm:
            raise ValueError(
                f"Rolling TPM admission exceeded: {active_window_sum + est_prompt_tokens} > {self._safe_tpm}"
            )
        self._history = active_entries
        self._history.append((now_f, now_q, est_prompt_tokens))
        ticket = self._next_ticket
        self._next_ticket += 1
        self._active[ticket] = est_prompt_tokens
        return ticket

    def record_completion(self, ticket_id: int) -> None:
        """Release the active in-flight slot for `ticket_id` while retaining its rolling-60s TPM history."""
        if not is_strict_int(ticket_id) or ticket_id not in self._active:
            raise ValueError(f"Unknown or already-completed launch ticket: {ticket_id!r}")
        del self._active[ticket_id]


def strip_echoed_line_prefix(raw_quote: str) -> str:
    r"""Strip an accidental echoed corpus line-number prefix (`^\s*\d+:\s+`) from `raw_quote`."""
    if not isinstance(raw_quote, str):
        raise ValueError(f"raw_quote must be a string (got {raw_quote!r})")
    return ECHOED_LINE_PREFIX_RE.sub("", raw_quote, count=1)


def normalize_quote(text: str, mode: QuoteNormMode = "loose") -> str:
    """Canonical 3-tier quote normalizer (`strict`, `loose`, `markup`) shared by `verify` and validators."""
    if not isinstance(text, str):
        raise ValueError(f"text must be a string (got {text!r})")
    if mode not in QUOTE_NORM_MODES:
        raise ValueError(f"mode must be one of {QUOTE_NORM_MODES} (got {mode!r})")
    s = unicodedata.normalize("NFKC", text)
    if mode == "markup":
        s = re.sub(r":[a-zA-Z0-9_+-]+:`([^`<]+?)(?:\s*<[^`>]+>)?`", r"\1", s)
        s = re.sub(r"\[([^\[\]]+)\]\([^()\s]+\)", r"\1", s)
        s = re.sub(r"</?[a-zA-Z][a-zA-Z0-9-]*(?:\s+[^<>]*)?>", "", s)
    s = re.sub(r"[\u2010\u2011\u2012\u2013\u2014\u2015\u2212]", "-", s)
    s = re.sub(r"[\u2018\u2019\u201a\u201b]", "'", s)
    s = re.sub(r"[\u201c\u201d\u201e\u201f]", '"', s)
    s = s.replace("\u2026", "...")
    if mode in ("loose", "markup"):
        s = re.sub(r"[`*_]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def parse_cited_line(raw_line: Any) -> int | None:
    """Parse a positive 1-based line number from `int` or closed range/prefixed string (`'103-105'`, `'l.103'`).

    Uses the single closed `CITED_LINE_PREFIX_RE` full-string grammar: unsigned positive integers `>= 1`
    with optional `l.`/`line`/`lines` prefix and optional `-` or `..` ascending upper endpoint (`end >= start`).
    Returns `None` for booleans, `<= 0` integers, `None`, leading signs (`'+1-500'`), unsupported range
    separators (`'1\u2013500'` en dash, `'1\u2014500'`), reversed ranges (`'12-10'`), or trailing suffixes.
    """
    if isinstance(raw_line, bool) or raw_line is None:
        return None
    if isinstance(raw_line, int):
        return raw_line if raw_line >= 1 else None
    if isinstance(raw_line, str):
        m = CITED_LINE_PREFIX_RE.fullmatch(raw_line)
        if m:
            start = int(m.group(1))
            if m.group(2) is not None and int(m.group(2)) < start:
                return None
            return start
    return None


def line_offset(cited_line: int, start_line: int, end_line: int) -> int:
    """Compute span-aware line offset (`0` whenever `start_line <= cited_line <= end_line`)."""
    if not (is_strict_int(cited_line) and is_strict_int(start_line) and is_strict_int(end_line)):
        raise ValueError("cited_line, start_line, and end_line must be strict integers")
    if start_line <= cited_line <= end_line:
        return 0
    return min(abs(cited_line - start_line), abs(cited_line - end_line))


def format_how_tags(tags: Sequence[str]) -> str:
    """Deduplicate and order match provenance tags canonically (`HOW_TAGS`), rejecting unknown tags."""
    seen: set[str] = set()
    for t in tags:
        if not t:
            continue
        if t not in HOW_TAGS:
            raise ValueError(f"Unknown how-tag {t!r}; expected one of {HOW_TAGS}")
        seen.add(t)
    if "loose:markup" in seen and "loose" in seen:
        seen.remove("loose")
    ordered = [t for t in HOW_TAGS if t in seen]
    return ", ".join(ordered)


def estimate_token_distance(
    distance_bytes: int,
    *,
    corpus_bytes: int | None = None,
    prompt_tokens: int | None = None,
) -> int:
    """Estimate token separation across `distance_bytes` using whole-prompt density (or `1 / 3.15` fallback).

    Explicitly an estimate: scales exact UTF-8 byte separation by `prompt_tokens / corpus_bytes` whenever
    both `corpus_bytes` and `prompt_tokens` are positive integers; falls back to `1 / BYTES_PER_SAVANT_TOKEN`
    (`1 / 3.15`) whenever either `corpus_bytes` or `prompt_tokens` is `None` or `0`.
    """
    if not is_strict_int(distance_bytes) or distance_bytes < 0:
        raise ValueError(f"distance_bytes must be a non-negative integer (got {distance_bytes!r})")
    if corpus_bytes is not None and (not is_strict_int(corpus_bytes) or corpus_bytes < 0):
        raise ValueError(f"corpus_bytes must be a non-negative integer or None (got {corpus_bytes!r})")
    if prompt_tokens is not None and (not is_strict_int(prompt_tokens) or prompt_tokens < 0):
        raise ValueError(f"prompt_tokens must be a non-negative integer or None (got {prompt_tokens!r})")
    if corpus_bytes is not None and corpus_bytes > 0 and prompt_tokens is not None and prompt_tokens > 0:
        tok_per_byte = prompt_tokens / corpus_bytes
    else:
        tok_per_byte = 1.0 / BYTES_PER_SAVANT_TOKEN
    return round(distance_bytes * tok_per_byte)


def index_corpus_file_byte_spans(prefix_text: str) -> dict[str, tuple[int, int]]:
    """Scan `corpus.prefix.md` in one linear pass and return half-open UTF-8 `[start, end)` spans per file."""
    if not isinstance(prefix_text, str):
        raise ValueError("prefix_text must be a string")
    file_hdr_re = re.compile(r"^===== FILE: (.+) =====\r?\n$")
    sec_hdr_re = re.compile(r"^##### .+ #####\r?\n?$")
    spans: dict[str, tuple[int, int]] = {}
    cur_file: str | None = None
    cur_start = 0
    cursor = 0
    for raw_line in prefix_text.splitlines(keepends=True):
        line_bytes = len(raw_line.encode("utf-8"))
        m_file = file_hdr_re.match(raw_line)
        if m_file:
            if cur_file is not None:
                spans[cur_file] = (cur_start, cursor)
            fid = m_file.group(1)
            if fid in spans:
                raise ValueError(f"Duplicate file block in corpus prefix: {fid!r}")
            cur_file = fid
            cur_start = cursor
        elif sec_hdr_re.match(raw_line) and cur_file is not None:
            spans[cur_file] = (cur_start, cursor)
            cur_file = None
        cursor += line_bytes
    if cur_file is not None:
        spans[cur_file] = (cur_start, cursor)
    return spans


def index_corpus_line_byte_offsets(corpus_or_prefix_text: str) -> dict[str, list[int]]:
    """Scan `corpus.prefix.md` (or `corpus.md`) and record 0-based UTF-8 byte offsets of each 1-based line."""
    if not isinstance(corpus_or_prefix_text, str):
        raise ValueError("corpus_or_prefix_text must be a string")
    file_hdr_re = re.compile(r"^===== FILE: (.+) =====\r?\n$")
    cont_hdr_re = re.compile(r"^===== CONT: .+ =====\r?\n$")
    sec_hdr_re = re.compile(r"^##### (.+) #####\r?\n?$")
    num_line_re = re.compile(r"^(\d+):(?: .*)?\r?\n?$")
    offsets: dict[str, list[int]] = {}
    cur_file: str | None = None
    cursor = 0
    for raw_line in corpus_or_prefix_text.splitlines(keepends=True):
        line_bytes = len(raw_line.encode("utf-8"))
        m_file = file_hdr_re.match(raw_line)
        if m_file:
            cur_file = m_file.group(1)
            if cur_file in offsets:
                raise ValueError(f"Duplicate file block in corpus: {cur_file!r}")
            offsets[cur_file] = []
        elif cont_hdr_re.match(raw_line):
            pass
        else:
            m_sec = sec_hdr_re.match(raw_line)
            if m_sec:
                cur_file = None
                if m_sec.group(1).strip() == "END":
                    cursor += line_bytes
                    break
            elif cur_file is not None:
                m_num = num_line_re.match(raw_line)
                if m_num:
                    lno = int(m_num.group(1))
                    if lno != len(offsets[cur_file]) + 1:
                        raise ValueError(
                            f"Non-sequential line number {lno} in {cur_file!r} (expected {len(offsets[cur_file]) + 1})"
                        )
                    offsets[cur_file].append(cursor)
        cursor += line_bytes
    return offsets


def index_corpus_file_lines(corpus_or_prefix_text: str) -> dict[str, list[str]]:
    """Extract unnumbered 1-based source lines per `SECTION/relpath` file from `corpus.prefix.md` or `corpus.md`."""
    if not isinstance(corpus_or_prefix_text, str):
        raise ValueError("corpus_or_prefix_text must be a string")
    file_hdr_re = re.compile(r"^===== FILE: (.+) =====\r?\n$")
    cont_hdr_re = re.compile(r"^===== CONT: .+ =====\r?\n$")
    sec_hdr_re = re.compile(r"^##### (.+) #####\r?\n?$")
    num_line_re = re.compile(r"^(\d+):(?: (.*?))?\r?\n?$")
    files: dict[str, list[str]] = {}
    cur_file: str | None = None
    for raw_line in corpus_or_prefix_text.splitlines(keepends=True):
        m_file = file_hdr_re.match(raw_line)
        if m_file:
            cur_file = m_file.group(1)
            if cur_file in files:
                raise ValueError(f"Duplicate file block in corpus: {cur_file!r}")
            files[cur_file] = []
        elif cont_hdr_re.match(raw_line):
            pass
        else:
            m_sec = sec_hdr_re.match(raw_line)
            if m_sec:
                cur_file = None
                if m_sec.group(1).strip() == "END":
                    break
            elif cur_file is not None:
                m_num = num_line_re.match(raw_line)
                if m_num:
                    lno = int(m_num.group(1))
                    if lno != len(files[cur_file]) + 1:
                        raise ValueError(
                            f"Non-sequential line number {lno} in {cur_file!r} (expected {len(files[cur_file]) + 1})"
                        )
                    files[cur_file].append(m_num.group(2) or "")
    return files


def find_quote_spans_in_lines(
    lines: Sequence[str],
    raw_quote: str,
    mode: QuoteNormMode = "loose",
) -> list[tuple[int, int]]:
    """Find all 1-based `(start_line, end_line)` occurrences in `lines` matching `raw_quote` under blank-line-safe `mode`.

    Returns one `(start_line, end_line)` entry **per normalized substring occurrence** (including multiple
    occurrences on the same line), so `len(hits) == 1` establishes a unique occurrence in the file rather
    than merely a unique line span.
    """
    if not isinstance(raw_quote, str):
        raise ValueError("raw_quote must be a string")
    q_norm = normalize_quote(strip_echoed_line_prefix(raw_quote), mode)
    if not q_norm:
        return []
    parts: list[str] = []
    char_ranges: list[tuple[int, int, int]] = []
    cursor = 0
    for idx, raw_ln in enumerate(lines, 1):
        ln_norm = normalize_quote(raw_ln, mode)
        if not ln_norm:
            continue
        if parts:
            cursor += 1
        start_c = cursor
        end_c = cursor + len(ln_norm)
        parts.append(ln_norm)
        char_ranges.append((start_c, end_c, idx))
        cursor = end_c
    if not parts:
        return []
    hay = " ".join(parts)
    spans: list[tuple[int, int]] = []
    pos = hay.find(q_norm)
    while pos != -1:
        end_pos = pos + len(q_norm) - 1
        s_line = next(lno for sc, ec, lno in char_ranges if ec > pos)
        e_line = next(lno for sc, ec, lno in reversed(char_ranges) if sc <= end_pos)
        spans.append((s_line, e_line))
        pos = hay.find(q_norm, pos + 1)
    return spans


def match_corpus_file_candidates(
    corpus_files: Mapping[str, Any] | Sequence[str],
    raw_file: str,
) -> list[str]:
    """Return ordered candidate `SECTION/relpath` file IDs matching `raw_file` by exact ID or `/`-boundary suffix."""
    if not isinstance(raw_file, str):
        raise ValueError(f"raw_file must be a string (got {raw_file!r})")
    keys = list(corpus_files.keys()) if isinstance(corpus_files, Mapping) else list(corpus_files)
    q = raw_file.strip().replace("\\", "/")
    while q.startswith("./"):
        q = q[2:]
    q = q.strip("/")
    if not q:
        return []
    if q in keys:
        return [q]
    suf = [fid for fid in keys if fid.endswith("/" + q)]
    if suf:
        return suf
    ql = q.lower()
    ci_exact = [fid for fid in keys if fid.lower() == ql]
    if ci_exact:
        return ci_exact
    ci_suf = [fid for fid in keys if fid.lower().endswith("/" + ql)]
    if ci_suf:
        return ci_suf
    return []


def resolve_corpus_file(
    corpus_lines: Mapping[str, Sequence[str]],
    raw_file: str,
    raw_quote: str,
) -> tuple[str | None, CheckStatus | None, tuple[str, ...]]:
    """Resolve `raw_file` against `corpus_lines`, using `L >= 12` unique-file quote disambiguation only on `0` or `2+` candidates.

    Returns:
      - `(resolved_file, None, ())` when `match_corpus_file_candidates` yields a unique `1`-file match.
      - `(resolved_file, None, ('file by quote',))` when `0` or `2+` path candidates exist, normalized quote
        length `L >= MIN_QUOTE_NORM_CHARS` (`12`), and **exactly one** file in `cands or list(corpus_lines)`
        contains `raw_quote` across `QUOTE_NORM_MODES`.
      - `(None, 'ambiguous file' | 'no such file', ())` otherwise.
    """
    if not isinstance(corpus_lines, Mapping):
        raise ValueError("corpus_lines must be a Mapping[str, Sequence[str]]")
    cands = match_corpus_file_candidates(corpus_lines, raw_file)
    if len(cands) == 1:
        return cands[0], None, ()
    fail_status: CheckStatus = "ambiguous file" if cands else "no such file"
    q_norm_len = len(normalize_quote(strip_echoed_line_prefix(raw_quote), "loose"))
    if q_norm_len < MIN_QUOTE_NORM_CHARS:
        return None, fail_status, ()
    pool = cands if cands else list(corpus_lines.keys())
    matching_files = [
        fid
        for fid in pool
        if any(find_quote_spans_in_lines(corpus_lines[fid], raw_quote, tier) for tier in QUOTE_NORM_MODES)
    ]
    if len(matching_files) == 1:
        return matching_files[0], None, ("file by quote",)
    return None, fail_status, ()


# ---------------------------------------------------------------------------
# 5. Shared Dataclasses (`LensSpec` & Subscriptable `LocateResult`)
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LensSpec:
    """Focused domain lens executed against a warm byte-stable corpus prefix."""
    name: str
    focus_prompt: str
    effort: Effort = "low"
    max_findings: int = 25


@dataclass
class LocateResult(Mapping[str, Any]):
    """Quote-locator result supporting both attribute access (`loc.file`) and v1 dict indexing (`loc['file']`)."""
    status: CheckStatus
    line: int | None
    end_line: int | None
    file: str | None
    how: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    def __getitem__(self, key: str) -> Any:
        return self.to_dict()[key]

    def __iter__(self) -> Iterator[str]:
        return iter(("status", "line", "end_line", "file", "how"))

    def __len__(self) -> int:
        return 5


def classify_quote_match(
    norm_loose_len: int,
    cited_line: int | None,
    hits: Sequence[tuple[int, int]],
    resolved_file: str,
    base_how: Sequence[str] = (),
    *,
    max_lines: int | None = None,
) -> LocateResult:
    """Classify a quote search on an already-resolved file using unified v2 boundary rules.

    When `max_lines` is supplied (`len(file_lines)`), enforces `1 <= cited_line <= max_lines` (and
    `1 <= start <= end <= max_lines` on every hit) **before** applying tolerances or relocation so
    past-EOF citations raise `ValueError` instead of certifying as `exact`, `near`, or `relocated`.

    Governing length `norm_loose_len` is `len(normalize_quote(strip_echoed_line_prefix(q), 'loose'))`:
      - `< 8` (`EXACT_SHORT_LINE_FLOOR`): always `'too short'`.
      - `8..11` (`< MIN_QUOTE_NORM_CHARS`):
          * `0` hits -> `'not found'`
          * `cited_line is None` -> `'bad line'` (short quotes never relocate)
          * `offset <= 1` (`SHORT_QUOTE_LINE_TOLERANCE`) -> `'exact'` with `'short-exact'` tag
          * `offset > 1` -> `'too short'` (explicitly excluded from offsets `2..50` and relocation)
      - `>= 12`:
          * `0` hits -> `'not found'`
          * `cited_line is None`: `'relocated'` iff `norm_loose_len >= 20` and `len(hits) == 1` (unique occurrence), else `'bad line'`
          * `offset <= 3` (`EXACT_LINE_TOLERANCE`) -> `'exact'`
          * `4 <= offset <= 50` (`NEAR_LINE_TOLERANCE`) -> `'near'`
          * `offset > 50`: `'relocated'` iff `norm_loose_len >= 20` and `len(hits) == 1` (unique occurrence), else `'far_ambiguous'`
    """
    if not is_strict_int(norm_loose_len) or norm_loose_len < 0:
        raise ValueError(f"norm_loose_len must be >= 0 (got {norm_loose_len!r})")
    if cited_line is not None and (not is_strict_int(cited_line) or cited_line < 1):
        raise ValueError(f"cited_line must be >= 1 or None (got {cited_line!r})")
    if max_lines is not None:
        if not is_strict_int(max_lines) or max_lines < 0:
            raise ValueError(f"max_lines must be a non-negative integer or None (got {max_lines!r})")
        if cited_line is not None and cited_line > max_lines:
            raise ValueError(f"cited_line ({cited_line}) out of file bounds 1..{max_lines} on {resolved_file!r}")
        for hs, he in hits:
            if not (is_strict_int(hs) and is_strict_int(he) and 1 <= hs <= he <= max_lines):
                raise ValueError(f"Hit span ({hs}, {he}) out of file bounds 1..{max_lines} on {resolved_file!r}")
    how_base = format_how_tags(base_how)

    if norm_loose_len < EXACT_SHORT_LINE_FLOOR:
        return LocateResult("too short", None, None, resolved_file, how_base)

    if not hits:
        return LocateResult("not found", None, None, resolved_file, how_base)

    if norm_loose_len < MIN_QUOTE_NORM_CHARS:
        if cited_line is None:
            return LocateResult("bad line", None, None, resolved_file, how_base)
        best_s, best_e = min(hits, key=lambda sp: (line_offset(cited_line, sp[0], sp[1]), sp[0]))
        off = line_offset(cited_line, best_s, best_e)
        if off <= SHORT_QUOTE_LINE_TOLERANCE:
            how_short = format_how_tags([*base_how, "short-exact"])
            return LocateResult("exact", best_s, best_e, resolved_file, how_short)
        return LocateResult("too short", None, None, resolved_file, how_base)

    if cited_line is None:
        if norm_loose_len >= RELOCATED_MIN_QUOTE_CHARS and len(hits) == 1:
            return LocateResult("relocated", hits[0][0], hits[0][1], resolved_file, how_base)
        return LocateResult("bad line", None, None, resolved_file, how_base)

    best_s, best_e = min(hits, key=lambda sp: (line_offset(cited_line, sp[0], sp[1]), sp[0]))
    off = line_offset(cited_line, best_s, best_e)
    if off <= EXACT_LINE_TOLERANCE:
        return LocateResult("exact", best_s, best_e, resolved_file, how_base)
    if off <= NEAR_LINE_TOLERANCE:
        return LocateResult("near", best_s, best_e, resolved_file, how_base)
    if norm_loose_len >= RELOCATED_MIN_QUOTE_CHARS and len(hits) == 1:
        return LocateResult("relocated", best_s, best_e, resolved_file, how_base)
    return LocateResult("far_ambiguous", best_s, best_e, resolved_file, how_base)


# ---------------------------------------------------------------------------
# 6. Honest Legacy v1 -> v2 Artifact Upcasters & Bidirectional Invariant Validators
# ---------------------------------------------------------------------------

def section_roles_from_manifest(manifest: Mapping[str, Any]) -> dict[str, str]:
    """Extract `{section_name: role}` mapping from a manifest dictionary, validating role values."""
    sections = manifest.get("sections")
    if not isinstance(sections, list) or len(sections) < 2:
        raise ValueError("manifest.sections must contain at least 2 sections")
    roles_map: dict[str, str] = {}
    for sec in sections:
        if not isinstance(sec, Mapping):
            raise ValueError("Each section in manifest.sections must be a mapping")
        name = sec.get("name")
        role = sec.get("role")
        if not isinstance(name, str) or not name or "/" in name:
            raise ValueError(f"Invalid section name: {name!r}")
        if name in roles_map:
            raise ValueError(f"Duplicate section name: {name!r}")
        if role not in ROLES:
            raise ValueError(f"Invalid section role {role!r} on section {name!r}")
        roles_map[name] = role
    if "authority" not in roles_map.values() or "target" not in roles_map.values():
        raise ValueError("section_roles must include at least one 'authority' and one 'target' section")
    return roles_map


def validate_section_roles_map(section_roles: Mapping[str, str]) -> None:
    """Validate `{section_name: role}` map contains valid roles with >=1 authority and >=1 target."""
    if not isinstance(section_roles, Mapping) or not section_roles:
        raise ValueError("section_roles must be a non-empty Mapping[str, str]")
    for sname, srole in section_roles.items():
        if not isinstance(sname, str) or not sname or "/" in sname:
            raise ValueError(f"Invalid section name in section_roles: {sname!r}")
        if srole not in ROLES:
            raise ValueError(f"Invalid role {srole!r} for section {sname!r}; expected one of {ROLES}")
    if "authority" not in section_roles.values() or "target" not in section_roles.values():
        raise ValueError("section_roles must define at least one 'authority' and one 'target' section")


def compute_expected_verdict(
    t_chk: str,
    a_chk: str,
    t_file_res: str | None,
    a_file_res: str | None,
    section_roles: Mapping[str, str],
) -> Verdict:
    """Compute deterministic expected Verdict (`cited`, `relocated`, `failed`) from statuses and roles."""
    if t_file_res is None or a_file_res is None or "/" not in t_file_res or "/" not in a_file_res:
        return "failed"
    t_sec = t_file_res.split("/", 1)[0]
    a_sec = a_file_res.split("/", 1)[0]
    if section_roles.get(t_sec) != "target" or section_roles.get(a_sec) != "authority":
        return "failed"
    if t_chk in ("exact", "near") and a_chk in ("exact", "near"):
        return "cited"
    if t_chk in ("exact", "near", "relocated") and a_chk in ("exact", "near", "relocated"):
        return "relocated"
    return "failed"


def verify_side_against_corpus_lines(
    side: str,
    chk: str,
    cited_line: int | None,
    raw_quote: str,
    s_act: int | None,
    e_act: int | None,
    f_res: str | None,
    how_val: str,
    corpus_lines: Mapping[str, Sequence[str]],
    *,
    raw_file: str | None = None,
) -> None:
    """Verify file resolution, unique file selection, citation & span EOF bounds, quote occurrence, and how-tags."""
    how_set = set(how_val.split(", ")) if how_val else set()
    if raw_file is not None:
        exp_file, exp_fail, exp_base_how = resolve_corpus_file(corpus_lines, raw_file, raw_quote)
        if exp_fail is not None:
            if chk != exp_fail or f_res is not None or s_act is not None or e_act is not None or how_val != "":
                raise ValueError(
                    f"Source file resolution mismatch on {side} ({raw_file!r}): corpus resolved to "
                    f"status={exp_fail!r} (file=None), stored status={chk!r} (file={f_res!r})"
                )
            return
        if f_res != exp_file:
            raise ValueError(
                f"Source file resolution mismatch on {side} ({raw_file!r}): corpus resolved to {exp_file!r}, stored {f_res!r}"
            )
        base_how: tuple[str, ...] = exp_base_how
    else:
        if chk in ("no such file", "ambiguous file") or f_res is None:
            return
        base_how = ("file by quote",) if "file by quote" in how_set else ()

    if f_res is None or f_res not in corpus_lines:
        raise ValueError(f"Resolved file {f_res!r} on {side} missing from supplied corpus_lines")
    lines = corpus_lines[f_res]
    n_lines = len(lines)
    if cited_line is not None and not (1 <= cited_line <= n_lines):
        raise ValueError(f"{side}_line ({cited_line}) out of file bounds 1..{n_lines} on {f_res!r}")
    if s_act is not None and not (1 <= s_act <= n_lines):
        raise ValueError(f"{side}_line_actual ({s_act}) out of file bounds 1..{n_lines} on {f_res!r}")
    if e_act is not None and not (1 <= e_act <= n_lines):
        raise ValueError(f"{side}_line_end_actual ({e_act}) out of file bounds 1..{n_lines} on {f_res!r}")

    q_norm_len = len(normalize_quote(strip_echoed_line_prefix(raw_quote), "loose"))
    if q_norm_len < EXACT_SHORT_LINE_FLOOR:
        loc_short = classify_quote_match(q_norm_len, cited_line, [], f_res, base_how, max_lines=n_lines)
        if loc_short.status != chk or s_act is not None or e_act is not None or loc_short.how != how_val:
            raise ValueError(
                f"Short-quote provenance mismatch on {side} ({f_res!r}): stored ({chk!r}, {how_val!r}), "
                f"expected ({loc_short.status!r}, {loc_short.how!r})"
            )
        return

    hit_tier: QuoteNormMode | None = None
    hits: list[tuple[int, int]] = []
    for tier in QUOTE_NORM_MODES:
        cand_hits = find_quote_spans_in_lines(lines, raw_quote, tier)
        if cand_hits:
            hit_tier = tier
            hits = cand_hits
            break

    tier_tags: list[str] = list(base_how)
    if hit_tier == "loose":
        tier_tags.append("loose")
    elif hit_tier == "markup":
        tier_tags.append("loose:markup")

    loc = classify_quote_match(q_norm_len, cited_line, hits, f_res, tier_tags, max_lines=n_lines)
    if loc.status != chk:
        raise ValueError(
            f"Source provenance mismatch on {side} ({f_res!r}): stored {chk!r}, corpus check yielded {loc.status!r}"
        )
    if loc.line != s_act or loc.end_line != e_act:
        raise ValueError(
            f"Source span mismatch on {side} ({f_res!r}): stored [{s_act}, {e_act}], corpus check yielded [{loc.line}, {loc.end_line}]"
        )
    if loc.how != how_val:
        raise ValueError(
            f"Source how-tag provenance mismatch on {side} ({f_res!r}): stored {how_val!r}, corpus check yielded {loc.how!r}"
        )


def upgrade_v1_finding_row(
    row: Mapping[str, Any],
    *,
    section_roles: Mapping[str, str],
    line_byte_offsets: Mapping[str, Sequence[int]] | None = None,
    corpus_text: str | None = None,
    corpus_lines: Mapping[str, Sequence[str]] | None = None,
    corpus_bytes: int | None = None,
    prompt_tokens: int | None = None,
) -> dict[str, Any]:
    """Honestly upcast an archived v1 `findings.json` row to v2 without manufacturing evidence.

    Strict input, bounds, byte-extent & provenance rules:
      - Requires `section_roles` (`{section_name: role}`).
      - Rejects non-string quotes/files/`what`/`*_how` (no `str(123)` coercion), explicit null or non-boolean flags
        (`cited=None`, `verified_quote=None`, `cited='false'`), explicit null distances on verified single or
        merged rows (`distance_bytes=None`, `distance_tokens=None`), and ANY conflicting top-level merged
        representative field across all 25 non-`n` single-run fields (normalizing and validating all supplied
        top-level representative fields against ONE eligible cluster-verdict member before copying it).
      - Enforces a single closed citation/range grammar (`CITED_LINE_PREFIX_RE`, rejecting signed `'+1-500'`,
        en-dash `'1\u2013500'`, reversed ranges, and range suffixes on actual lines).
      - Validates known byte extents against `corpus_bytes` across ALL paths (`corpus_text`, `line_byte_offsets`,
        and `corpus_lines`) BEFORE computing or comparing `estimate_token_distance`, and rejects physically
        impossible inter-file byte separations (such as `distance_bytes=1` across distinct files).
      - Bounds `*_line` (including range upper endpoints), `*_line_actual`, AND `*_line_end_actual`
        (`1 <= line <= len(file)`) against `line_byte_offsets` / `corpus_lines` before applying tolerances,
        and re-runs `resolve_corpus_file` + `verify_side_against_corpus_lines` before certifying any row.
    """
    if not isinstance(row, Mapping):
        raise ValueError("row must be a mapping")
    validate_section_roles_map(section_roles)

    if corpus_bytes is not None and (not is_strict_int(corpus_bytes) or corpus_bytes < 2):
        raise ValueError(f"corpus_bytes must be a strict integer >= 2 or None (got {corpus_bytes!r})")
    if prompt_tokens is not None and (not is_strict_int(prompt_tokens) or prompt_tokens < 0):
        raise ValueError(f"prompt_tokens must be a non-negative strict integer or None (got {prompt_tokens!r})")

    resolved_lines: Mapping[str, Sequence[str]] | None = None
    if corpus_lines is not None:
        if not isinstance(corpus_lines, Mapping):
            raise ValueError("corpus_lines must be a Mapping[str, Sequence[str]]")
        cleaned_cl: dict[str, list[str]] = {}
        for fk, flns in corpus_lines.items():
            if not isinstance(fk, str) or "/" not in fk or isinstance(flns, (str, bytes)) or not isinstance(flns, Sequence):
                raise ValueError(f"Invalid corpus_lines entry for {fk!r}")
            if any(not isinstance(x, str) for x in flns):
                raise ValueError(f"All lines in corpus_lines[{fk!r}] must be strings")
            cleaned_cl[fk] = list(flns)
        resolved_lines = cleaned_cl

    if corpus_text is not None:
        if not isinstance(corpus_text, str):
            raise ValueError("corpus_text must be a string when provided")
        corpus_text_utf8_len = len(corpus_text.encode("utf-8"))
        if corpus_bytes is not None and corpus_text_utf8_len > corpus_bytes:
            raise ValueError(
                f"Supplied corpus_text UTF-8 extent ({corpus_text_utf8_len}) exceeds corpus_bytes ({corpus_bytes})"
            )
        parsed_lines = index_corpus_file_lines(corpus_text)
        if resolved_lines is not None and dict(resolved_lines) != parsed_lines:
            raise ValueError("Conflicting corpus_text and corpus_lines supplied to upgrade_v1_finding_row")
        resolved_lines = parsed_lines
        parsed_offs = index_corpus_line_byte_offsets(corpus_text)
        if line_byte_offsets is not None:
            if not isinstance(line_byte_offsets, Mapping) or set(line_byte_offsets.keys()) != set(parsed_offs.keys()):
                raise ValueError("Conflicting line_byte_offsets file set vs corpus_text")
            for fk, fv in parsed_offs.items():
                raw_seq = line_byte_offsets[fk]
                if (
                    isinstance(raw_seq, (str, bytes))
                    or not isinstance(raw_seq, Sequence)
                    or len(raw_seq) != len(fv)
                    or any(not is_strict_int(v) or v != exp_v for v, exp_v in zip(raw_seq, fv))
                ):
                    raise ValueError(f"Conflicting line_byte_offsets vs corpus_text on {fk!r}")
        line_byte_offsets = parsed_offs

    if line_byte_offsets is not None:
        if not isinstance(line_byte_offsets, Mapping):
            raise ValueError("line_byte_offsets must be a Mapping[str, Sequence[int]]")
        if resolved_lines is not None and set(line_byte_offsets.keys()) != set(resolved_lines.keys()):
            raise ValueError("line_byte_offsets file set disagrees with corpus_lines")
        file_ranges: list[tuple[int, int, str]] = []
        for fk, raw_seq in line_byte_offsets.items():
            if not isinstance(fk, str) or "/" not in fk:
                raise ValueError(f"Invalid file ID in line_byte_offsets: {fk!r}")
            if isinstance(raw_seq, (str, bytes)) or not isinstance(raw_seq, Sequence):
                raise ValueError(f"line_byte_offsets[{fk!r}] must be a sequence of strict integers")
            if resolved_lines is not None and len(raw_seq) != len(resolved_lines[fk]):
                raise ValueError(f"Line count mismatch between line_byte_offsets and corpus_lines on {fk!r}")
            min_hdr = len(f"===== FILE: {fk} =====\n".encode("utf-8"))
            prev_off: int | None = None
            last_end_off = min_hdr
            for idx_0, val in enumerate(raw_seq):
                if not is_strict_int(val) or val < min_hdr:
                    raise ValueError(
                        f"Invalid byte offset {val!r} at line {idx_0 + 1} of {fk!r} (require strict int >= {min_hdr})"
                    )
                if prev_off is not None and val <= prev_off:
                    raise ValueError(f"Non-increasing line_byte_offsets on {fk!r}: {val} <= {prev_off}")
                if resolved_lines is not None and fk in resolved_lines and idx_0 < len(resolved_lines[fk]):
                    ln_txt = resolved_lines[fk][idx_0]
                    min_ln_bytes = (
                        len(f"{idx_0 + 1}: {ln_txt}\n".encode("utf-8"))
                        if ln_txt
                        else len(f"{idx_0 + 1}:\n".encode("utf-8"))
                    )
                else:
                    min_ln_bytes = len(f"{idx_0 + 1}:\n".encode("utf-8"))
                if prev_off is not None and val < last_end_off:
                    raise ValueError(f"Overlapping line byte offset {val} < {last_end_off} on {fk!r}")
                prev_off = val
                last_end_off = val + min_ln_bytes
                if corpus_bytes is not None and last_end_off > corpus_bytes:
                    raise ValueError(
                        f"line_byte_offsets[{fk!r}] end ({last_end_off}) exceeds supplied corpus_bytes ({corpus_bytes})"
                    )
            if raw_seq:
                file_ranges.append((int(raw_seq[0]) - min_hdr, last_end_off, fk))
        file_ranges.sort(key=lambda item: item[0])
        for idx_r in range(1, len(file_ranges)):
            if file_ranges[idx_r][0] < file_ranges[idx_r - 1][1]:
                raise ValueError(
                    f"Overlapping file byte spans in line_byte_offsets between "
                    f"{file_ranges[idx_r - 1][2]!r} and {file_ranges[idx_r][2]!r}"
                )

    def _min_numbered_line_bytes(lno_1: int, txt: str) -> int:
        return len(f"{lno_1}: {txt}\n".encode("utf-8")) if txt else len(f"{lno_1}:\n".encode("utf-8"))

    if resolved_lines is not None and corpus_bytes is not None:
        min_lines_extent = sum(
            len(f"===== FILE: {fk} =====\n".encode("utf-8"))
            + sum(_min_numbered_line_bytes(i_1, ln_s) for i_1, ln_s in enumerate(flns, 1))
            for fk, flns in resolved_lines.items()
        )
        if min_lines_extent > corpus_bytes:
            raise ValueError(
                f"Minimum UTF-8 extent of corpus_lines ({min_lines_extent}) exceeds supplied corpus_bytes ({corpus_bytes})"
            )

    def _strict_legacy_cited_line(val: Any, fname: str, status: str) -> tuple[int | None, int | None]:
        if val is None:
            return None, None
        if isinstance(val, bool) or not isinstance(val, (int, str)):
            raise ValueError(f"Legacy line field {fname!r} must be int, str, or None (got {val!r})")
        if isinstance(val, int):
            if val < 1:
                raise ValueError(f"Legacy line field {fname!r} must be >= 1 (got {val!r})")
            return val, None
        m_c = CITED_LINE_PREFIX_RE.fullmatch(val)
        if not m_c:
            if status in ("exact", "near", "relocated", "far_ambiguous") or (
                status != "bad line" and re.search(r"\d", val) is not None
            ):
                raise ValueError(
                    f"Unsupported or unparseable legacy line citation {fname}={val!r} for status={status!r}"
                )
            return None, None
        start_l = int(m_c.group(1))
        rng_end: int | None = int(m_c.group(2)) if m_c.group(2) is not None else None
        if rng_end is not None and rng_end < start_l:
            raise ValueError(f"Reversed legacy line range in {fname}={val!r}")
        return start_l, rng_end

    def _strict_legacy_actual_line(val: Any, fname: str) -> int | None:
        if val is None:
            return None
        if isinstance(val, bool) or not isinstance(val, (int, str)):
            raise ValueError(f"Legacy actual line field {fname!r} must be int, str, or None (got {val!r})")
        if isinstance(val, int):
            if val < 1:
                raise ValueError(f"Legacy actual line field {fname!r} must be >= 1 (got {val!r})")
            return val
        m_a = CITED_LINE_PREFIX_RE.fullmatch(val)
        if not m_a or m_a.group(2) is not None:
            raise ValueError(f"Invalid non-null legacy actual line field {fname!r}: {val!r}")
        return int(m_a.group(1))

    def _clean_legacy_how(raw_how: Any, chk: str, q_str: str, *, key_present: bool) -> str:
        if key_present and not isinstance(raw_how, str):
            raise ValueError(f"Legacy *_how must be a string when present (got {raw_how!r})")
        if raw_how is not None and not isinstance(raw_how, str):
            raise ValueError(f"Legacy *_how must be a string or None (got {raw_how!r})")
        tokens = [
            tok.strip()
            for tok in (raw_how or "").split(",")
            if tok.strip() and tok.strip() != "strict"
        ]
        q_len = len(normalize_quote(strip_echoed_line_prefix(q_str), "loose"))
        if chk == "exact" and EXACT_SHORT_LINE_FLOOR <= q_len < MIN_QUOTE_NORM_CHARS and "short-exact" not in tokens:
            tokens.append("short-exact")
        return format_how_tags(tokens)

    def _file_max_lines(f_r: str | None, side_label: str, raw_fn: str | None = None) -> int | None:
        if f_r is None:
            return None
        max_l: int | None = None
        if line_byte_offsets is not None:
            if f_r not in line_byte_offsets:
                raise ValueError(f"Resolved {side_label} file {f_r!r} missing from line_byte_offsets")
            if raw_fn is not None:
                off_cands = match_corpus_file_candidates(line_byte_offsets, raw_fn)
                if len(off_cands) == 1 and off_cands[0] != f_r:
                    raise ValueError(
                        f"Legacy {side_label}_file {raw_fn!r} resolves uniquely to {off_cands[0]!r}, contradicting {f_r!r}"
                    )
            max_l = len(line_byte_offsets[f_r])
        if resolved_lines is not None:
            if f_r not in resolved_lines:
                raise ValueError(f"Resolved {side_label} file {f_r!r} missing from corpus_lines")
            if max_l is not None and max_l != len(resolved_lines[f_r]):
                raise ValueError(f"Line count mismatch between line_byte_offsets and corpus_lines on {f_r!r}")
            max_l = len(resolved_lines[f_r])
        return max_l

    if "problem" in row and "raw" in row:
        if not is_strict_int(row.get("n")) or row["n"] < 1:
            raise ValueError(f"Invalid finding index n: {row.get('n')!r}")
        if not isinstance(row["problem"], str) or not row["problem"].strip():
            raise ValueError("Malformed row 'problem' must be a non-empty string")
        if isinstance(row["raw"], Mapping):
            raise ValueError("Malformed row 'raw' must not be an object")
        if "cited" in row and row["cited"] is not False:
            raise ValueError("Malformed row 'cited' must be False when present")
        if "verdict" in row and row["verdict"] != "failed":
            raise ValueError("Malformed row 'verdict' must be 'failed' when present")
        if "verified_quote" in row and row["verified_quote"] is not False:
            raise ValueError("Malformed row 'verified_quote' must be False when present")
        prob = row["problem"].strip()
        if "problems" in row:
            rp = row["problems"]
            if not isinstance(rp, list) or not rp or any(not isinstance(p, str) or not p.strip() for p in rp):
                raise ValueError("Malformed row 'problems' must be a non-empty list of non-empty strings")
            probs_out = [p.strip() for p in rp]
        else:
            probs_out = [prob]
        malformed_out: dict[str, Any] = {
            "n": row["n"],
            "raw": row["raw"],
            "cited": False,
            "verdict": "failed",
            "verified_quote": False,
            "problem": prob,
            "problems": probs_out,
        }
        validate_checked_finding_v2_invariants(
            malformed_out, section_roles=section_roles, corpus_lines=resolved_lines
        )
        return malformed_out

    if not is_strict_int(row.get("n")) or row["n"] < 1:
        raise ValueError(f"Invalid finding index n: {row.get('n')!r}")

    if "members" in row or "runs" in row:
        if ("members" in row) != ("runs" in row):
            raise ValueError("Merged legacy row must provide both 'members' and 'runs'")
        raw_members = row.get("members")
        raw_runs = row.get("runs")
        if not isinstance(raw_members, list) or not raw_members or not isinstance(raw_runs, list):
            raise ValueError("Merged legacy row requires non-empty 'members' and 'runs' lists")
        if any(not isinstance(r, str) or not r.strip() for r in raw_runs):
            raise ValueError("Merged legacy row 'runs' must be non-empty strings")
        members_v2 = [
            upgrade_v1_finding_row(
                m,
                section_roles=section_roles,
                line_byte_offsets=line_byte_offsets,
                corpus_lines=resolved_lines,
                corpus_bytes=corpus_bytes,
                prompt_tokens=prompt_tokens,
            )
            for m in raw_members
        ]
        runs_v2 = [r.strip() for r in raw_runs]
        cited_in = sum(1 for m in members_v2 if m["verdict"] == "cited")
        relocated_in = sum(1 for m in members_v2 if m["verdict"] == "relocated")
        verified_in = cited_in + relocated_in
        cluster_verdict: Verdict = "cited" if cited_in > 0 else ("relocated" if relocated_in > 0 else "failed")

        # Validate all supplied top-level aggregate & representative fields BEFORE rebuilding the aggregate
        if "verdict" in row:
            if row["verdict"] not in VERDICTS:
                raise ValueError(f"Invalid merged legacy verdict: {row['verdict']!r}")
            if row["verdict"] != cluster_verdict:
                raise ValueError(
                    f"Merged legacy verdict {row['verdict']!r} contradicts member aggregate {cluster_verdict!r}"
                )
        if "cited" in row:
            if not isinstance(row["cited"], bool):
                raise ValueError(f"Merged legacy 'cited' must be a boolean (got {row['cited']!r})")
            if row["cited"] != (cluster_verdict == "cited"):
                raise ValueError(
                    f"Merged legacy cited={row['cited']!r} contradicts member aggregate ({cluster_verdict == 'cited'})"
                )
        if "verified_quote" in row:
            if not isinstance(row["verified_quote"], bool):
                raise ValueError(f"Merged legacy 'verified_quote' must be a boolean (got {row['verified_quote']!r})")
            if row["verified_quote"] != (cluster_verdict in ("cited", "relocated")):
                raise ValueError("Merged legacy verified_quote contradicts member aggregate")
        for count_key, exp_cnt in (
            ("cited_in", cited_in),
            ("relocated_in", relocated_in),
            ("verified_in", verified_in),
        ):
            if count_key in row:
                cval = row[count_key]
                if not is_strict_int(cval) or cval != exp_cnt:
                    raise ValueError(
                        f"Merged legacy {count_key}={cval!r} contradicts member count ({exp_cnt})"
                    )

        for str_rep_k in ("target_file", "target_quote", "authority_file", "authority_quote", "what"):
            if str_rep_k in row and not isinstance(row[str_rep_k], str):
                raise ValueError(f"Merged legacy {str_rep_k!r} must be a string when present (got {row[str_rep_k]!r})")
        if "confidence" in row and row["confidence"] not in CONFIDENCES:
            raise ValueError(f"Merged legacy 'confidence' must be in {CONFIDENCES} (got {row['confidence']!r})")
        for res_rep_k in ("target_file_resolved", "authority_file_resolved"):
            if res_rep_k in row and row[res_rep_k] is not None and not isinstance(row[res_rep_k], str):
                raise ValueError(f"Merged legacy {res_rep_k!r} must be str or None (got {row[res_rep_k]!r})")
        for side_chk_k in ("target_check", "authority_check"):
            if side_chk_k in row:
                if not isinstance(row[side_chk_k], str):
                    raise ValueError(f"Merged legacy {side_chk_k!r} must be a string (got {row[side_chk_k]!r})")
                mapped_sc = "far_ambiguous" if row[side_chk_k] == "far" else row[side_chk_k]
                if mapped_sc not in CHECK_STATUSES:
                    raise ValueError(f"Unsupported merged legacy {side_chk_k}={row[side_chk_k]!r}")
        for how_rep_k in ("target_how", "authority_how"):
            if how_rep_k in row and not isinstance(row[how_rep_k], str):
                raise ValueError(f"Merged legacy {how_rep_k!r} must be a string when present (got {row[how_rep_k]!r})")

        cleaned_top_probs: list[str] | None = None
        if "problems" in row:
            rprobs = row["problems"]
            if rprobs is None or not isinstance(rprobs, list) or any(not isinstance(p, str) or not p.strip() for p in rprobs):
                raise ValueError("Merged legacy 'problems' must be a list of non-empty strings when present, not None")
            cleaned_top_probs = [p.strip() for p in rprobs]
            if cluster_verdict == "cited" and cleaned_top_probs:
                raise ValueError(f"Cited merged legacy row cannot carry problems: {cleaned_top_probs!r}")
            if cluster_verdict != "cited" and not cleaned_top_probs:
                raise ValueError("Non-cited merged legacy row cannot specify an empty problems list")

        if cluster_verdict in ("cited", "relocated"):
            if "distance_bytes" in row:
                if row["distance_bytes"] is None:
                    raise ValueError("Verified merged legacy row cannot specify null distance_bytes")
                if not is_strict_int(row["distance_bytes"]) or row["distance_bytes"] < 1:
                    raise ValueError(
                        f"Verified merged legacy distance_bytes must be a strict int >= 1 (got {row['distance_bytes']!r})"
                    )
            if "distance_tokens" in row:
                if row["distance_tokens"] is None:
                    raise ValueError("Verified merged legacy row cannot specify null distance_tokens")
                if not is_strict_int(row["distance_tokens"]) or row["distance_tokens"] < 0:
                    raise ValueError(
                        f"Verified merged legacy distance_tokens must be a strict int >= 0 (got {row['distance_tokens']!r})"
                    )
        else:
            if "distance_bytes" in row and row["distance_bytes"] is not None:
                raise ValueError("Failed merged legacy row cannot carry non-null distance_bytes")
            if "distance_tokens" in row and row["distance_tokens"] is not None:
                raise ValueError("Failed merged legacy row cannot carry non-null distance_tokens")
            if "snap_triage" in row and row["snap_triage"] is not None:
                raise ValueError("Failed merged legacy row cannot carry non-null snap_triage")

        claims: list[str] = []
        for m in members_v2:
            w = m["what"].strip()
            if w and w not in claims:
                claims.append(w)
        if not claims:
            raise ValueError("Merged finding cluster has no non-empty 'what' claim across members")
        if "distinct_claims" in row and row["distinct_claims"] != claims:
            raise ValueError(
                f"Merged legacy distinct_claims ({row['distinct_claims']!r}) disagrees with member claims ({claims!r})"
            )

        # Supplied top-level `snap_triage` is type- and shape-checked BEFORE any member comparison (same rules as
        # schema K / `validate_checked_finding_v2_invariants`): Python equality alone would let `True == 1.0`
        # (and `False == 0.0`) match a member's numeric score and emit a row the single converter rejects.
        def _checked_top_level_snap(snap_top: Any) -> dict[str, Any] | None:
            if snap_top is None:
                return None
            if not isinstance(snap_top, Mapping):
                raise ValueError(f"Merged legacy snap_triage must be a mapping or None (got {snap_top!r})")
            req_snap_top = {"model", "genuine_prob", "classification", "classification_confidence", "severity_score"}
            if set(snap_top.keys()) != req_snap_top:
                raise ValueError(
                    f"Merged legacy snap_triage key mismatch: {sorted(map(str, set(snap_top.keys()) ^ req_snap_top))}"
                )
            if not isinstance(snap_top["model"], str) or not snap_top["model"].strip():
                raise ValueError("Merged legacy snap_triage.model must be a non-empty string")
            if not isinstance(snap_top["classification"], str) or snap_top["classification"] not in SNAP_CLASSIFICATIONS:
                raise ValueError(f"Invalid merged legacy snap_triage.classification: {snap_top['classification']!r}")
            for sfield, s_lo, s_hi in (
                ("genuine_prob", 0.0, 1.0),
                ("classification_confidence", 0.0, 1.0),
                ("severity_score", 1.0, 5.0),
            ):
                sval = snap_top[sfield]
                if isinstance(sval, bool) or not isinstance(sval, (int, float)) or not (s_lo <= float(sval) <= s_hi):
                    raise ValueError(
                        f"Merged legacy snap_triage.{sfield} must be a non-boolean number in [{s_lo}, {s_hi}] (got {sval!r})"
                    )
            return dict(snap_top)

        top_snap_supplied = "snap_triage" in row
        top_snap_checked = _checked_top_level_snap(row["snap_triage"]) if top_snap_supplied else None

        # Globally malformed supplied line fields (wrong type, < 1, reversed range, non-line actuals) are rejected
        # here once, independent of any member. Whether a well-formed value fits a particular member's file bounds
        # or check status is candidate-local and only eliminates that candidate below.
        for side_pre in ("target", "authority"):
            if f"{side_pre}_line" in row:
                _strict_legacy_cited_line(row[f"{side_pre}_line"], f"{side_pre}_line", "bad line")
            for act_pre_k in (f"{side_pre}_line_actual", f"{side_pre}_line_end_actual"):
                if act_pre_k in row:
                    _strict_legacy_actual_line(row[act_pre_k], act_pre_k)

        candidate_pairs = [
            (raw_m, v2_m) for raw_m, v2_m in zip(raw_members, members_v2) if v2_m["verdict"] == cluster_verdict
        ]
        local_eliminations: list[str] = []
        direct_rep_keys = (
            "target_file", "target_quote", "authority_file", "authority_quote",
            "what", "confidence", "target_file_resolved", "authority_file_resolved",
        )
        present_direct = [k for k in direct_rep_keys if k in row]

        def _matches_supplied_top_level(raw_cand: Mapping[str, Any], cand: Mapping[str, Any]) -> bool:
            for k in present_direct:
                if row[k] != cand[k]:
                    return False
            for side_k in ("target", "authority"):
                chk_k = f"{side_k}_check"
                if chk_k in row:
                    raw_c = row[chk_k]
                    norm_c = "far_ambiguous" if raw_c == "far" else raw_c
                    if norm_c != cand[chk_k]:
                        return False
                f_r_cand = cand[f"{side_k}_file_resolved"]
                max_l_cand = _file_max_lines(f_r_cand, side_k)

                line_k = f"{side_k}_line"
                if line_k in row:
                    try:
                        parsed_cl, rng_end_cl = _strict_legacy_cited_line(row[line_k], line_k, cand[chk_k])
                    except ValueError as cand_exc:
                        # Well-formed globally (pre-validated above) but unparseable under THIS member's status.
                        local_eliminations.append(str(cand_exc))
                        return False
                    if max_l_cand is not None:
                        if parsed_cl is not None and not (1 <= parsed_cl <= max_l_cand):
                            local_eliminations.append(
                                f"{line_k} ({parsed_cl}) out of file bounds 1..{max_l_cand} on {f_r_cand!r}"
                            )
                            return False
                        if rng_end_cl is not None and not (1 <= rng_end_cl <= max_l_cand):
                            local_eliminations.append(
                                f"{line_k} range end ({rng_end_cl}) out of file bounds 1..{max_l_cand} on {f_r_cand!r}"
                            )
                            return False
                    if parsed_cl != cand[line_k]:
                        return False
                    if rng_end_cl is not None:
                        _rc_start, rc_rng_end = _strict_legacy_cited_line(
                            raw_cand.get(line_k), line_k, cand[chk_k]
                        )
                        if rng_end_cl != rc_rng_end:
                            return False

                act_k = f"{side_k}_line_actual"
                if act_k in row:
                    norm_act = _strict_legacy_actual_line(row[act_k], act_k)
                    if max_l_cand is not None and norm_act is not None and not (1 <= norm_act <= max_l_cand):
                        local_eliminations.append(
                            f"{act_k} ({norm_act}) out of file bounds 1..{max_l_cand} on {f_r_cand!r}"
                        )
                        return False
                    if norm_act != cand[act_k]:
                        return False

                end_k = f"{side_k}_line_end_actual"
                if end_k in row:
                    norm_end = _strict_legacy_actual_line(row[end_k], end_k)
                    if max_l_cand is not None and norm_end is not None and not (1 <= norm_end <= max_l_cand):
                        local_eliminations.append(
                            f"{end_k} ({norm_end}) out of file bounds 1..{max_l_cand} on {f_r_cand!r}"
                        )
                        return False
                    if norm_end != cand[end_k]:
                        return False

                how_k = f"{side_k}_how"
                if how_k in row:
                    norm_how = _clean_legacy_how(
                        row[how_k], cand[chk_k], cand[f"{side_k}_quote"], key_present=True
                    )
                    if norm_how != cand[how_k]:
                        return False

            if "distance_bytes" in row and row["distance_bytes"] != cand["distance_bytes"]:
                return False
            if "distance_tokens" in row and row["distance_tokens"] != cand["distance_tokens"]:
                return False
            if cleaned_top_probs is not None:
                cand_probs = list(cleaned_top_probs)
                t_res_c = cand["target_file_resolved"]
                a_res_c = cand["authority_file_resolved"]
                t_rb = bool(
                    t_res_c is not None and "/" in t_res_c and section_roles.get(t_res_c.split("/", 1)[0]) != "target"
                )
                a_rb = bool(
                    a_res_c is not None and "/" in a_res_c and section_roles.get(a_res_c.split("/", 1)[0]) != "authority"
                )
                if (t_rb or a_rb) and not any(("section" in p.lower() or "role" in p.lower()) for p in cand_probs):
                    cand_probs.append("legacy section role mismatch")
                if cand_probs != cand["problems"]:
                    return False
            if top_snap_supplied:
                cand_snap = cand["snap_triage"]
                cand_snap_cmp = dict(cand_snap) if isinstance(cand_snap, Mapping) else cand_snap
                if top_snap_checked != cand_snap_cmp:
                    return False
            if "file" in row:
                if cand["target_file_resolved"] is not None:
                    if row["file"] != cand["target_file_resolved"]:
                        return False
                elif row["file"] is not None and row["file"] != cand["target_file"]:
                    return False
            return True

        matching_reps = [cand for raw_cand, cand in candidate_pairs if _matches_supplied_top_level(raw_cand, cand)]
        if not matching_reps:
            elim_note = (
                f" (candidate-local eliminations: {'; '.join(dict.fromkeys(local_eliminations))})"
                if local_eliminations
                else ""
            )
            raise ValueError(
                "Merged legacy row top-level representative fields contradict all cluster-verdict members" + elim_note
            )
        rep = matching_reps[0]

        merged_out: dict[str, Any] = {
            **rep,
            "n": row["n"],
            "file": rep["target_file_resolved"],
            "runs": runs_v2,
            "cited_in": cited_in,
            "relocated_in": relocated_in,
            "verified_in": verified_in,
            "distinct_claims": claims,
            "members": members_v2,
        }
        validate_checked_finding_v2_invariants(
            merged_out, section_roles=section_roles, corpus_lines=resolved_lines
        )
        return merged_out

    for str_key in (
        "target_check", "authority_check", "target_file", "authority_file",
        "target_quote", "authority_quote", "what",
    ):
        if not isinstance(row.get(str_key), str):
            raise ValueError(f"Legacy finding field {str_key!r} must be a string (got {row.get(str_key)!r})")

    t_status_raw = row["target_check"]
    a_status_raw = row["authority_check"]
    t_status = "far_ambiguous" if t_status_raw == "far" else t_status_raw
    a_status = "far_ambiguous" if a_status_raw == "far" else a_status_raw
    if t_status not in CHECK_STATUSES or a_status not in CHECK_STATUSES:
        raise ValueError(f"Unsupported legacy check status pair: ({t_status_raw!r}, {a_status_raw!r})")

    t_quote = row["target_quote"]
    a_quote = row["authority_quote"]

    t_line, t_rng_end = _strict_legacy_cited_line(row.get("target_line"), "target_line", t_status)
    a_line, a_rng_end = _strict_legacy_cited_line(row.get("authority_line"), "authority_line", a_status)
    t_act = _strict_legacy_actual_line(row.get("target_line_actual"), "target_line_actual")
    a_act = _strict_legacy_actual_line(row.get("authority_line_actual"), "authority_line_actual")
    t_end = (
        _strict_legacy_actual_line(row["target_line_end_actual"], "target_line_end_actual")
        if "target_line_end_actual" in row
        else t_act
    )
    a_end = (
        _strict_legacy_actual_line(row["authority_line_end_actual"], "authority_line_end_actual")
        if "authority_line_end_actual" in row
        else a_act
    )
    t_res = row.get("target_file_resolved")
    a_res = row.get("authority_file_resolved")
    if t_res is not None and not isinstance(t_res, str):
        raise ValueError(f"target_file_resolved must be str or None (got {t_res!r})")
    if a_res is not None and not isinstance(a_res, str):
        raise ValueError(f"authority_file_resolved must be str or None (got {a_res!r})")

    # Bound cited lines, range upper bounds, actual start lines, AND actual end lines against offsets / corpus_lines
    # BEFORE applying tolerances, and check candidate consistency against line_byte_offsets when available.
    for side_label, raw_fn, f_r, c_l, r_end, s_a, e_a in (
        ("target", row["target_file"], t_res, t_line, t_rng_end, t_act, t_end),
        ("authority", row["authority_file"], a_res, a_line, a_rng_end, a_act, a_end),
    ):
        max_lines = _file_max_lines(f_r, side_label, raw_fn)
        if max_lines is not None:
            if c_l is not None and not (1 <= c_l <= max_lines):
                raise ValueError(
                    f"{side_label}_line ({c_l}) out of file bounds 1..{max_lines} on {f_r!r}"
                )
            if r_end is not None and not (1 <= r_end <= max_lines):
                raise ValueError(
                    f"{side_label}_line range end ({r_end}) out of file bounds 1..{max_lines} on {f_r!r}"
                )
            if s_a is not None and not (1 <= s_a <= max_lines):
                raise ValueError(
                    f"{side_label}_line_actual ({s_a}) out of file bounds 1..{max_lines} on {f_r!r}"
                )
            if e_a is not None and not (1 <= e_a <= max_lines):
                raise ValueError(
                    f"{side_label}_line_end_actual ({e_a}) out of file bounds 1..{max_lines} on {f_r!r}"
                )

    t_how = _clean_legacy_how(row.get("target_how"), t_status, t_quote, key_present=("target_how" in row))
    a_how = _clean_legacy_how(row.get("authority_how"), a_status, a_quote, key_present=("authority_how" in row))

    expected_verdict = compute_expected_verdict(t_status, a_status, t_res, a_res, section_roles)
    if "verdict" in row:
        if row["verdict"] not in VERDICTS:
            raise ValueError(f"Invalid legacy verdict: {row['verdict']!r}")
        if row["verdict"] != expected_verdict:
            raise ValueError(f"Legacy row verdict {row['verdict']!r} contradicts computed verdict {expected_verdict!r}")
    if "cited" in row:
        if not isinstance(row["cited"], bool):
            raise ValueError(f"Legacy row 'cited' must be a boolean when present (got {row['cited']!r})")
        if row["cited"] != (expected_verdict == "cited"):
            raise ValueError(
                f"Legacy row cited={row['cited']!r} contradicts computed verdict {expected_verdict!r}"
            )
    if "verified_quote" in row:
        if not isinstance(row["verified_quote"], bool):
            raise ValueError(
                f"Legacy row 'verified_quote' must be a boolean when present (got {row['verified_quote']!r})"
            )
        if row["verified_quote"] != (expected_verdict in ("cited", "relocated")):
            raise ValueError("Legacy row verified_quote contradicts computed verdict")

    verdict = expected_verdict
    cited = verdict == "cited"
    vquote = verdict in ("cited", "relocated")

    if "problems" in row and row["problems"] is None:
        raise ValueError("Legacy row 'problems' must be a list of strings when present, not None")
    raw_probs = row.get("problems")
    if raw_probs is not None and (
        not isinstance(raw_probs, list) or any(not isinstance(p, str) or not p.strip() for p in raw_probs)
    ):
        raise ValueError("Legacy row 'problems' must be a list of non-empty strings")
    problems = [p.strip() for p in (raw_probs or []) if p.strip()]
    if verdict == "cited" and problems:
        raise ValueError(f"Legacy cited row must not carry problems (got {problems!r})")

    t_role_bad = bool(
        t_res is not None and "/" in t_res and section_roles.get(t_res.split("/", 1)[0]) != "target"
    )
    a_role_bad = bool(
        a_res is not None and "/" in a_res and section_roles.get(a_res.split("/", 1)[0]) != "authority"
    )
    if (t_role_bad or a_role_bad) and not any(("section" in p.lower() or "role" in p.lower()) for p in problems):
        problems.append("legacy section role mismatch")
    if verdict != "cited" and not problems:
        if verdict == "relocated":
            problems = ["legacy relocated quote"]
        else:
            problems = [f"legacy check failed ({t_status} / {a_status})"]

    d_bytes: int | None = None
    d_toks: int | None = None
    if vquote:
        if "distance_bytes" in row and row["distance_bytes"] is None:
            raise ValueError("Verified legacy row cannot specify null distance_bytes")
        if "distance_tokens" in row and row["distance_tokens"] is None:
            raise ValueError("Verified legacy row cannot specify null distance_tokens")
        if resolved_lines is None:
            raise ValueError(
                "Cannot certify verified v1 finding without corpus_text or corpus_lines to verify file "
                "resolution, quote occurrence, tier provenance, and line bounds against the source corpus"
            )
        if (
            t_res is None
            or a_res is None
            or t_act is None
            or a_act is None
            or t_end is None
            or a_end is None
            or t_end < t_act
            or a_end < a_act
        ):
            raise ValueError(
                f"Verified legacy row missing valid actual span endpoints: target=[{t_act}, {t_end}], authority=[{a_act}, {a_end}]"
            )
        if t_res == a_res:
            raise ValueError(f"Verified legacy row target and authority must resolve to distinct files (got {t_res!r})")
        if line_byte_offsets is not None:
            t_offs = line_byte_offsets[t_res]
            a_offs = line_byte_offsets[a_res]
            d_bytes = abs(t_offs[t_act - 1] - a_offs[a_act - 1])
            if d_bytes < 1:
                raise ValueError(f"Computed distance_bytes must be >= 1 across distinct files (got {d_bytes})")
            if corpus_bytes is not None and d_bytes >= corpus_bytes:
                raise ValueError(
                    f"Computed distance_bytes ({d_bytes}) cannot be >= corpus_bytes ({corpus_bytes})"
                )
            if row.get("distance_bytes") is not None:
                if not is_strict_int(row["distance_bytes"]) or row["distance_bytes"] != d_bytes:
                    raise ValueError(
                        f"Legacy distance_bytes ({row['distance_bytes']!r}) disagrees with corpus ({d_bytes})"
                    )
        elif row.get("distance_bytes") is not None:
            raw_db = row["distance_bytes"]
            if not is_strict_int(raw_db) or raw_db < 1:
                raise ValueError(f"Verified finding distance_bytes must be a strict integer >= 1 (got {raw_db!r})")
            t_flns = resolved_lines[t_res]
            a_flns = resolved_lines[a_res]
            t_hdr_b = len(f"===== FILE: {t_res} =====\n".encode("utf-8"))
            a_hdr_b = len(f"===== FILE: {a_res} =====\n".encode("utf-8"))
            t_pre_b = sum(_min_numbered_line_bytes(i_1, t_flns[i_1 - 1]) for i_1 in range(1, t_act))
            t_tail_b = sum(_min_numbered_line_bytes(i_1, t_flns[i_1 - 1]) for i_1 in range(t_act, len(t_flns) + 1))
            a_pre_b = sum(_min_numbered_line_bytes(i_1, a_flns[i_1 - 1]) for i_1 in range(1, a_act))
            a_tail_b = sum(_min_numbered_line_bytes(i_1, a_flns[i_1 - 1]) for i_1 in range(a_act, len(a_flns) + 1))
            # The two files can only be laid out target-first or authority-first. ONE of those orderings must
            # satisfy BOTH its minimum line-start gap and (when `corpus_bytes` is known) its minimum total extent;
            # taking each minimum over the orderings independently accepts gaps no physical layout can produce.
            order_bounds = (
                ("target-first", t_tail_b + a_hdr_b + a_pre_b, t_hdr_b + t_pre_b + raw_db + a_tail_b),
                ("authority-first", a_tail_b + t_hdr_b + t_pre_b, a_hdr_b + a_pre_b + raw_db + t_tail_b),
            )
            min_phys_sep = min(o_gap for _o_name, o_gap, _o_ext in order_bounds)
            if raw_db < min_phys_sep:
                raise ValueError(
                    f"Supplied distance_bytes ({raw_db}) is smaller than the physical minimum separation "
                    f"({min_phys_sep}) between {t_res!r}:{t_act} and {a_res!r}:{a_act}"
                )
            if corpus_bytes is not None and raw_db >= corpus_bytes:
                raise ValueError(
                    f"Supplied distance_bytes ({raw_db}) cannot be >= corpus_bytes ({corpus_bytes})"
                )
            if not any(
                raw_db >= o_gap and (corpus_bytes is None or o_ext <= corpus_bytes)
                for _o_name, o_gap, o_ext in order_bounds
            ):
                order_detail = "; ".join(
                    f"{o_name} needs gap >= {o_gap} and corpus extent >= {o_ext}"
                    for o_name, o_gap, o_ext in order_bounds
                )
                raise ValueError(
                    f"Supplied distance_bytes ({raw_db}) fits no single file ordering within corpus_bytes="
                    f"{corpus_bytes} between {t_res!r}:{t_act} and {a_res!r}:{a_act} ({order_detail})"
                )
            d_bytes = raw_db
        else:
            raise ValueError(
                "Cannot upgrade verified v1 finding without corpus_text (or line_byte_offsets + corpus_lines / "
                "measured distance_bytes >= 1); refusing to manufacture zero distance"
            )

        expected_dt = estimate_token_distance(d_bytes, corpus_bytes=corpus_bytes, prompt_tokens=prompt_tokens)
        if row.get("distance_tokens") is not None:
            raw_dt = row["distance_tokens"]
            if not is_strict_int(raw_dt) or raw_dt < 0:
                raise ValueError(f"Verified finding distance_tokens must be a strict integer >= 0 (got {raw_dt!r})")
            if raw_dt != expected_dt:
                raise ValueError(
                    f"Legacy distance_tokens ({raw_dt}) disagrees with documented estimate_token_distance policy ({expected_dt})"
                )
        d_toks = expected_dt
    else:
        if row.get("distance_bytes") is not None or row.get("distance_tokens") is not None:
            raise ValueError("Failed legacy finding must not carry non-null distance_bytes or distance_tokens")
    snap_val = row.get("snap_triage") if vquote else None
    if not vquote and row.get("snap_triage") is not None:
        raise ValueError("Failed legacy finding must not carry non-null snap_triage")

    conf = row.get("confidence")
    if conf not in CONFIDENCES:
        raise ValueError(f"Invalid or missing confidence {conf!r}; expected one of {CONFIDENCES}")

    out: dict[str, Any] = {
        "n": row["n"],
        "target_file": row["target_file"],
        "target_line": t_line,
        "target_quote": t_quote,
        "authority_file": row["authority_file"],
        "authority_line": a_line,
        "authority_quote": a_quote,
        "what": row["what"],
        "confidence": conf,
        "target_check": t_status,
        "target_line_actual": t_act,
        "target_line_end_actual": t_end,
        "target_file_resolved": t_res,
        "target_how": t_how,
        "authority_check": a_status,
        "authority_line_actual": a_act,
        "authority_line_end_actual": a_end,
        "authority_file_resolved": a_res,
        "authority_how": a_how,
        "cited": cited,
        "verdict": verdict,
        "verified_quote": vquote,
        "distance_bytes": d_bytes,
        "distance_tokens": d_toks,
        "problems": problems,
        "snap_triage": snap_val,
    }
    validate_checked_finding_v2_invariants(out, section_roles=section_roles, corpus_lines=resolved_lines)
    return out


def upgrade_v1_manifest(
    man: Mapping[str, Any],
    *,
    prefix_text: str | None = None,
    task_text: str | None = None,
) -> dict[str, Any]:
    """Honestly upcast a v1 `manifest.json` to v2 by recomputing real byte spans, line counts, and SHA-256 digests.

    Compares ANY supplied digest (`corpus_sha256`, `prefix_sha256`, `task_sha256`) and byte/worker count
    before replacement; refuses placeholder `'0'*64` hashes, mismatched component digests, synthetic `[0, 1)`
    byte spans, contradictory file line counts (`recorded_lines != actual_lines`), or clamped `> 4,000,000` estimates.
    """
    if not isinstance(man, Mapping):
        raise ValueError("man must be a mapping")
    if "schema_version" in man:
        sv = man["schema_version"]
        if not is_strict_int(sv) or sv not in (1, 2):
            raise ValueError(f"manifest.schema_version must be strict int 1 or 2 when present (got {sv!r})")

    if is_strict_int(man.get("schema_version")) and man.get("schema_version") == 2:
        out_v2 = dict(man)
        validate_manifest_v2_invariants(out_v2)
        if prefix_text is not None or task_text is not None:
            if not isinstance(prefix_text, str) or not prefix_text or not isinstance(task_text, str) or not task_text:
                raise ValueError("Both non-empty prefix_text and task_text are required when verifying manifest source")
            p_raw = prefix_text.encode("utf-8")
            t_raw = task_text.encode("utf-8")
            c_raw = p_raw + b"\n" + t_raw
            if out_v2.get("prefix_bytes") != len(p_raw) or out_v2.get("corpus_bytes") != len(c_raw):
                raise ValueError("v2 manifest prefix_bytes / corpus_bytes disagree with supplied prefix_text + task_text")
            if out_v2.get("prefix_sha256") != hashlib.sha256(p_raw).hexdigest():
                raise ValueError("v2 manifest prefix_sha256 disagrees with supplied prefix_text")
            if out_v2.get("task_sha256") != hashlib.sha256(t_raw).hexdigest():
                raise ValueError("v2 manifest task_sha256 disagrees with supplied task_text")
            if out_v2.get("corpus_sha256") != hashlib.sha256(c_raw).hexdigest():
                raise ValueError("v2 manifest corpus_sha256 disagrees with supplied prefix_text + task_text")
            spans_v2 = index_corpus_file_byte_spans(prefix_text)
            lines_v2 = index_corpus_line_byte_offsets(prefix_text)
            seen_v2: set[str] = set()
            for sec_v2 in out_v2["sections"]:
                for f_v2 in sec_v2["files"]:
                    fid_v2 = f_v2["file"]
                    if fid_v2 not in spans_v2:
                        raise ValueError(f"v2 manifest file {fid_v2!r} missing from supplied prefix_text")
                    seen_v2.add(fid_v2)
                    if (f_v2["prefix_byte_start"], f_v2["prefix_byte_end"]) != spans_v2[fid_v2]:
                        raise ValueError(f"v2 manifest byte span mismatch on {fid_v2!r}")
                    if f_v2["lines"] != len(lines_v2.get(fid_v2, [])):
                        raise ValueError(f"v2 manifest line count mismatch on {fid_v2!r}")
            if set(spans_v2.keys()) != seen_v2:
                raise ValueError("Supplied prefix_text contains files absent from v2 manifest.sections")
        return out_v2

    if not isinstance(prefix_text, str) or not prefix_text or not isinstance(task_text, str) or not task_text:
        raise ValueError(
            "upgrade_v1_manifest requires non-empty prefix_text and task_text to recompute authentic "
            "file byte spans, line counts, and SHA-256 digests (refusing placeholder hashes or synthetic spans)"
        )

    prefix_raw = prefix_text.encode("utf-8")
    task_raw = task_text.encode("utf-8")
    combined_raw = prefix_raw + b"\n" + task_raw

    p_bytes = len(prefix_raw)
    c_bytes = len(combined_raw)
    p_sha = hashlib.sha256(prefix_raw).hexdigest()
    t_sha = hashlib.sha256(task_raw).hexdigest()
    c_sha = hashlib.sha256(combined_raw).hexdigest()

    for digest_key, expected_sha in (
        ("corpus_sha256", c_sha),
        ("prefix_sha256", p_sha),
        ("task_sha256", t_sha),
    ):
        if digest_key in man:
            supplied_sha = man[digest_key]
            if not is_valid_nonplaceholder_sha256(supplied_sha):
                raise ValueError(f"Invalid or placeholder legacy {digest_key}: {supplied_sha!r}")
            if supplied_sha != expected_sha:
                raise ValueError(
                    f"Legacy manifest {digest_key} ({supplied_sha}) disagrees with supplied source ({expected_sha})"
                )

    for size_key, expected_bytes in (("corpus_bytes", c_bytes), ("prefix_bytes", p_bytes)):
        if size_key in man and man[size_key] is not None:
            s_val = man[size_key]
            if not is_strict_int(s_val) or s_val != expected_bytes:
                raise ValueError(
                    f"Legacy manifest {size_key} ({s_val!r}) disagrees with supplied source ({expected_bytes})"
                )

    spans = index_corpus_file_byte_spans(prefix_text)
    line_index = index_corpus_line_byte_offsets(prefix_text)

    if "est_tokens" in man and man["est_tokens"] is not None:
        raw_est = man["est_tokens"]
        if not is_strict_int(raw_est):
            raise ValueError(f"est_tokens must be a strict integer (got {raw_est!r})")
        est_tok = raw_est
    elif "est_tokens" in man and man["est_tokens"] is None:
        raise ValueError("est_tokens must not be None when present")
    else:
        est_tok = max(1, round(c_bytes / BYTES_PER_SAVANT_TOKEN))

    workers = max_safe_concurrent_runs(est_tok)
    if "max_concurrent_runs_5m_pool" in man:
        sup_w = man["max_concurrent_runs_5m_pool"]
        if not is_strict_int(sup_w) or sup_w != workers:
            raise ValueError(
                f"Legacy manifest max_concurrent_runs_5m_pool ({sup_w!r}) != max_safe_concurrent_runs({est_tok}) ({workers})"
            )

    raw_sections = man.get("sections")
    if not isinstance(raw_sections, list) or len(raw_sections) < 2:
        raise ValueError("Legacy manifest must contain at least 2 sections")

    if "breadcrumb_interval" in man and man["breadcrumb_interval"] is not None:
        b_int = man["breadcrumb_interval"]
        if not is_strict_int(b_int):
            raise ValueError(f"breadcrumb_interval must be a strict integer (got {b_int!r})")
    else:
        b_int = 0

    if "plants" in man and man["plants"] is not None:
        plants_int = man["plants"]
        if not is_strict_int(plants_int) or plants_int < 0:
            raise ValueError(f"plants must be a non-negative strict integer (got {plants_int!r})")
    else:
        plants_int = 0

    seen_manifest_files: set[str] = set()
    sections_v2: list[dict[str, Any]] = []
    for sec in raw_sections:
        if not isinstance(sec, Mapping):
            raise ValueError("Manifest section must be a mapping")
        if not isinstance(sec.get("name"), str) or not sec["name"]:
            raise ValueError(f"Invalid section name: {sec.get('name')!r}")
        sname = sec["name"]
        skipped_val = sec.get("skipped_binary", 0)
        if skipped_val is None:
            skipped_val = 0
        if not is_strict_int(skipped_val) or skipped_val < 0:
            raise ValueError(f"skipped_binary must be a non-negative integer on {sname!r}")
        raw_files = sec.get("files")
        if raw_files is not None and not isinstance(raw_files, list):
            raise ValueError(f"section.files must be a list on {sname!r}")
        files_v2: list[dict[str, Any]] = []
        for f in raw_files or []:
            if not isinstance(f, Mapping) or not isinstance(f.get("file"), str):
                raise ValueError(f"Invalid file entry in section {sname!r}: {f!r}")
            fid = f["file"]
            if fid not in spans:
                raise ValueError(f"Manifest file {fid!r} not found in supplied prefix_text")
            seen_manifest_files.add(fid)
            b_start, b_end = spans[fid]
            if "prefix_byte_start" in f and f["prefix_byte_start"] is not None:
                if not is_strict_int(f["prefix_byte_start"]) or f["prefix_byte_start"] != b_start:
                    raise ValueError(f"Legacy prefix_byte_start mismatch on {fid!r}")
            if "prefix_byte_end" in f and f["prefix_byte_end"] is not None:
                if not is_strict_int(f["prefix_byte_end"]) or f["prefix_byte_end"] != b_end:
                    raise ValueError(f"Legacy prefix_byte_end mismatch on {fid!r}")
            rel = fid.split("/", 1)[1] if "/" in fid else fid
            f_sha = f.get("sha256")
            if not is_valid_nonplaceholder_sha256(f_sha):
                raise ValueError(f"Invalid or placeholder file sha256 on {fid!r}: {f_sha!r}")
            actual_lines = len(line_index.get(fid, []))
            if "lines" in f and f["lines"] is not None:
                rec_lines = f["lines"]
                if not is_strict_int(rec_lines) or rec_lines != actual_lines:
                    raise ValueError(
                        f"Legacy manifest line count {rec_lines!r} on {fid!r} contradicts actual prefix lines ({actual_lines})"
                    )
                recorded_lines = rec_lines
            else:
                recorded_lines = actual_lines
            repo_rel = f.get("repo_relpath", rel)
            if not isinstance(repo_rel, str) or not repo_rel:
                raise ValueError(f"Invalid repo_relpath on {fid!r}: {repo_rel!r}")
            files_v2.append({
                "file": fid,
                "repo_relpath": repo_rel,
                "lines": recorded_lines,
                "sha256": f_sha,
                "prefix_byte_start": b_start,
                "prefix_byte_end": b_end,
            })
        sec_source = sec.get("source", "")
        if not isinstance(sec_source, str):
            raise ValueError(f"section.source must be a string on {sname!r}")
        sections_v2.append({
            "name": sname,
            "role": sec.get("role"),
            "source": sec_source,
            "url": sec.get("url"),
            "subdir": sec.get("subdir"),
            "commit": sec.get("commit"),
            "skipped_binary": skipped_val,
            "files": files_v2,
        })

    if set(spans.keys()) != seen_manifest_files:
        missing = sorted(set(spans.keys()) - seen_manifest_files)
        raise ValueError(f"Supplied prefix_text contains files absent from manifest.sections: {missing}")

    title_val = man.get("title", "")
    if not isinstance(title_val, str):
        raise ValueError(f"manifest.title must be a string (got {title_val!r})")

    upgraded: dict[str, Any] = {
        "schema_version": 2,
        "title": title_val,
        "breadcrumb_interval": b_int,
        "corpus_bytes": c_bytes,
        "corpus_sha256": c_sha,
        "prefix_bytes": p_bytes,
        "prefix_sha256": p_sha,
        "task_sha256": t_sha,
        "est_tokens": est_tok,
        "max_concurrent_runs_5m_pool": workers,
        "plants": plants_int,
        "sections": sections_v2,
    }
    validate_manifest_v2_invariants(upgraded)
    return upgraded


def upgrade_v1_run_meta(
    meta: Mapping[str, Any],
    *,
    corpus_sha256: str | None = None,
) -> dict[str, Any]:
    """Honestly upcast an archived v1 `out/meta.json` to v2 without inventing telemetry observations.

    - Requires explicit `model` and `effort` in `meta`, plus a non-placeholder 64-hex `corpus_sha256`.
    - When both `meta['corpus_sha256']` and `corpus_sha256` parameter are present, verifies they match
      (conflicting hashes raise `ValueError`). Rejects all-zero `'0'*64` placeholder digests.
    - Preserves unknown/unrecorded telemetry fields (`prompt_bytes`, `seconds`, `events`, `reasoning_chars`,
      `retries`, `done_seen`, `structured_output`) as `None` instead of manufacturing `0` or `False`!
    """
    if not isinstance(meta, Mapping):
        raise ValueError("meta must be a mapping")
    if "schema_version" in meta:
        sv = meta["schema_version"]
        if not is_strict_int(sv) or sv not in (1, 2):
            raise ValueError(f"meta.schema_version must be strict int 1 or 2 when present (got {sv!r})")

    meta_csha = meta.get("corpus_sha256")
    if meta_csha is not None and not is_valid_nonplaceholder_sha256(meta_csha):
        raise ValueError(f"Invalid or placeholder meta.corpus_sha256: {meta_csha!r}")
    if corpus_sha256 is not None and not is_valid_nonplaceholder_sha256(corpus_sha256):
        raise ValueError(f"Invalid or placeholder corpus_sha256 parameter: {corpus_sha256!r}")
    if meta_csha is not None and corpus_sha256 is not None and meta_csha != corpus_sha256:
        raise ValueError(
            f"Conflicting corpus_sha256 between meta ({meta_csha}) and expected source ({corpus_sha256})"
        )

    if is_strict_int(meta.get("schema_version")) and meta.get("schema_version") == 2:
        out_v2 = dict(meta)
        if out_v2.get("corpus_sha256") is None and corpus_sha256 is not None:
            out_v2["corpus_sha256"] = corpus_sha256
        validate_run_meta_v2_invariants(out_v2)
        return out_v2

    resolved_csha = meta_csha if meta_csha is not None else corpus_sha256
    if not is_valid_nonplaceholder_sha256(resolved_csha) or not isinstance(resolved_csha, str):
        raise ValueError(
            "upgrade_v1_run_meta requires a non-placeholder 64-hex corpus_sha256 in meta or corpus_sha256 parameter"
        )

    model_raw = meta.get("model")
    if not isinstance(model_raw, str) or not model_raw.strip():
        raise ValueError("upgrade_v1_run_meta requires explicit non-empty 'model' in legacy meta (refusing to invent model)")
    effort = meta.get("effort")
    if effort not in EFFORTS:
        raise ValueError(f"upgrade_v1_run_meta requires explicit 'effort' in {EFFORTS} (got {effort!r})")

    raw_usage = meta.get("usage")
    valid_usage: dict[str, Any] | None = None
    if isinstance(raw_usage, Mapping) and raw_usage.get("prompt_tokens") is not None:
        cleaned_u: dict[str, Any] = {}
        for k, v in raw_usage.items():
            if v is None:
                continue
            if k in ("prompt_tokens_details", "completion_tokens_details") and isinstance(v, Mapping):
                sub = {sk: sv for sk, sv in v.items() if sv is not None}
                cleaned_u[k] = sub
            else:
                cleaned_u[k] = v
        valid_usage = cleaned_u
    elif raw_usage is not None and not isinstance(raw_usage, Mapping):
        raise ValueError(f"meta.usage must be a mapping or None (got {raw_usage!r})")

    computed_cost = compute_savant_cost_usd(valid_usage) if valid_usage is not None else None
    if "cost_usd" in meta and meta["cost_usd"] is not None:
        sup_cost = meta["cost_usd"]
        if computed_cost is None or not isinstance(sup_cost, Mapping):
            raise ValueError(f"Legacy meta.cost_usd ({sup_cost!r}) contradicts usage ({valid_usage!r})")
        if set(sup_cost.keys()) != set(computed_cost.keys()) or any(
            isinstance(sup_cost[ck], bool)
            or not isinstance(sup_cost[ck], (int, float))
            or sup_cost[ck] != computed_cost[ck]
            for ck in computed_cost
        ):
            raise ValueError(f"Legacy meta.cost_usd ({sup_cost!r}) disagrees with computed cost ({computed_cost!r})")

    max_tok = meta.get("max_tokens")
    if max_tok is not None and (not is_strict_int(max_tok) or max_tok < 1):
        raise ValueError(f"meta.max_tokens must be >= 1 or None (got {max_tok!r})")

    def _opt_bool(key: str) -> bool | None:
        if key not in meta or meta[key] is None:
            return None
        if not isinstance(meta[key], bool):
            raise ValueError(f"meta.{key} must be a boolean or None (got {meta[key]!r})")
        return meta[key]

    def _opt_nonneg_int(key: str) -> int | None:
        if key not in meta or meta[key] is None:
            return None
        val = meta[key]
        if not is_strict_int(val) or val < 0:
            raise ValueError(f"meta.{key} must be a non-negative integer or None (got {val!r})")
        return val

    def _opt_nonneg_float(key: str) -> float | None:
        if key not in meta or meta[key] is None:
            return None
        val = meta[key]
        if isinstance(val, bool) or not isinstance(val, (int, float)) or not math.isfinite(val) or float(val) < 0.0:
            raise ValueError(f"meta.{key} must be a finite non-negative number or None (got {val!r})")
        return float(val)

    def _opt_str(key: str, *, non_empty: bool = False) -> str | None:
        if key not in meta or meta[key] is None:
            return None
        val = meta[key]
        if not isinstance(val, str):
            raise ValueError(f"meta.{key} must be a string or None (got {val!r})")
        if non_empty and not val:
            raise ValueError(f"meta.{key} must be non-empty when present")
        return val

    upgraded: dict[str, Any] = {
        "schema_version": 2,
        "model": model_raw.strip(),
        "effort": effort,
        "lens": _opt_str("lens", non_empty=True),
        "max_tokens": max_tok,
        "structured_output": _opt_bool("structured_output"),
        "prompt_cache_key": _opt_str("prompt_cache_key"),
        "corpus_sha256": resolved_csha,
        "prefix_sha256": _opt_str("prefix_sha256"),
        "prompt_bytes": _opt_nonneg_int("prompt_bytes"),
        "usage": valid_usage,
        "cost_usd": computed_cost,
        "seconds": _opt_nonneg_float("seconds"),
        "first_reasoning_s": _opt_nonneg_float("first_reasoning_s"),
        "first_text_s": _opt_nonneg_float("first_text_s"),
        "finish_reason": _opt_str("finish_reason"),
        "done_seen": _opt_bool("done_seen"),
        "events": _opt_nonneg_int("events"),
        "reasoning_chars": _opt_nonneg_int("reasoning_chars"),
        "retries": _opt_nonneg_int("retries"),
        "error": _opt_str("error"),
        "diagnosis": _opt_str("diagnosis"),
    }
    validate_run_meta_v2_invariants(upgraded)
    return upgraded


def validate_manifest_v2_invariants(manifest: Mapping[str, Any]) -> None:
    """Enforce strict Python integer types and cross-field ManifestV2 invariants beyond static JSON Schema."""
    if not isinstance(manifest, Mapping):
        raise ValueError("manifest must be a mapping")
    req_root = {
        "schema_version", "title", "breadcrumb_interval", "corpus_bytes", "corpus_sha256",
        "prefix_bytes", "prefix_sha256", "task_sha256", "est_tokens",
        "max_concurrent_runs_5m_pool", "plants", "sections",
    }
    if set(manifest.keys()) != req_root:
        raise ValueError(f"ManifestV2 key mismatch: diff={sorted(set(manifest.keys()) ^ req_root)}")
    sv = manifest.get("schema_version")
    if not is_strict_int(sv) or sv != 2:
        raise ValueError(f"manifest.schema_version must equal strict integer 2 (got {sv!r})")
    if not isinstance(manifest.get("title"), str):
        raise ValueError("manifest.title must be a string")
    p_bytes = manifest.get("prefix_bytes")
    c_bytes = manifest.get("corpus_bytes")
    if not (is_strict_int(p_bytes) and is_strict_int(c_bytes) and 1 <= p_bytes < c_bytes):
        raise ValueError(f"Require 1 <= prefix_bytes ({p_bytes}) < corpus_bytes ({c_bytes})")
    interval = manifest.get("breadcrumb_interval")
    if not is_strict_int(interval) or (interval != 0 and interval < 50):
        raise ValueError(f"breadcrumb_interval must be 0 or >= 50 (got {interval!r})")
    for hkey in ("corpus_sha256", "prefix_sha256", "task_sha256"):
        if not is_valid_nonplaceholder_sha256(manifest.get(hkey)):
            raise ValueError(f"Invalid or placeholder 64-hex {hkey}: {manifest.get(hkey)!r}")
    est = manifest.get("est_tokens")
    if not is_strict_int(est) or not (1 <= est <= SAVANT_WINDOW_TOKENS):
        raise ValueError(f"est_tokens ({est}) must be in 1..{SAVANT_WINDOW_TOKENS}")
    expected_workers = max_safe_concurrent_runs(est)
    pool_workers = manifest.get("max_concurrent_runs_5m_pool")
    if not is_strict_int(pool_workers) or pool_workers != expected_workers:
        raise ValueError(
            f"max_concurrent_runs_5m_pool ({pool_workers!r}) "
            f"!= max_safe_concurrent_runs({est}) ({expected_workers}) as strict int"
        )
    plants = manifest.get("plants")
    if not is_strict_int(plants) or plants < 0:
        raise ValueError(f"manifest.plants must be >= 0 (got {plants!r})")

    roles_map = section_roles_from_manifest(manifest)
    if not roles_map:
        raise ValueError("manifest.sections yielded empty section_roles")
    req_sec_keys = {"name", "role", "source", "commit", "files", "skipped_binary"}
    opt_sec_keys = {"url", "subdir"}
    req_file_keys = {"file", "repo_relpath", "lines", "sha256", "prefix_byte_start", "prefix_byte_end"}
    file_ids: set[str] = set()
    prev_end = 0
    for sec in manifest["sections"]:
        skeys = set(sec.keys())
        if not req_sec_keys.issubset(skeys) or not skeys.issubset(req_sec_keys | opt_sec_keys):
            raise ValueError(f"Section key mismatch on {sec.get('name')!r}: {sorted(skeys)}")
        sname = sec["name"]
        skipped = sec.get("skipped_binary")
        if not is_strict_int(skipped) or skipped < 0:
            raise ValueError(f"skipped_binary must be >= 0 on section {sname!r}")
        for opt_s in ("url", "subdir", "commit"):
            if sec.get(opt_s) is not None and not isinstance(sec.get(opt_s), str):
                raise ValueError(f"section.{opt_s} must be str or None on {sname!r}")
        if not isinstance(sec.get("source"), str):
            raise ValueError(f"section.source must be a string on {sname!r}")
        raw_files = sec.get("files")
        if not isinstance(raw_files, list):
            raise ValueError(f"section.files must be a list on {sname!r}")
        for f in raw_files:
            if not isinstance(f, Mapping) or set(f.keys()) != req_file_keys:
                raise ValueError(f"Invalid file entry keys in section {sname!r}: {f!r}")
            fid = f.get("file")
            if not isinstance(fid, str) or not fid.startswith(f"{sname}/") or len(fid) <= len(sname) + 1:
                raise ValueError(f"File {fid!r} must be prefixed with '{sname}/'")
            if fid in file_ids:
                raise ValueError(f"Duplicate file ID in manifest: {fid!r}")
            file_ids.add(fid)
            if not isinstance(f.get("repo_relpath"), str) or not f["repo_relpath"]:
                raise ValueError(f"Invalid repo_relpath on {fid!r}")
            fsha = f.get("sha256")
            if not is_valid_nonplaceholder_sha256(fsha):
                raise ValueError(f"Invalid or placeholder sha256 on {fid!r}: {fsha!r}")
            flines = f.get("lines")
            if not is_strict_int(flines) or flines < 0:
                raise ValueError(f"Invalid lines on {fid!r}: {flines!r}")
            b_start, b_end = f.get("prefix_byte_start"), f.get("prefix_byte_end")
            if not (is_strict_int(b_start) and is_strict_int(b_end)):
                raise ValueError(f"Byte offsets on {fid!r} must be strict integers")
            min_header_bytes = len(f"===== FILE: {fid} =====\n".encode("utf-8"))
            if b_end - b_start < min_header_bytes:
                raise ValueError(
                    f"File byte span [{b_start}, {b_end}) on {fid!r} is smaller than its header ({min_header_bytes}B)"
                )
            if not (prev_end <= b_start < b_end <= p_bytes):
                raise ValueError(
                    f"Invalid or overlapping file byte span [{b_start}, {b_end}) on {fid!r} "
                    f"(prev_end={prev_end}, prefix_bytes={p_bytes})"
                )
            prev_end = b_end


def validate_run_meta_v2_invariants(meta: Mapping[str, Any]) -> None:
    """Enforce strict Python integer types and cross-field RunMetaV2 invariants (`run-meta-v2.schema.json`)."""
    if not isinstance(meta, Mapping):
        raise ValueError("meta must be a mapping")
    req_keys = {
        "schema_version", "model", "effort", "max_tokens", "structured_output",
        "prompt_cache_key", "corpus_sha256", "prefix_sha256", "prompt_bytes",
        "usage", "cost_usd", "seconds", "first_reasoning_s", "first_text_s",
        "finish_reason", "done_seen", "events", "reasoning_chars", "retries", "error",
    }
    opt_keys = {"lens", "diagnosis"}
    mkeys = set(meta.keys())
    if not req_keys.issubset(mkeys) or not mkeys.issubset(req_keys | opt_keys):
        raise ValueError(
            f"RunMetaV2 key mismatch: missing={sorted(req_keys - mkeys)}, extra={sorted(mkeys - (req_keys | opt_keys))}"
        )
    sv = meta.get("schema_version")
    if not is_strict_int(sv) or sv != 2:
        raise ValueError(f"meta.schema_version must equal strict integer 2 (got {sv!r})")
    if not isinstance(meta.get("model"), str) or not meta["model"].strip():
        raise ValueError("meta.model must be a non-empty string")
    if meta.get("effort") not in EFFORTS:
        raise ValueError(f"meta.effort must be in {EFFORTS}")
    lens = meta.get("lens")
    if lens is not None and (not isinstance(lens, str) or not lens):
        raise ValueError("meta.lens must be a non-empty string or None")
    max_tok = meta.get("max_tokens")
    if max_tok is not None and (not is_strict_int(max_tok) or max_tok < 1):
        raise ValueError(f"meta.max_tokens must be >= 1 or None (got {max_tok!r})")
    for bfield in ("structured_output", "done_seen"):
        bval = meta.get(bfield)
        if bval is not None and not isinstance(bval, bool):
            raise ValueError(f"meta.{bfield} must be a boolean or None (got {bval!r})")
    for sfield in ("finish_reason", "error", "diagnosis"):
        sval = meta.get(sfield)
        if sval is not None and not isinstance(sval, str):
            raise ValueError(f"meta.{sfield} must be a string or None (got {sval!r})")
    pck = meta.get("prompt_cache_key")
    if pck is not None and (not isinstance(pck, str) or not PROMPT_CACHE_KEY_RE.fullmatch(pck)):
        raise ValueError(f"Invalid prompt_cache_key: {pck!r}")
    if not is_valid_nonplaceholder_sha256(meta.get("corpus_sha256")):
        raise ValueError("Invalid or placeholder meta.corpus_sha256")
    psha = meta.get("prefix_sha256")
    if psha is not None:
        if not is_valid_nonplaceholder_sha256(psha):
            raise ValueError("Invalid or placeholder meta.prefix_sha256")
        if pck is not None and pck != make_prompt_cache_key(psha):
            raise ValueError("prompt_cache_key does not match prefix_sha256")
    for int_field in ("prompt_bytes", "events", "reasoning_chars", "retries"):
        ival = meta.get(int_field)
        if ival is not None and (not is_strict_int(ival) or ival < 0):
            raise ValueError(f"meta.{int_field} must be a non-negative integer or None (got {ival!r})")
    if meta["retries"] is not None and meta["retries"] > SAVANT_MAX_RETRIES:
        raise ValueError(f"meta.retries ({meta['retries']}) exceeds SAVANT_MAX_RETRIES ({SAVANT_MAX_RETRIES})")
    for tfield in ("seconds", "first_reasoning_s", "first_text_s"):
        tval = meta.get(tfield)
        if tval is not None:
            if isinstance(tval, bool) or not isinstance(tval, (int, float)) or not math.isfinite(tval) or tval < 0:
                raise ValueError(f"meta.{tfield} must be finite and >= 0 or None")
    usage = meta.get("usage")
    cost = meta.get("cost_usd")
    if usage is not None:
        if not isinstance(usage, Mapping) or "prompt_tokens" not in usage or usage["prompt_tokens"] is None:
            raise ValueError("Non-null meta.usage must be an object containing integer 'prompt_tokens'")
        expected_cost = compute_savant_cost_usd(usage)
        if expected_cost is None or not isinstance(cost, Mapping) or set(cost.keys()) != set(expected_cost.keys()):
            raise ValueError(f"meta.cost_usd ({cost}) != compute_savant_cost_usd(usage) ({expected_cost})")
        for ck, exp_cv in expected_cost.items():
            cv = cost[ck]
            if isinstance(cv, bool) or not isinstance(cv, (int, float)) or not math.isfinite(cv) or cv != exp_cv:
                raise ValueError(f"meta.cost_usd[{ck!r}] ({cv!r}) != expected {exp_cv!r}")
    elif cost is not None:
        raise ValueError("meta.cost_usd must be None when meta.usage is None")


def validate_checked_finding_v2_invariants(
    row: Mapping[str, Any],
    *,
    section_roles: Mapping[str, str],
    corpus_lines: Mapping[str, Sequence[str]] | None = None,
) -> None:
    """Enforce bidirectional CheckedFindingV2 / MergedFindingV2 / MalformedFindingV2 invariants.

    `section_roles` (`{section_name: role}`) is REQUIRED so no caller can omit role validation.
    Enforces `is_strict_int` on every integer field (including `cited_in`, `relocated_in`, `verified_in`),
    complete 25-field representative-member equality (including `snap_triage`), non-null target consistency
    across all multi-member clusters (`len(members) >= 2`, keeping unresolved-target or line-less failed
    rows as singletons `len(members) == 1`), and — when `corpus_lines` is provided — full file-resolution
    re-execution (`resolve_corpus_file`), citation & actual-span EOF bounds (`1 <= line <= len(lines)`),
    quote occurrence, unique-occurrence relocation (`len(hits) == 1`), and `how`-tag provenance.
    """
    if not isinstance(row, Mapping):
        raise ValueError("row must be a mapping")
    validate_section_roles_map(section_roles)

    malformed_keys = {"n", "raw", "cited", "verdict", "verified_quote", "problem", "problems"}
    single_keys = {
        "n", "target_file", "target_line", "target_quote",
        "authority_file", "authority_line", "authority_quote",
        "what", "confidence",
        "target_check", "target_line_actual", "target_line_end_actual", "target_file_resolved", "target_how",
        "authority_check", "authority_line_actual", "authority_line_end_actual", "authority_file_resolved", "authority_how",
        "cited", "verdict", "verified_quote", "distance_bytes", "distance_tokens", "problems", "snap_triage",
    }
    merged_keys = single_keys | {"file", "runs", "cited_in", "relocated_in", "verified_in", "distinct_claims", "members"}

    rkeys = set(row.keys())
    if "problem" in row and "raw" in row:
        if rkeys != malformed_keys:
            raise ValueError(f"Malformed row has unexpected/missing keys: {sorted(rkeys ^ malformed_keys)}")
        if not is_strict_int(row["n"]) or row["n"] < 1:
            raise ValueError("Malformed row 'n' must be an integer >= 1")
        if isinstance(row["raw"], Mapping):
            raise ValueError("Malformed row 'raw' must not be an object")
        if row.get("cited") is not False or row.get("verdict") != "failed" or row.get("verified_quote") is not False:
            raise ValueError("Malformed fallback row must have cited=False, verdict='failed', verified_quote=False")
        prob = row.get("problem")
        probs = row.get("problems")
        if not isinstance(prob, str) or not prob.strip():
            raise ValueError("Malformed fallback row 'problem' must be a non-empty string")
        if not isinstance(probs, list) or not probs or any(not isinstance(p, str) or not p.strip() for p in probs):
            raise ValueError("Malformed fallback row 'problems' must be a non-empty list of strings")
        return

    is_merged = "members" in row or "runs" in row
    expected_keys = merged_keys if is_merged else single_keys
    if rkeys != expected_keys:
        raise ValueError(f"Checked row key mismatch ({len(rkeys)} vs {len(expected_keys)}): diff={sorted(rkeys ^ expected_keys)}")

    if not is_strict_int(row["n"]) or row["n"] < 1:
        raise ValueError("n must be an integer >= 1")
    for sfield in ("target_file", "target_quote", "authority_file", "authority_quote", "what"):
        if not isinstance(row.get(sfield), str):
            raise ValueError(f"{sfield} must be a string")
    if row.get("confidence") not in CONFIDENCES:
        raise ValueError(f"Invalid confidence: {row.get('confidence')!r}")

    verdict = row.get("verdict")
    cited = row.get("cited")
    vquote = row.get("verified_quote")
    problems = row.get("problems")
    if verdict not in VERDICTS:
        raise ValueError(f"Invalid verdict: {verdict!r}")
    if not isinstance(cited, bool) or not isinstance(vquote, bool) or not isinstance(problems, list):
        raise ValueError("cited, verified_quote must be bool and problems must be list")
    if any(not isinstance(p, str) or not p.strip() for p in problems):
        raise ValueError("Every entry in problems must be a non-empty string")

    t_chk, a_chk = row.get("target_check"), row.get("authority_check")
    if t_chk not in CHECK_STATUSES or a_chk not in CHECK_STATUSES:
        raise ValueError(f"Invalid check statuses: {t_chk!r}, {a_chk!r}")

    role_violation_present = False
    for side, req_role in (("target", "target"), ("authority", "authority")):
        chk = row[f"{side}_check"]
        how_val = row.get(f"{side}_how")
        if not isinstance(how_val, str) or not HOW_STRING_RE.fullmatch(how_val):
            raise ValueError(f"Invalid or non-canonical {side}_how tag string: {how_val!r}")
        how_set = set(how_val.split(", ")) if how_val else set()

        cl = row.get(f"{side}_line")
        if cl is not None and (not is_strict_int(cl) or cl < 1):
            raise ValueError(f"{side}_line must be >= 1 or None (got {cl!r})")

        raw_fn = row[f"{side}_file"]
        q_norm_len = len(normalize_quote(strip_echoed_line_prefix(row[f"{side}_quote"]), "loose"))
        if "file by quote" in how_set and q_norm_len < MIN_QUOTE_NORM_CHARS:
            raise ValueError(f"{side}_how cannot include 'file by quote' when normalized quote length L={q_norm_len} < 12")

        f_res = row.get(f"{side}_file_resolved")
        s_act = row.get(f"{side}_line_actual")
        e_act = row.get(f"{side}_line_end_actual")

        if chk in ("no such file", "ambiguous file"):
            if f_res is not None or s_act is not None or e_act is not None or how_val != "":
                raise ValueError(f"{side}_check={chk!r} requires null file_resolved/line_actuals and empty how")
            if corpus_lines is not None:
                verify_side_against_corpus_lines(
                    side, chk, cl, row[f"{side}_quote"], s_act, e_act, f_res, how_val, corpus_lines, raw_file=raw_fn
                )
            continue

        if not isinstance(f_res, str) or "/" not in f_res:
            raise ValueError(f"{side}_file_resolved must be 'SECTION/relpath' when {side}_check={chk!r} (got {f_res!r})")
        f_sec, f_rel = f_res.split("/", 1)
        if not f_sec or not f_rel or f_sec not in section_roles:
            raise ValueError(f"{side}_file_resolved section {f_sec!r} not present in section_roles")
        if section_roles[f_sec] != req_role:
            role_violation_present = True

        # Static raw_file <-> resolved_file consistency (applies even when corpus_lines is None)
        clean_raw_fn = raw_fn.strip().replace("\\", "/")
        while clean_raw_fn.startswith("./"):
            clean_raw_fn = clean_raw_fn[2:]
        clean_raw_fn = clean_raw_fn.strip("/")
        if clean_raw_fn == f_res and "file by quote" in how_set:
            raise ValueError(
                f"{side}_how cannot carry 'file by quote' when {side}_file ({raw_fn!r}) already equals {f_res!r}"
            )
        if "file by quote" not in how_set:
            if not clean_raw_fn or not (
                f_res.lower() == clean_raw_fn.lower() or f_res.lower().endswith("/" + clean_raw_fn.lower())
            ):
                raise ValueError(
                    f"{side}_file ({raw_fn!r}) does not match resolved {f_res!r} without 'file by quote'"
                )

        if chk in ("not found", "too short", "bad line"):
            if s_act is not None or e_act is not None:
                raise ValueError(f"{side}_check={chk!r} requires null {side}_line_actual and {side}_line_end_actual")
            if "short-exact" in how_set:
                raise ValueError(f"{side}_how cannot include 'short-exact' when {side}_check={chk!r}")
            if chk == "not found":
                if q_norm_len < EXACT_SHORT_LINE_FLOOR:
                    raise ValueError(f"{side}_check='not found' impossible for L={q_norm_len} < 8 (must be 'too short')")
                if "file by quote" in how_set:
                    raise ValueError(f"{side}_check='not found' contradicts 'file by quote'")
            elif chk == "too short":
                if q_norm_len >= MIN_QUOTE_NORM_CHARS:
                    raise ValueError(f"{side}_check='too short' impossible for L={q_norm_len} >= 12")
                if q_norm_len >= EXACT_SHORT_LINE_FLOOR and cl is None:
                    raise ValueError(
                        f"{side}_check='too short' with L={q_norm_len} (8..11) and null line must be 'bad line' or 'not found'"
                    )
            elif chk == "bad line":
                if cl is not None:
                    raise ValueError(f"{side}_check='bad line' requires {side}_line to be None (got {cl!r})")
                if q_norm_len < EXACT_SHORT_LINE_FLOOR:
                    raise ValueError(f"{side}_check='bad line' impossible for L={q_norm_len} < 8 (must be 'too short')")
            if corpus_lines is not None:
                verify_side_against_corpus_lines(
                    side, chk, cl, row[f"{side}_quote"], s_act, e_act, f_res, how_val, corpus_lines, raw_file=raw_fn
                )
            continue

        # Matched statuses: exact, near, relocated, far_ambiguous
        if not is_strict_int(s_act) or s_act < 1 or not is_strict_int(e_act) or e_act < s_act:
            raise ValueError(
                f"{side}_check={chk!r} requires integers 1 <= {side}_line_actual ({s_act}) <= {side}_line_end_actual ({e_act})"
            )

        if chk == "exact":
            if cl is None:
                raise ValueError(f"{side}_check='exact' requires non-null {side}_line")
            off = line_offset(cl, s_act, e_act)
            if q_norm_len < EXACT_SHORT_LINE_FLOOR:
                raise ValueError(f"{side}_check='exact' impossible for normalized quote length L={q_norm_len} < 8")
            if q_norm_len < MIN_QUOTE_NORM_CHARS:
                if off > SHORT_QUOTE_LINE_TOLERANCE:
                    raise ValueError(
                        f"Short quote (L={q_norm_len}) on {side} cannot be 'exact' at offset {off} > {SHORT_QUOTE_LINE_TOLERANCE}"
                    )
                if "short-exact" not in how_set:
                    raise ValueError(
                        f"Short quote (L={q_norm_len}) with {side}_check='exact' must carry 'short-exact' in {side}_how"
                    )
            else:
                if off > EXACT_LINE_TOLERANCE:
                    raise ValueError(f"{side}_check='exact' impossible at offset {off} > {EXACT_LINE_TOLERANCE}")
                if "short-exact" in how_set:
                    raise ValueError(f"{side}_how cannot carry 'short-exact' when L={q_norm_len} >= 12")
        elif chk == "near":
            if cl is None:
                raise ValueError(f"{side}_check='near' requires non-null {side}_line")
            if q_norm_len < MIN_QUOTE_NORM_CHARS or "short-exact" in how_set:
                raise ValueError(f"{side}_check='near' requires L >= 12 (got {q_norm_len}) and no 'short-exact'")
            off = line_offset(cl, s_act, e_act)
            if not (EXACT_LINE_TOLERANCE < off <= NEAR_LINE_TOLERANCE):
                raise ValueError(f"{side}_check='near' requires offset in 4..50 (got {off})")
        elif chk == "relocated":
            if q_norm_len < RELOCATED_MIN_QUOTE_CHARS or "short-exact" in how_set:
                raise ValueError(f"{side}_check='relocated' requires L >= 20 (got {q_norm_len}) and no 'short-exact'")
            if cl is not None and line_offset(cl, s_act, e_act) <= NEAR_LINE_TOLERANCE:
                raise ValueError(
                    f"{side}_check='relocated' impossible when cited line {cl} is within <= 50 lines of [{s_act}, {e_act}]"
                )
        elif chk == "far_ambiguous":
            if cl is None:
                raise ValueError(f"{side}_check='far_ambiguous' requires non-null {side}_line")
            if q_norm_len < MIN_QUOTE_NORM_CHARS or "short-exact" in how_set:
                raise ValueError(f"{side}_check='far_ambiguous' requires L >= 12 (got {q_norm_len}) and no 'short-exact'")
            if line_offset(cl, s_act, e_act) <= NEAR_LINE_TOLERANCE:
                raise ValueError(
                    f"{side}_check='far_ambiguous' requires offset > 50 (got {line_offset(cl, s_act, e_act)})"
                )

        if corpus_lines is not None:
            verify_side_against_corpus_lines(
                side, chk, cl, row[f"{side}_quote"], s_act, e_act, f_res, how_val, corpus_lines, raw_file=raw_fn
            )

    # Bidirectional Verdict Truth Table (forward AND reverse implications)
    expected_verdict = compute_expected_verdict(
        t_chk,
        a_chk,
        row.get("target_file_resolved"),
        row.get("authority_file_resolved"),
        section_roles,
    )
    if verdict != expected_verdict:
        raise ValueError(
            f"Verdict truth-table violation: row has verdict={verdict!r} for checks=({t_chk!r}, {a_chk!r}) "
            f"and files=({row.get('target_file_resolved')!r}, {row.get('authority_file_resolved')!r}), "
            f"expected {expected_verdict!r}"
        )

    snap = row.get("snap_triage")
    if snap is not None:
        if not isinstance(snap, Mapping):
            raise ValueError("snap_triage must be a mapping or None")
        req_snap = {"model", "genuine_prob", "classification", "classification_confidence", "severity_score"}
        if set(snap.keys()) != req_snap:
            raise ValueError(f"snap_triage key mismatch: {sorted(set(snap.keys()) ^ req_snap)}")
        if not isinstance(snap["model"], str) or not snap["model"].strip():
            raise ValueError("snap_triage.model must be non-empty")
        if snap["classification"] not in SNAP_CLASSIFICATIONS:
            raise ValueError(f"Invalid snap_triage.classification: {snap['classification']!r}")
        for pfield, lo_b, hi_b in (
            ("genuine_prob", 0.0, 1.0),
            ("classification_confidence", 0.0, 1.0),
            ("severity_score", 1.0, 5.0),
        ):
            pval = snap[pfield]
            if isinstance(pval, bool) or not isinstance(pval, (int, float)) or not (lo_b <= float(pval) <= hi_b):
                raise ValueError(f"snap_triage.{pfield} out of bounds [{lo_b}, {hi_b}]: {pval!r}")

    if verdict == "cited":
        if cited is not True or vquote is not True or len(problems) != 0:
            raise ValueError("verdict='cited' requires cited=True, verified_quote=True, problems=[]")
    elif verdict == "relocated":
        if cited is not False or vquote is not True or len(problems) == 0:
            raise ValueError("verdict='relocated' requires cited=False, verified_quote=True, non-empty problems")
    else:
        if cited is not False or vquote is not False or len(problems) == 0:
            raise ValueError("verdict='failed' requires cited=False, verified_quote=False, non-empty problems")
        if row.get("distance_bytes") is not None or row.get("distance_tokens") is not None:
            raise ValueError("verdict='failed' requires distance_bytes=None and distance_tokens=None")
        if snap is not None:
            raise ValueError("verdict='failed' rows cannot carry non-null snap_triage")
        if role_violation_present or (
            t_chk in ("exact", "near", "relocated") and a_chk in ("exact", "near", "relocated")
        ):
            if not any(("section" in p.lower() or "role" in p.lower()) for p in problems):
                raise ValueError(
                    "Row with a resolved section/role violation must record a section/role diagnostic in problems"
                )

    if verdict in ("cited", "relocated"):
        t_fres_v = row.get("target_file_resolved")
        a_fres_v = row.get("authority_file_resolved")
        if t_fres_v == a_fres_v:
            raise ValueError("Verified row target_file_resolved and authority_file_resolved must be distinct files")
        db = row.get("distance_bytes")
        dt = row.get("distance_tokens")
        if not is_strict_int(db) or db < 1:
            raise ValueError(f"verdict={verdict!r} requires integer distance_bytes >= 1 (got {db!r})")
        if not is_strict_int(dt) or dt < 0:
            raise ValueError(f"verdict={verdict!r} requires integer distance_tokens >= 0 (got {dt!r})")
        if isinstance(t_fres_v, str) and isinstance(a_fres_v, str):
            t_sa = int(row["target_line_actual"])
            t_ea = int(row["target_line_end_actual"])
            a_sa = int(row["authority_line_actual"])
            a_ea = int(row["authority_line_end_actual"])
            t_hdr_min = len(f"===== FILE: {t_fres_v} =====\n".encode("utf-8"))
            a_hdr_min = len(f"===== FILE: {a_fres_v} =====\n".encode("utf-8"))
            if corpus_lines is not None and t_fres_v in corpus_lines and a_fres_v in corpus_lines:
                t_lns_v = corpus_lines[t_fres_v]
                a_lns_v = corpus_lines[a_fres_v]
                t_pre_min = sum(
                    len(f"{i_1}: {t_lns_v[i_1 - 1]}\n".encode("utf-8")) if t_lns_v[i_1 - 1] else len(f"{i_1}:\n".encode("utf-8"))
                    for i_1 in range(1, t_sa)
                )
                t_tail_min = sum(
                    len(f"{i_1}: {t_lns_v[i_1 - 1]}\n".encode("utf-8")) if t_lns_v[i_1 - 1] else len(f"{i_1}:\n".encode("utf-8"))
                    for i_1 in range(t_sa, len(t_lns_v) + 1)
                )
                a_pre_min = sum(
                    len(f"{i_1}: {a_lns_v[i_1 - 1]}\n".encode("utf-8")) if a_lns_v[i_1 - 1] else len(f"{i_1}:\n".encode("utf-8"))
                    for i_1 in range(1, a_sa)
                )
                a_tail_min = sum(
                    len(f"{i_1}: {a_lns_v[i_1 - 1]}\n".encode("utf-8")) if a_lns_v[i_1 - 1] else len(f"{i_1}:\n".encode("utf-8"))
                    for i_1 in range(a_sa, len(a_lns_v) + 1)
                )
            else:
                t_pre_min = sum(len(f"{i_1}:\n".encode("utf-8")) for i_1 in range(1, t_sa))
                t_tail_min = sum(len(f"{i_1}:\n".encode("utf-8")) for i_1 in range(t_sa, t_ea + 1))
                a_pre_min = sum(len(f"{i_1}:\n".encode("utf-8")) for i_1 in range(1, a_sa))
                a_tail_min = sum(len(f"{i_1}:\n".encode("utf-8")) for i_1 in range(a_sa, a_ea + 1))
            min_sep_v2 = min(t_tail_min + a_hdr_min + a_pre_min, a_tail_min + t_hdr_min + t_pre_min)
            if db < min_sep_v2:
                raise ValueError(
                    f"distance_bytes ({db}) is smaller than physical minimum inter-file separation ({min_sep_v2})"
                )

    if is_merged:
        members = row.get("members")
        runs = row.get("runs")
        claims = row.get("distinct_claims")
        if not isinstance(members, list) or not members or not isinstance(runs, list) or len(runs) != len(members):
            raise ValueError("Merged row requires non-empty 'members' and matching-length 'runs'")
        if any(not isinstance(r, str) or not r.strip() for r in runs):
            raise ValueError("Merged row 'runs' must contain non-empty run labels")
        if len(set(runs)) != len(runs):
            raise ValueError(f"Merged row 'runs' contains duplicate run votes: {runs!r}")
        for m in members:
            if not isinstance(m, Mapping) or "members" in m or "runs" in m:
                raise ValueError("Nested merged rows or non-mapping items inside 'members' are forbidden")
            validate_checked_finding_v2_invariants(m, section_roles=section_roles, corpus_lines=corpus_lines)

        for count_field in ("cited_in", "relocated_in", "verified_in"):
            cval = row.get(count_field)
            if not is_strict_int(cval) or cval < 0:
                raise ValueError(f"Merged row {count_field} must be a non-negative strict integer (got {cval!r})")

        exp_cited = sum(1 for m in members if m["verdict"] == "cited")
        exp_reloc = sum(1 for m in members if m["verdict"] == "relocated")
        if (
            row["cited_in"] != exp_cited
            or row["relocated_in"] != exp_reloc
            or row["verified_in"] != exp_cited + exp_reloc
        ):
            raise ValueError("Merged row cited_in / relocated_in / verified_in counts disagree with members")

        cluster_verdict: Verdict = "cited" if exp_cited > 0 else ("relocated" if exp_reloc > 0 else "failed")
        if verdict != cluster_verdict:
            raise ValueError(f"Merged row verdict {verdict!r} disagrees with member verdicts ({cluster_verdict!r})")
        if row.get("file") != row.get("target_file_resolved"):
            raise ValueError(
                f"Merged row 'file' ({row.get('file')!r}) must equal 'target_file_resolved' ({row.get('target_file_resolved')!r})"
            )

        # Representative consistency MUST cover all 25 non-`n` single-run fields (including snap_triage)!
        rep_fields = (
            "target_file", "target_line", "target_quote",
            "authority_file", "authority_line", "authority_quote",
            "what", "confidence",
            "target_check", "target_line_actual", "target_line_end_actual", "target_file_resolved", "target_how",
            "authority_check", "authority_line_actual", "authority_line_end_actual", "authority_file_resolved", "authority_how",
            "verdict", "cited", "verified_quote", "distance_bytes", "distance_tokens", "problems", "snap_triage",
        )
        if not any(all(m.get(k) == row.get(k) for k in rep_fields) for m in members if m["verdict"] == cluster_verdict):
            raise ValueError(
                "Merged row representative fields (including what, confidence, distances, problems, snap_triage) "
                "do not match any cluster-verdict member"
            )

        # Target-file & target-line consistency across ALL members:
        # Unresolved-target (`target_file_resolved is None`) or line-less (`tline is None`) failed findings
        # cannot prove same-location clustering and MUST remain singleton clusters (`len(members) == 1`).
        cluster_tfile = row.get("target_file_resolved")
        cluster_tline = (
            row.get("target_line_actual") if row.get("target_line_actual") is not None else row.get("target_line")
        )
        if len(members) >= 2:
            if cluster_tfile is None or cluster_tline is None:
                raise ValueError(
                    "Multi-member merged cluster representative must have non-null target_file_resolved and target line "
                    "(unresolved or line-less failed rows must remain singleton clusters)"
                )
            for m in members:
                m_tfile = m.get("target_file_resolved")
                if m_tfile is None or m_tfile != cluster_tfile:
                    raise ValueError(
                        f"Merged cluster member target_file_resolved {m_tfile!r} disagrees with cluster {cluster_tfile!r}"
                    )
                m_tline = (
                    m.get("target_line_actual") if m.get("target_line_actual") is not None else m.get("target_line")
                )
                if m_tline is None:
                    raise ValueError("Multi-member merged cluster cannot include a member without a target line")
                if abs(m_tline - cluster_tline) > MERGE_TARGET_LINE_TOLERANCE:
                    raise ValueError(
                        f"Merged cluster member target line {m_tline} exceeds +-{MERGE_TARGET_LINE_TOLERANCE} "
                        f"proximity from representative target line {cluster_tline}"
                    )

        expected_claims: list[str] = []
        for m in members:
            w = m["what"].strip()
            if w and w not in expected_claims:
                expected_claims.append(w)
        if not expected_claims and row["what"].strip():
            expected_claims = [row["what"].strip()]
        if (
            not isinstance(claims, list)
            or not claims
            or any(not isinstance(c, str) or not c.strip() for c in claims)
            or len(set(claims)) != len(claims)
        ):
            raise ValueError("Merged row 'distinct_claims' must be a non-empty list of unique non-empty strings")
        if claims != expected_claims:
            raise ValueError(
                f"Merged row 'distinct_claims' ({claims!r}) lost or altered member claims (expected {expected_claims!r})"
            )
