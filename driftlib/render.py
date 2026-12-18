"""driftlib/render.py - Markdown and standalone HTML reports for one driftread run directory.

Track E (Duet). Public entry points:

  render_markdown_report(run_dir, *, run_dirs=None, out_path=None) -> str   writes DIR/report.md
  render_html_report(run_dir, *, run_dirs=None, out_path=None) -> str       writes DIR/report.html
  build_markdown_report(run_dir, *, run_dirs=None) -> str                   returns the Markdown text
  build_html_report(run_dir, *, run_dirs=None) -> str                       returns the HTML text
  html_command(run_dir) -> int                                              0 ok, 1 on any input error

Error convention (for the CLI dispatcher): the functions RAISE and never call sys.exit.
A missing `findings.json` raises FileNotFoundError; unreadable or wrongly shaped input raises
RenderError (a ValueError). Catching (OSError, ValueError) and returning 1 honours the
`html DIR` exit-code contract; `html_command` does exactly that.

Rules this module holds itself to:

- Rows, manifests and run telemetry are read through the frozen helpers in `driftlib.contracts`
  (`upgrade_v1_*`, `validate_checked_finding_v2_invariants`, `section_roles_from_manifest`,
  `index_corpus_*`, `estimate_token_distance`). Nothing is re-derived here.
- The word VERIFIED is printed only for a row that passed the frozen contract check in this render.
- `distance_bytes` is shown as exact. `distance_tokens`, and every position on the span map, is
  labelled as an estimate (doc 01, section 5.4).
- The corpus and the model output are hostile input. Every such string goes through `html.escape`,
  loses control, surrogate and bidi-override characters, and never lands in a URL attribute.
- report.html is one file with no script and no external reference of any kind.

SARIF and GitHub annotations (`render_sarif`, `emit_github_annotations`) are Team Duet's,
appended as section 8 at the end of this file (T-0003).
"""
from __future__ import annotations

import dataclasses
import hashlib
import html
import json
import os
import re
import sys
from typing import Any, Mapping, Sequence

from .contracts import (
    SAVANT_WINDOW_TOKENS,
    SNAP_CLASSIFICATIONS,
    VERDICTS,
    estimate_token_distance,
    index_corpus_file_lines,
    index_corpus_line_byte_offsets,
    is_strict_int,
    is_valid_nonplaceholder_sha256,
    section_roles_from_manifest,
    upgrade_v1_finding_row,
    upgrade_v1_manifest,
    upgrade_v1_run_meta,
    validate_checked_finding_v2_invariants,
)

__all__ = [
    "CONTEXT_RADIUS",
    "RenderError",
    "build_html_report",
    "build_markdown_report",
    "html_command",
    "render_html_report",
    "render_markdown_report",
]

CONTEXT_RADIUS = 5
REPORT_HTML_NAME = "report.html"
REPORT_MD_NAME = "report.md"

_MAX_CONTEXT_LINE_CHARS = 400
_MAX_HIT_LINES_SHOWN = 20
_MAX_ARC_LABELS = 8
_END_MARKER = "##### END #####\n"
_MATCHED_STATUSES = ("exact", "near", "relocated")
_SIDES = ("target", "authority")
_ROW_ERRORS = (ValueError, TypeError, KeyError, IndexError, AttributeError)

# Control characters (tab and newline stay), lone surrogates and bidi override/isolate characters.
_UNSAFE_CHARS_RE = re.compile(
    "[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\ud800-\udfff\u202a-\u202e\u2066-\u2069]"
)

_MD_SPECIALS_RE = re.compile(r"([\\`*\[\]|])")

_STATUS_REASONS = {
    "not found": "quote not found",
    "too short": "quote too short to verify",
    "no such file": "file not in the corpus",
    "ambiguous file": "file name is ambiguous",
    "bad line": "no usable line citation",
    "far_ambiguous": "quote is far from the cited line and not unique",
}


class RenderError(ValueError):
    """An input file exists but cannot be rendered (bad JSON, wrong root type, unreadable text)."""


# ---------------------------------------------------------------------------
# 1. Small text helpers
# ---------------------------------------------------------------------------

def _text(value: Any) -> str:
    """Turn any JSON value into display text without trusting its type."""
    if value is None:
        return ""
    if isinstance(value, str):
        raw = value
    else:
        try:
            raw = json.dumps(value, ensure_ascii=False, sort_keys=True)
        except (TypeError, ValueError):
            raw = repr(value)
    return _UNSAFE_CHARS_RE.sub("\ufffd", raw)


def _e(value: Any) -> str:
    """Escape for HTML body text. `://` is split by <wbr> so no absolute URL ever appears in the file."""
    return html.escape(_text(value), quote=True).replace("://", ":<wbr>//")


def _ea(value: Any) -> str:
    """Escape for attribute values and SVG text (XML-safe: no <wbr>, a zero-width space instead)."""
    return html.escape(_text(value), quote=True).replace("://", ":&#8203;//")


def _int_or_none(value: Any) -> int | None:
    return value if is_strict_int(value) else None


def _fmt_int(value: Any) -> str:
    return f"{value:,}" if is_strict_int(value) else "unknown"


def _approx_tokens(tokens: int) -> str:
    """Short form of an estimated token count, always carrying the tilde."""
    if tokens >= 1_000_000:
        return f"~{tokens / 1_000_000:.2f}M"
    if tokens >= 10_000:
        return f"~{tokens / 1_000:.0f}K"
    return f"~{tokens:,}"


def _fmt_usd(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "unknown"
    return f"${value:,.4f}"


def _fmt_seconds(value: Any) -> str:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return "unknown"
    return f"{value:,.1f} s"


def _one_line(value: Any) -> str:
    return " ".join(_text(value).split())


def _shorten(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "\u2026"


# ---------------------------------------------------------------------------
# 2. Loading a run directory through the frozen contract helpers
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class _Row:
    position: int               # 1-based place in findings.json; used for anchors
    kind: str                   # "single" | "merged" | "malformed" | "unreadable"
    state: str                  # "validated" | "recorded" | "invalid" | "legacy"
    data: dict[str, Any]
    note: str | None = None     # why the row is not "validated", or that it was upgraded from v1
    upgraded: bool = False


@dataclasses.dataclass
class _RunMeta:
    label: str
    meta: dict[str, Any] | None
    state: str                  # "ok" | "invalid" | "missing"
    note: str | None = None


@dataclasses.dataclass
class _Inputs:
    run_dir: str
    rows: list[_Row]
    merged: bool
    manifest: dict[str, Any] | None
    manifest_state: str         # "v2" | "upgraded" | "legacy" | "invalid" | "missing"
    section_roles: dict[str, str] | None
    metas: list[_RunMeta]
    corpus_lines: dict[str, list[str]] | None
    line_offsets: dict[str, list[int]] | None
    warnings: list[str]


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as handle:
        return handle.read()


def _read_json(path: str) -> Any:
    try:
        return json.loads(_read_bytes(path).decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise RenderError(f"{path}: not valid UTF-8 JSON ({exc})") from exc


def _load_corpus_texts(dir_path: str) -> tuple[str, str] | None:
    """Return (prefix_text, task_text) from a v2 split corpus, or from a v1 `corpus.md` split at END."""
    prefix_path = os.path.join(dir_path, "corpus.prefix.md")
    task_path = os.path.join(dir_path, "corpus.task.md")
    combined_path = os.path.join(dir_path, "corpus.md")
    try:
        if os.path.isfile(prefix_path) and os.path.isfile(task_path):
            return _read_bytes(prefix_path).decode("utf-8"), _read_bytes(task_path).decode("utf-8")
        if os.path.isfile(combined_path):
            combined = _read_bytes(combined_path).decode("utf-8")
            cut = combined.find("\n" + _END_MARKER)
            if cut < 0:
                return None
            split_at = cut + 1 + len(_END_MARKER)
            prefix_text, rest = combined[:split_at], combined[split_at:]
            if rest.startswith("\n") and len(rest) > 1:
                return prefix_text, rest[1:]
    except (OSError, UnicodeDecodeError):
        return None
    return None


def _corpus_matches_manifest(texts: tuple[str, str], manifest: Mapping[str, Any] | None) -> bool:
    """Only use corpus text whose digest the manifest vouches for; a stale corpus would show wrong lines."""
    if manifest is None:
        return False
    prefix_raw = texts[0].encode("utf-8")
    recorded_prefix = manifest.get("prefix_sha256")
    if isinstance(recorded_prefix, str):
        return hashlib.sha256(prefix_raw).hexdigest() == recorded_prefix
    recorded_corpus = manifest.get("corpus_sha256")
    if isinstance(recorded_corpus, str):
        combined_raw = prefix_raw + b"\n" + texts[1].encode("utf-8")
        return hashlib.sha256(combined_raw).hexdigest() == recorded_corpus
    return False


def _run_labels(rows: Sequence[Any]) -> list[str]:
    labels: list[str] = []
    for row in rows:
        runs = row.get("runs") if isinstance(row, dict) else None
        if isinstance(runs, list):
            for label in runs:
                if isinstance(label, str) and label and label not in labels:
                    labels.append(label)
    return labels


def _label_run_dirs(run_dirs: Mapping[str, Any] | Sequence[Any]) -> list[tuple[str, str]]:
    if isinstance(run_dirs, Mapping):
        return [(str(label), os.fspath(path)) for label, path in run_dirs.items()]
    paths = [os.fspath(path) for path in run_dirs]
    bases = [os.path.basename(os.path.normpath(path)) for path in paths]
    out: list[tuple[str, str]] = []
    for path, base in zip(paths, bases):
        label = base
        if bases.count(base) > 1:
            parent = os.path.basename(os.path.dirname(os.path.normpath(path)))
            label = f"{parent}/{base}" if parent else base
        out.append((label, path))
    return out


def _sibling_run_dirs(run_dir: str, labels: Sequence[str]) -> list[tuple[str, str]]:
    """Find merged input runs next to a merged directory by their recorded labels. Never leaves the parent."""
    parent = os.path.dirname(os.path.abspath(run_dir))
    found: list[tuple[str, str]] = []
    for label in labels:
        parts = label.replace("\\", "/").split("/")
        if os.path.isabs(label) or any(part in ("", ".", "..") for part in parts):
            continue
        candidate = os.path.join(parent, *parts)
        if os.path.isdir(candidate):
            found.append((label, candidate))
    return found


def _load_meta(label: str, dir_path: str, corpus_sha256: str | None) -> _RunMeta:
    meta_path = os.path.join(dir_path, "out", "meta.json")
    if not os.path.isfile(meta_path):
        return _RunMeta(label, None, "missing", "no out/meta.json")
    try:
        raw = _read_json(meta_path)
    except (OSError, RenderError) as exc:
        return _RunMeta(label, None, "invalid", str(exc))
    if not isinstance(raw, dict):
        return _RunMeta(label, None, "invalid", "out/meta.json is not a JSON object")
    try:
        return _RunMeta(label, upgrade_v1_run_meta(raw, corpus_sha256=corpus_sha256), "ok")
    except _ROW_ERRORS as exc:
        return _RunMeta(label, raw, "invalid", str(exc))


def _prompt_tokens(metas: Sequence[_RunMeta]) -> int | None:
    for item in metas:
        if item.state == "ok" and item.meta is not None:
            usage = item.meta.get("usage")
            if isinstance(usage, Mapping) and is_strict_int(usage.get("prompt_tokens")):
                return usage["prompt_tokens"]
    return None


def _prepare_row(
    position: int,
    raw: Any,
    *,
    section_roles: Mapping[str, str] | None,
    corpus_lines: Mapping[str, Sequence[str]] | None,
    line_offsets: Mapping[str, Sequence[int]] | None,
    corpus_bytes: int | None,
    prompt_tokens: int | None,
) -> _Row:
    if not isinstance(raw, dict):
        return _Row(position, "unreadable", "invalid", {"raw": raw}, "row is not a JSON object")
    if "problem" in raw and "raw" in raw:
        kind = "malformed"
    elif "members" in raw or "runs" in raw:
        kind = "merged"
    else:
        kind = "single"

    if "verdict" in raw:
        if section_roles is None:
            return _Row(position, kind, "recorded", raw, "no usable manifest, so the row was not re-validated")
        try:
            validate_checked_finding_v2_invariants(raw, section_roles=section_roles, corpus_lines=corpus_lines)
        except _ROW_ERRORS as exc:
            return _Row(position, kind, "invalid", raw, f"fails the frozen contract check: {exc}")
        return _Row(position, kind, "validated", raw)

    if section_roles is None or corpus_lines is None or line_offsets is None:
        return _Row(
            position, kind, "legacy", raw,
            "legacy v1 row; the corpus text or manifest needed to re-verify it is not in this directory",
        )
    try:
        upgraded = upgrade_v1_finding_row(
            raw,
            section_roles=section_roles,
            line_byte_offsets=line_offsets,
            corpus_lines=corpus_lines,
            corpus_bytes=corpus_bytes,
            prompt_tokens=prompt_tokens,
        )
    except _ROW_ERRORS as exc:
        return _Row(position, kind, "legacy", raw, f"legacy v1 row that could not be upgraded honestly: {exc}")
    return _Row(position, kind, "validated", upgraded, "upgraded in memory from a v1 row", upgraded=True)


def _load_inputs(run_dir: Any, run_dirs: Mapping[str, Any] | Sequence[Any] | None = None) -> _Inputs:
    run_dir = os.fspath(run_dir)
    findings_path = os.path.join(run_dir, "findings.json")
    if not os.path.isfile(findings_path):
        raise FileNotFoundError(f"{findings_path}: findings.json not found (run `driftread check` on the directory first)")
    raw_rows = _read_json(findings_path)
    if not isinstance(raw_rows, list):
        raise RenderError(f"{findings_path}: root must be a JSON array of findings")
    warnings: list[str] = []
    merged = any(isinstance(row, dict) and ("members" in row or "runs" in row) for row in raw_rows)

    if run_dirs is not None:
        labelled_dirs = _label_run_dirs(run_dirs)
    elif merged:
        labelled_dirs = _sibling_run_dirs(run_dir, _run_labels(raw_rows))
    else:
        labelled_dirs = []

    raw_manifest: Any = None
    manifest_path = os.path.join(run_dir, "manifest.json")
    if os.path.isfile(manifest_path):
        raw_manifest = _read_json(manifest_path)
        if not isinstance(raw_manifest, dict):
            warnings.append("manifest.json is not a JSON object and was ignored.")
            raw_manifest = None
    if raw_manifest is None:
        # A merged directory may not hold a manifest of its own (v1 `merge` wrote none). Its input runs share one
        # corpus, so the first input run's manifest stands in: the planted-fault banner must never be lost (BUG-09).
        for label, path in labelled_dirs:
            try:
                candidate_manifest = _read_json(os.path.join(path, "manifest.json"))
            except (OSError, RenderError):
                continue
            if isinstance(candidate_manifest, dict):
                raw_manifest = candidate_manifest
                warnings.append(
                    f"This directory has no usable manifest.json, so the manifest of input run {_text(label)} was used."
                )
                break
    if raw_manifest is None and not os.path.isfile(manifest_path):
        warnings.append("manifest.json is missing: no corpus title, sections or planted-fault count can be shown.")

    # Corpus text: this directory first, then the merged input runs. Only text the manifest vouches for.
    texts: tuple[str, str] | None = None
    seen_unmatched = False
    for candidate_dir in [run_dir] + [path for _, path in labelled_dirs]:
        candidate = _load_corpus_texts(candidate_dir)
        if candidate is None:
            continue
        if _corpus_matches_manifest(candidate, raw_manifest):
            texts = candidate
            break
        seen_unmatched = True
    if texts is None and seen_unmatched:
        warnings.append(
            "Corpus text was found but its SHA-256 does not match manifest.json, so it was not used: "
            "context lines are omitted and map positions are approximate."
        )

    manifest: dict[str, Any] | None = raw_manifest
    manifest_state = "missing"
    if raw_manifest is not None:
        is_v2 = is_strict_int(raw_manifest.get("schema_version")) and raw_manifest.get("schema_version") == 2
        try:
            if texts is not None:
                manifest = upgrade_v1_manifest(raw_manifest, prefix_text=texts[0], task_text=texts[1])
                manifest_state = "v2" if is_v2 else "upgraded"
            elif is_v2:
                manifest = upgrade_v1_manifest(raw_manifest)
                manifest_state = "v2"
            else:
                manifest_state = "legacy"
                warnings.append(
                    "manifest.json is a legacy v1 manifest and no matching corpus text is here to upgrade it: "
                    "it is shown as recorded."
                )
        except _ROW_ERRORS as exc:
            manifest = raw_manifest
            manifest_state = "invalid"
            warnings.append(f"manifest.json fails the frozen contract check and is shown as recorded: {_one_line(str(exc))}")

    section_roles: dict[str, str] | None = None
    # Roles are extracted only from a manifest that passed the frozen invariants
    # ("v2" or "upgraded"). An invalid or legacy (unvalidated) manifest must not
    # confer VERIFIED status: with no roles, its rows stay "recorded" -- shown as
    # recorded, never labelled VERIFIED, never emitted to SARIF or annotations
    # (doc 01 section 1.6; P3 review, Neon HIGH).
    if manifest is not None and manifest_state in ("v2", "upgraded"):
        try:
            section_roles = section_roles_from_manifest(manifest)
        except _ROW_ERRORS as exc:
            warnings.append(f"Section roles could not be read from manifest.json, so rows were not re-validated: {_one_line(str(exc))}")

    corpus_lines: dict[str, list[str]] | None = None
    line_offsets: dict[str, list[int]] | None = None
    if texts is not None:
        try:
            corpus_lines = index_corpus_file_lines(texts[0])
            line_offsets = index_corpus_line_byte_offsets(texts[0])
        except ValueError as exc:
            corpus_lines = None
            line_offsets = None
            warnings.append(f"Corpus text could not be indexed, so context lines are omitted: {_one_line(str(exc))}")

    recorded_sha = manifest.get("corpus_sha256") if manifest is not None else None
    corpus_sha256 = recorded_sha if is_valid_nonplaceholder_sha256(recorded_sha) else None
    metas: list[_RunMeta] = []
    if merged or run_dirs is not None:
        metas = [_load_meta(label, path, corpus_sha256) for label, path in labelled_dirs]
        missing = [label for label in _run_labels(raw_rows) if label not in {item.label for item in metas}]
        if merged and missing:
            warnings.append(
                "Per-run telemetry was not found for: " + ", ".join(_text(label) for label in missing)
                + ". Pass the merged input directories as run_dirs to include them."
            )
    else:
        metas = [_load_meta(os.path.basename(os.path.abspath(run_dir)), run_dir, corpus_sha256)]
    for item in metas:
        if item.state == "invalid":
            warnings.append(f"Run telemetry for {_text(item.label)} fails the frozen contract check: {_one_line(item.note or '')}")

    corpus_bytes = _int_or_none(manifest.get("corpus_bytes")) if manifest is not None else None
    if corpus_bytes is not None and corpus_bytes < 2:
        corpus_bytes = None
    prompt_tokens = _prompt_tokens(metas)
    rows = [
        _prepare_row(
            position, raw,
            section_roles=section_roles,
            corpus_lines=corpus_lines,
            line_offsets=line_offsets,
            corpus_bytes=corpus_bytes,
            prompt_tokens=prompt_tokens,
        )
        for position, raw in enumerate(raw_rows, 1)
    ]
    if rows and section_roles is not None and corpus_lines is None:
        warnings.append(
            "The corpus text is not available to this report, so rows were validated against the frozen row "
            "contract only. Quote matches are the checker's recorded results and were not re-read here."
        )
    not_validated = sum(1 for row in rows if row.state != "validated")
    if not_validated:
        warnings.append(
            f"{not_validated} of {len(rows)} rows did not pass the frozen contract check in this render "
            "and are not labelled VERIFIED; each one says why."
        )
    return _Inputs(
        run_dir=run_dir,
        rows=rows,
        merged=merged,
        manifest=manifest,
        manifest_state=manifest_state,
        section_roles=section_roles,
        metas=metas,
        corpus_lines=corpus_lines,
        line_offsets=line_offsets,
        warnings=warnings,
    )


# ---------------------------------------------------------------------------
# 3. Facts shared by both renderers
# ---------------------------------------------------------------------------

def _title(inputs: _Inputs) -> str:
    title = inputs.manifest.get("title") if inputs.manifest is not None else None
    if isinstance(title, str) and title.strip():
        return _one_line(title)
    return _one_line(os.path.basename(os.path.abspath(inputs.run_dir)))


def _plants(inputs: _Inputs) -> int:
    plants = inputs.manifest.get("plants") if inputs.manifest is not None else None
    return plants if is_strict_int(plants) and plants > 0 else 0


def _plant_warning(count: int) -> str:
    noun = "fault" if count == 1 else "faults"
    return f"This corpus has {count:,} PLANTED {noun}: it measures recall; it is not a real review."


def _sections(inputs: _Inputs) -> list[dict[str, Any]]:
    """One summary dict per manifest section, tolerant of legacy or damaged manifests."""
    raw_sections = inputs.manifest.get("sections") if inputs.manifest is not None else None
    out: list[dict[str, Any]] = []
    if not isinstance(raw_sections, list):
        return out
    for sec in raw_sections:
        if not isinstance(sec, dict):
            continue
        files = sec.get("files") if isinstance(sec.get("files"), list) else []
        starts = [f.get("prefix_byte_start") for f in files if isinstance(f, dict)]
        ends = [f.get("prefix_byte_end") for f in files if isinstance(f, dict)]
        has_span = bool(files) and all(is_strict_int(v) for v in starts) and all(is_strict_int(v) for v in ends)
        out.append({
            "name": _text(sec.get("name")),
            "role": _text(sec.get("role")),
            "source": _text(sec.get("url") or sec.get("source")),
            "commit": _text(sec.get("commit")),
            "files": len(files),
            "byte_start": min(starts) if has_span else None,
            "byte_end": max(ends) if has_span else None,
        })
    return out


def _file_spans(inputs: _Inputs) -> dict[str, tuple[int, int, int]]:
    """{file id: (prefix_byte_start, prefix_byte_end, lines)} for manifests that carry byte spans."""
    spans: dict[str, tuple[int, int, int]] = {}
    raw_sections = inputs.manifest.get("sections") if inputs.manifest is not None else None
    if not isinstance(raw_sections, list):
        return spans
    for sec in raw_sections:
        files = sec.get("files") if isinstance(sec, dict) else None
        if not isinstance(files, list):
            continue
        for entry in files:
            if not isinstance(entry, dict) or not isinstance(entry.get("file"), str):
                continue
            start, end, lines = entry.get("prefix_byte_start"), entry.get("prefix_byte_end"), entry.get("lines")
            if is_strict_int(start) and is_strict_int(end) and is_strict_int(lines) and 0 <= start < end:
                spans[entry["file"]] = (start, end, max(lines, 1))
    return spans


def _display_verdict(row: _Row) -> str:
    if row.kind == "unreadable":
        return "failed"
    if row.state == "legacy":
        return "cited" if row.data.get("cited") is True else "failed"
    verdict = row.data.get("verdict")
    return verdict if verdict in VERDICTS else "failed"


def _status_phrase(data: Mapping[str, Any]) -> str:
    t_chk, a_chk = _text(data.get("target_check")), _text(data.get("authority_check"))
    if t_chk == a_chk:
        return t_chk or "unknown"
    return f"target {t_chk or 'unknown'}, authority {a_chk or 'unknown'}"


def _failure_reason(row: _Row) -> str:
    data = row.data
    if row.kind == "unreadable":
        return "row is not a finding object"
    if row.kind == "malformed":
        return "malformed finding"
    parts = []
    for side in _SIDES:
        status = data.get(f"{side}_check")
        if isinstance(status, str) and status not in _MATCHED_STATUSES:
            parts.append(f"{side} {_STATUS_REASONS.get(status, _text(status))}")
    if parts:
        return "; ".join(parts)
    problems = data.get("problems")
    if isinstance(problems, list) and problems:
        return _shorten(_one_line(problems[0]), 140)
    return "not verified"


def _verdict_badge(row: _Row) -> tuple[str, str]:
    """Return (badge text, css class). VERIFIED appears only for rows validated in this render."""
    verdict = _display_verdict(row)
    if verdict == "failed":
        return f"[CHECK FAILED: {_failure_reason(row)}]", "bad"
    detail = f"{verdict} / {_status_phrase(row.data)}"
    if row.state == "validated":
        return f"[VERIFIED: {detail}]", "ok" if verdict == "cited" else "moved"
    if row.state == "legacy":
        return f"[LEGACY v1: {detail} - not re-verified]", "plain"
    if row.state == "invalid":
        return f"[UNVALIDATED: recorded as {detail}]", "bad"
    return f"[RECORDED: {detail} - not re-validated]", "plain"


def _snap_badge(row: _Row) -> tuple[str, str] | None:
    """Return (badge text, detail text) when the row carries a SubQ Snap triage object."""
    snap = row.data.get("snap_triage")
    if not isinstance(snap, Mapping):
        return None
    prob = snap.get("genuine_prob")
    prob_text = f"{prob:.2f}" if isinstance(prob, (int, float)) and not isinstance(prob, bool) else "unknown"
    cls = snap.get("classification")
    cls_text = cls if cls in SNAP_CLASSIFICATIONS else "unknown_class"
    details = []
    severity = snap.get("severity_score")
    if isinstance(severity, (int, float)) and not isinstance(severity, bool):
        details.append(f"severity {severity:.1f} of 5")
    confidence = snap.get("classification_confidence")
    if isinstance(confidence, (int, float)) and not isinstance(confidence, bool):
        details.append(f"class confidence {confidence:.2f}")
    if isinstance(snap.get("model"), str):
        details.append(f"model {_one_line(snap['model'])}")
    return f"[SubQ Snap: genuine {prob_text} \u00b7 {cls_text}]", ", ".join(details)


def _is_verified(row: _Row) -> bool:
    return row.state == "validated" and _display_verdict(row) in ("cited", "relocated")


def _counts(rows: Sequence[_Row]) -> dict[str, int]:
    counts = {verdict: 0 for verdict in VERDICTS}
    for row in rows:
        counts[_display_verdict(row)] += 1
    return counts


def _row_number(row: _Row) -> str:
    n = row.data.get("n")
    return str(n) if is_strict_int(n) else str(row.position)


def _side_location(data: Mapping[str, Any], side: str) -> tuple[str, str]:
    """Return (file text, line text) for one side, preferring what the checker resolved."""
    resolved = data.get(f"{side}_file_resolved")
    file_text = resolved if isinstance(resolved, str) else _text(data.get(f"{side}_file"))
    start, end = data.get(f"{side}_line_actual"), data.get(f"{side}_line_end_actual")
    cited = data.get(f"{side}_line")
    if is_strict_int(start):
        line_text = f"l.{start}" if not is_strict_int(end) or end == start else f"l.{start}-{end}"
        if is_strict_int(cited) and cited != start:
            line_text += f" (cited l.{cited})"
    elif cited is not None:
        line_text = f"cited l.{_one_line(cited)}"
    else:
        line_text = "no line"
    return file_text, line_text


def _side_check(data: Mapping[str, Any], side: str) -> str:
    status = _text(data.get(f"{side}_check")) or "unknown"
    how = _text(data.get(f"{side}_how"))
    return f"{status} ({how})" if how else status


def _usage_numbers(meta: Mapping[str, Any] | None) -> dict[str, Any]:
    usage = meta.get("usage") if isinstance(meta, Mapping) else None
    usage = usage if isinstance(usage, Mapping) else {}
    details = usage.get("prompt_tokens_details")
    cached = details.get("cached_tokens") if isinstance(details, Mapping) else None
    cost = meta.get("cost_usd") if isinstance(meta, Mapping) else None
    cost = cost if isinstance(cost, Mapping) else {}
    return {
        "model": _text(meta.get("model")) if isinstance(meta, Mapping) else "",
        "effort": _text(meta.get("effort")) if isinstance(meta, Mapping) else "",
        "lens": _text(meta.get("lens")) if isinstance(meta, Mapping) else "",
        "prompt": _int_or_none(usage.get("prompt_tokens")),
        "cached": _int_or_none(cached),
        "completion": _int_or_none(usage.get("completion_tokens")),
        "seconds": meta.get("seconds") if isinstance(meta, Mapping) else None,
        "cost": cost.get("total"),
        "savings": cost.get("cache_savings"),
    }


def _telemetry_table(inputs: _Inputs) -> tuple[list[list[str]], list[str] | None]:
    """Rows of per-run telemetry and, for two or more usable runs, an aggregated totals row.

    Only telemetry that passed `upgrade_v1_run_meta` (state "ok") contributes to the totals.
    """
    body: list[list[str]] = []
    totals = {"prompt": 0, "cached": 0, "completion": 0, "seconds": 0.0, "cost": 0.0, "savings": 0.0}
    usable = 0
    for item in inputs.metas:
        if item.state == "missing":
            body.append([item.label, "no out/meta.json", "", "", "", "", "", ""])
            continue
        nums = _usage_numbers(item.meta)
        suffix = "" if item.state == "ok" else " (as recorded; failed validation)"
        body.append([
            item.label,
            (nums["model"] or "unknown") + suffix,
            nums["effort"] or "unknown",
            _fmt_int(nums["prompt"]),
            _fmt_int(nums["cached"]) if nums["cached"] is not None else "0",
            _fmt_int(nums["completion"]),
            _fmt_seconds(nums["seconds"]),
            _fmt_usd(nums["cost"]) if item.state == "ok" else "not trusted",
        ])
        if item.state != "ok":
            continue
        usable += 1
        for key in ("prompt", "cached", "completion"):
            totals[key] += nums[key] or 0
        for key in ("seconds", "cost", "savings"):
            value = nums[key]
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                totals[key] += float(value)
    if usable < 2:
        return body, None
    total_row = [
        f"Total of {usable} runs",
        "",
        "",
        _fmt_int(int(totals["prompt"])),
        _fmt_int(int(totals["cached"])),
        _fmt_int(int(totals["completion"])),
        _fmt_seconds(totals["seconds"]),
        _fmt_usd(round(totals["cost"], 6)),
    ]
    return body, total_row


_TELEMETRY_HEAD = ["Run", "Model", "Effort", "Prompt tokens", "Cached tokens", "Completion tokens", "Seconds", "Cost (USD, list price)"]

_ESTIMATE_RULE = (
    "Byte distances are exact, measured in the corpus prefix. Token distances are estimates from "
    "whole-prompt token density; they are never exact token counts."
)


def _distance_parts(data: Mapping[str, Any]) -> tuple[str, str] | None:
    """Return ("N bytes (exact)", "~M tokens (estimate)") for rows that carry distances."""
    d_bytes, d_tokens = data.get("distance_bytes"), data.get("distance_tokens")
    if not is_strict_int(d_bytes) or not is_strict_int(d_tokens):
        return None
    return f"{d_bytes:,} bytes (exact)", f"~{d_tokens:,} tokens (estimate)"


def _findings_summary(inputs: _Inputs) -> str:
    counts = _counts(inputs.rows)
    noun = "merged findings" if inputs.merged else "findings"
    return (
        f"{len(inputs.rows):,} {noun}: {counts['cited']:,} cited, {counts['relocated']:,} relocated, "
        f"{counts['failed']:,} failed"
    )


def _corpus_summary(inputs: _Inputs) -> str:
    manifest = inputs.manifest or {}
    sections = _sections(inputs)
    parts = [f"{sum(sec['files'] for sec in sections):,} files in {len(sections):,} sections"]
    if is_strict_int(manifest.get("corpus_bytes")):
        parts.append(f"{manifest['corpus_bytes']:,} bytes")
    if is_strict_int(manifest.get("est_tokens")):
        parts.append(f"about {manifest['est_tokens']:,} tokens (estimate) of a {SAVANT_WINDOW_TOKENS:,}-token window")
    sha = manifest.get("corpus_sha256")
    if isinstance(sha, str) and sha:
        parts.append(f"sha256 {_shorten(_one_line(sha), 17)}")
    return ", ".join(parts)


# ---------------------------------------------------------------------------
# 4. Markdown
# ---------------------------------------------------------------------------

def _md(value: Any) -> str:
    """Inline Markdown prose: one line, with HTML, link, table and code metacharacters made inert.

    Model- and corpus-derived prose must not be able to open a link or an image in a Markdown viewer,
    so brackets are escaped and `://` and `www.` are split by a zero-width space. Quotes are never
    passed through here; they go into fenced blocks verbatim.
    """
    text = _one_line(value)
    text = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    text = _MD_SPECIALS_RE.sub(r"\\\1", text)
    return text.replace("://", ":&#8203;//").replace("www.", "www&#8203;.")


def _md_badge(badge: str) -> str:
    """A `[BADGE: detail]` label whose detail is escaped but whose own brackets stay readable."""
    return "[" + _md(badge[1:-1]) + "]"


def _md_code(value: Any) -> str:
    """An inline code span whose fence is longer than any backtick run inside it."""
    text = _one_line(value)
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") or not text else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def _md_block(value: Any, indent: str) -> list[str]:
    """A fenced block that the quoted text cannot close early."""
    text = _text(value)
    longest = max((len(run) for run in re.findall(r"`+", text)), default=0)
    fence = "`" * max(3, longest + 1)
    return [f"{indent}{fence}text"] + [f"{indent}{line}" for line in text.split("\n")] + [f"{indent}{fence}"]


def _md_table(head: Sequence[str], body: Sequence[Sequence[str]]) -> list[str]:
    lines = ["| " + " | ".join(head) + " |", "|" + "|".join(" --- " for _ in head) + "|"]
    lines.extend("| " + " | ".join(_md(cell) for cell in row) + " |" for row in body)
    return lines


def _md_side(data: Mapping[str, Any], side: str) -> list[str]:
    file_text, line_text = _side_location(data, side)
    label = "Target (under review)" if side == "target" else "Authority"
    lines = [f"- **{label}:** {_md_code(file_text)} {_md(line_text)}, check: {_md(_side_check(data, side))}"]
    lines.extend(_md_block(data.get(f"{side}_quote"), "  "))
    return lines


def _md_finding(row: _Row) -> list[str]:
    data = row.data
    badge, _ = _verdict_badge(row)
    number = _row_number(row)
    if row.kind in ("malformed", "unreadable"):
        lines = [f"## {number}. {_md_badge(badge)}", ""]
        if row.kind == "malformed":
            lines.append(f"- Problem: {_md(data.get('problem'))}")
        lines.append("- Raw item:")
        lines.extend(_md_block(_shorten(_text(data.get("raw")), 2000), "  "))
        if row.note:
            lines.append(f"- Note: {_md(row.note)}")
        return lines + [""]

    file_text, line_text = _side_location(data, "target")
    lines = [
        f"## {number}. {_md_badge(badge)} {_md_code(file_text)} {_md(line_text)} (confidence: {_md(data.get('confidence')) or 'unknown'})",
        "",
        _md(data.get("what")) or "(no claim text)",
        "",
    ]
    lines.extend(_md_side(data, "target"))
    lines.extend(_md_side(data, "authority"))
    distance = _distance_parts(data)
    if distance is not None:
        lines.append(f"- Distance between the two quotes: {distance[0]}; {distance[1]}")
    snap = _snap_badge(row)
    if snap is not None:
        lines.append(f"- Triage: {_md_badge(snap[0])}" + (f" ({_md(snap[1])})" if snap[1] else ""))
    problems = data.get("problems")
    if isinstance(problems, list) and problems:
        lines.append("- Problems: " + "; ".join(_md(p) for p in problems))
    if row.kind == "merged":
        runs = data.get("runs") if isinstance(data.get("runs"), list) else []
        lines.append(
            f"- Runs: cited in {_fmt_int(data.get('cited_in'))}, relocated in {_fmt_int(data.get('relocated_in'))}, "
            f"verified in {_fmt_int(data.get('verified_in'))} of {len(runs):,} ({', '.join(_md(r) for r in runs)})"
        )
        claims = data.get("distinct_claims")
        if isinstance(claims, list) and len(claims) > 1:
            lines.append("- Distinct claims in this cluster:")
            lines.extend(f"  {i}. {_md(claim)}" for i, claim in enumerate(claims, 1))
    if row.note:
        lines.append(f"- Note: {_md(row.note)}")
    return lines + [""]


def _markdown(inputs: _Inputs) -> str:
    lines = [f"# driftread report: {_md(_title(inputs))}", ""]
    plants = _plants(inputs)
    if plants:
        lines += [f"> **WARNING: {_plant_warning(plants)}**", ""]
    if inputs.manifest is not None:
        lines.append(f"- Corpus: {_md(_corpus_summary(inputs))}")
        lines.append("- Sections:")
        for sec in _sections(inputs):
            commit = f" @ {_md_code(sec['commit'][:12])}" if sec["commit"] else ""
            source = f": {_md_code(sec['source'])}" if sec["source"] else ""
            lines.append(f"  - {_md(sec['name'])} ({_md(sec['role'])}){source}{commit}, {sec['files']:,} files")
    lines.append(f"- Findings: {_findings_summary(inputs)}")
    lines.append(f"- Distances: {_ESTIMATE_RULE}")
    lines.append("")

    body, total = _telemetry_table(inputs)
    if body:
        lines.append("## Runs merged" if inputs.merged else "## Run")
        lines.append("")
        lines.extend(_md_table(_TELEMETRY_HEAD, body + ([total] if total else [])))
        lines.append("")
        lines.append("Token counts are the ones the API reported. Cost is a list-price estimate.")
        lines.append("")
    elif inputs.merged:
        lines += ["## Runs merged", "", "Per-run token and cost totals are not available: the input run directories were not found.", ""]

    if inputs.warnings:
        lines.append("## Warnings")
        lines.append("")
        lines.extend(f"- {_md(warning)}" for warning in inputs.warnings)
        lines.append("")

    if not inputs.rows:
        lines += ["No findings.", ""]
    for row in inputs.rows:
        lines.extend(_md_finding(row))
    return "\n".join(lines).rstrip("\n") + "\n"


# ---------------------------------------------------------------------------
# 5. HTML: span map
# ---------------------------------------------------------------------------

_MAP_W = 1000
_MAP_LEFT = 40
_MAP_RIGHT = 960
_TRACK_DROP = 236           # track top, measured from the panel top
_TRACK_DROP_COMPACT = 104   # the window panel when a zoom panel follows it
_PANEL_TAIL = 64            # track, tick labels and padding below the track top
_TRACK_H = 22
_ARC_MIN_H = 26
_ARC_HEADROOM = 100         # kept clear above the tallest arc for the heading and stacked labels
_LABEL_STEP = 15
_LABEL_CHAR_W = 6.1         # generous width of one 11px label character, in map units
_LEGEND_H = 46
_ZOOM_BELOW_SHARE = 0.25    # add the zoom panel when the prompt fills less than this share of the window
_MIN_LABEL_ARC_PX = 70
_MAP_ROLES = ("authority", "reference", "target")


def _token_position(byte_offset: int, corpus_bytes: int | None, prompt_tokens: int | None) -> int:
    """Estimated token position of a byte offset, through the frozen density policy."""
    return estimate_token_distance(max(0, byte_offset), corpus_bytes=corpus_bytes, prompt_tokens=prompt_tokens)


def _side_byte_offset(
    inputs: _Inputs,
    spans: Mapping[str, tuple[int, int, int]],
    data: Mapping[str, Any],
    side: str,
) -> tuple[int, bool] | None:
    """Byte offset of one side's matched line: exact from the corpus text, else interpolated in the file span."""
    fid, line = data.get(f"{side}_file_resolved"), data.get(f"{side}_line_actual")
    if not isinstance(fid, str) or not is_strict_int(line) or line < 1:
        return None
    if inputs.line_offsets is not None:
        offsets = inputs.line_offsets.get(fid)
        if offsets is not None and line <= len(offsets):
            return offsets[line - 1], True
    span = spans.get(fid)
    if span is None:
        return None
    start, end, lines = span
    return start + (end - start) * min(line - 1, lines - 1) // lines, False


def _map_panel(
    arcs: Sequence[dict[str, Any]],
    bands: Sequence[dict[str, Any]],
    *,
    top: int,
    drop: int,
    scale: int,
    heading: str,
    side_note: str,
    ticks: Sequence[tuple[int, str]],
    used_tokens: int | None,
    used_tip: str,
    callout: str = "",
) -> list[str]:
    """One horizontal token axis from 0 to `scale` with section bands and one arc per verified finding."""
    width = _MAP_RIGHT - _MAP_LEFT
    track_y = top + drop
    arc_extra = max(drop - _ARC_HEADROOM - _ARC_MIN_H, 8)

    def x_of(tokens: float) -> float:
        return _MAP_LEFT + min(max(tokens, 0), scale) / scale * width

    out = [
        f'<text class="map-title" x="{_MAP_LEFT}" y="{top + 26}">{_ea(heading)}</text>',
        f'<text class="used-label" x="{_MAP_RIGHT}" y="{top + 26}" text-anchor="end">{_ea(side_note)}</text>',
        f'<rect class="window" x="{_MAP_LEFT}" y="{track_y}" width="{width}" height="{_TRACK_H}"/>',
    ]
    used_x = float(_MAP_LEFT)
    if used_tokens is not None:
        used_x = max(x_of(used_tokens), _MAP_LEFT + 1.0)
        out.append(
            f'<rect class="used" x="{_MAP_LEFT}" y="{track_y}" width="{used_x - _MAP_LEFT:.1f}" '
            f'height="{_TRACK_H}"><title>{_ea(used_tip)}</title></rect>'
        )
    for index, (tokens, label) in enumerate(ticks):
        x = x_of(tokens)
        anchor = "start" if index == 0 else ("end" if index == len(ticks) - 1 else "middle")
        out.append(f'<line class="tick" x1="{x:.1f}" y1="{track_y + _TRACK_H}" x2="{x:.1f}" y2="{track_y + _TRACK_H + 6}"/>')
        out.append(f'<text class="tick-label" x="{x:.1f}" y="{track_y + _TRACK_H + 20}" text-anchor="{anchor}">{_ea(label)}</text>')

    for band in bands:
        x0, x1 = x_of(band["start"]), x_of(band["end"])
        band_width = max(x1 - x0, 1.0)
        out.append(
            f'<rect class="band {band["role"]}" x="{x0:.1f}" y="{track_y}" width="{band_width:.1f}" height="{_TRACK_H}">'
            f'<title>{_ea(band["tip"])}</title></rect>'
        )
        if band_width >= 7.5 * len(band["name"]) + 8:
            out.append(
                f'<text class="band-label" x="{x0 + band_width / 2:.1f}" y="{track_y + 15}" text-anchor="middle">'
                f'{_ea(band["name"])}</text>'
            )

    # Longest spans first, so the widest arcs are drawn underneath and get the first pick of label positions.
    placed: list[tuple[float, float, float]] = []      # label boxes already used: left, right, baseline
    for arc in sorted(arcs, key=lambda item: -item["distance_bytes"]):
        x_a, x_t = x_of(arc["authority"]), x_of(arc["target"])
        reach = abs(x_t - x_a)
        height = _ARC_MIN_H + arc_extra * reach / width
        control_y = track_y - height * 4 / 3
        out.append(f'<a href="#f{arc["position"]}" class="arc-link">')
        out.append(f'<title>{_ea(arc["tip"])}</title>')
        out.append(
            f'<path class="arc {arc["verdict"]}" d="M {x_a:.1f} {track_y} C {x_a:.1f} {control_y:.1f} '
            f'{x_t:.1f} {control_y:.1f} {x_t:.1f} {track_y}"/>'
        )
        out.append(f'<circle class="end authority" cx="{x_a:.1f}" cy="{track_y}" r="4"/>')
        out.append(f'<circle class="end target" cx="{x_t:.1f}" cy="{track_y}" r="4"/>')
        if len(placed) < _MAX_ARC_LABELS and reach >= _MIN_LABEL_ARC_PX:
            half = len(arc["label"]) * _LABEL_CHAR_W / 2 + 4
            mid = min(max((x_a + x_t) / 2, _MAP_LEFT + half), _MAP_RIGHT - half)
            baseline = track_y - height - 6
            # Arcs of similar span peak at a similar height: step the label up until it is clear of the others.
            while baseline >= top + 44 and any(
                abs(baseline - other) < _LABEL_STEP - 1 and mid - half < right and mid + half > left
                for left, right, other in placed
            ):
                baseline -= _LABEL_STEP
            if baseline >= top + 44:
                placed.append((mid - half, mid + half, baseline))
                out.append(
                    f'<text class="arc-label" x="{mid:.1f}" y="{baseline:.1f}" text-anchor="middle">'
                    f'{_ea(arc["label"])}</text>'
                )
        out.append("</a>")
    if callout:
        out.append(
            f'<path class="callout-line" d="M {used_x + 3:.1f} {track_y - 4} L {used_x + 16:.1f} {track_y - 22} '
            f'L {used_x + 26:.1f} {track_y - 22}"/>'
        )
        out.append(f'<text class="callout" x="{used_x + 30:.1f}" y="{track_y - 18}">{_ea(callout)}</text>')
    if not arcs:
        out.append(
            f'<text class="map-empty" x="{_MAP_W / 2:.0f}" y="{track_y - (40 if callout else 90)}" text-anchor="middle">'
            "No verified findings to draw.</text>"
        )
    return out


def _span_map(inputs: _Inputs) -> list[str]:
    manifest = inputs.manifest or {}
    corpus_bytes = _int_or_none(manifest.get("corpus_bytes"))
    prompt_tokens = _prompt_tokens(inputs.metas)
    spans = _file_spans(inputs)

    used_tokens: int | None = None
    used_note = "prompt size unknown"
    if prompt_tokens is not None:
        used_tokens = prompt_tokens
        used_note = f"prompt: {prompt_tokens:,} tokens reported by the API"
    elif corpus_bytes is not None:
        used_tokens = _token_position(corpus_bytes, corpus_bytes, None)
        used_note = f"prompt: about {used_tokens:,} tokens (estimate)"

    bands: list[dict[str, Any]] = []
    for sec in _sections(inputs):
        if sec["byte_start"] is None or sec["byte_end"] is None:
            continue
        size_bytes = sec["byte_end"] - sec["byte_start"]
        size_tokens = _token_position(size_bytes, corpus_bytes, prompt_tokens)
        bands.append({
            "name": sec["name"],
            "role": sec["role"] if sec["role"] in _MAP_ROLES else "reference",
            "start": _token_position(sec["byte_start"], corpus_bytes, prompt_tokens),
            "end": _token_position(sec["byte_end"], corpus_bytes, prompt_tokens),
            "tip": f"{sec['name']} ({sec['role']}): {sec['files']:,} files, {size_bytes:,} bytes, "
                   f"about {size_tokens:,} tokens (estimate)",
        })

    arcs: list[dict[str, Any]] = []
    unplaced = 0
    approximate = False
    for row in inputs.rows:
        if not _is_verified(row):
            continue
        t_pos = _side_byte_offset(inputs, spans, row.data, "target")
        a_pos = _side_byte_offset(inputs, spans, row.data, "authority")
        distance = _distance_parts(row.data)
        if t_pos is None or a_pos is None or distance is None:
            unplaced += 1
            continue
        approximate = approximate or not (t_pos[1] and a_pos[1])
        t_file, t_line = _side_location(row.data, "target")
        a_file, a_line = _side_location(row.data, "authority")
        verdict = _display_verdict(row)
        arcs.append({
            "position": row.position,
            "verdict": verdict,
            "target": _token_position(t_pos[0], corpus_bytes, prompt_tokens),
            "authority": _token_position(a_pos[0], corpus_bytes, prompt_tokens),
            "distance_bytes": row.data["distance_bytes"],
            "label": f"#{_row_number(row)} estimated {_approx_tokens(row.data['distance_tokens'])} tokens",
            "tip": f"#{_row_number(row)} {verdict}: authority {a_file} {a_line} to target {t_file} {t_line}. "
                   f"{distance[0]}, {distance[1]}",
        })

    zoom = (
        used_tokens is not None
        and 0 < used_tokens < SAVANT_WINDOW_TOKENS * _ZOOM_BELOW_SHARE
        and bool(bands or arcs)
    )
    window_drop = _TRACK_DROP_COMPACT if zoom else _TRACK_DROP
    zoom_top = window_drop + _PANEL_TAIL
    height = zoom_top + (_TRACK_DROP + _PANEL_TAIL if zoom else 0) + _LEGEND_H
    share = (used_tokens or 0) / SAVANT_WINDOW_TOKENS * 100
    share_text = "under 0.1%" if 0 < share < 0.05 else f"{share:.1f}%"
    out = [
        f'<svg class="spanmap" viewBox="0 0 {_MAP_W} {height}" role="img" aria-labelledby="spanmap-title spanmap-desc">',
        '<title id="spanmap-title">4M-Token Context Span Map</title>',
        '<desc id="spanmap-desc">Each arc joins the authority quote and the target quote of one verified finding '
        "inside the model context window. Positions and token figures are estimates; byte distances are exact.</desc>",
        f'<rect class="map-bg" x="0" y="0" width="{_MAP_W}" height="{height}" rx="10"/>',
    ]
    window_ticks = [
        (SAVANT_WINDOW_TOKENS * step // 4, "0" if step == 0 else f"{step}M" + (" tokens (model window)" if step == 4 else ""))
        for step in range(5)
    ]
    out.extend(_map_panel(
        arcs, bands,
        top=0,
        drop=window_drop,
        scale=SAVANT_WINDOW_TOKENS,
        heading="4M-Token Context Span Map",
        side_note=used_note,
        ticks=window_ticks,
        used_tokens=used_tokens,
        used_tip=used_note,
        callout=f"the whole prompt sits here: {share_text} of the window" if zoom else "",
    ))
    if zoom and used_tokens is not None:
        zoom_ticks = [
            (used_tokens * step // 4, "0" if step == 0 else _approx_tokens(used_tokens * step // 4) + (" tokens (estimate)" if step == 4 else ""))
            for step in range(5)
        ]
        out.extend(_map_panel(
            arcs, bands,
            top=zoom_top,
            drop=_TRACK_DROP,
            scale=used_tokens,
            heading="Zoom: the prompt alone",
            side_note=f"the prompt fills {share_text} of the window, so the same spans are redrawn at full width",
            ticks=zoom_ticks,
            used_tokens=None,
            used_tip="",
        ))

    legend_y = height - 18
    x = _MAP_LEFT
    for css, label in (("band authority", "authority"), ("band reference", "reference"), ("band target", "target (under review)")):
        out.append(f'<rect class="{css}" x="{x}" y="{legend_y - 10}" width="14" height="10"/>')
        out.append(f'<text class="legend" x="{x + 20}" y="{legend_y}">{_ea(label)}</text>')
        x += 40 + 7 * len(label)
    for css, label in (("arc cited", "cited"), ("arc relocated", "relocated")):
        out.append(
            f'<path class="{css}" d="M {x} {legend_y - 1} C {x + 6} {legend_y - 15} {x + 22} {legend_y - 15} {x + 28} {legend_y - 1}"/>'
        )
        out.append(f'<text class="legend" x="{x + 34}" y="{legend_y}">{_ea(label)}</text>')
        x += 54 + 7 * len(label)
    out.append(
        f'<text class="legend" x="{_MAP_RIGHT}" y="{legend_y}" text-anchor="end">'
        "byte distances exact \u00b7 token figures and positions estimated</text>"
    )
    out.append("</svg>")

    notes = [_ESTIMATE_RULE + " Positions on the map use the same density estimate."]
    if approximate:
        notes.append(
            "The corpus text is not in this directory, so arc ends are interpolated inside each file's byte span "
            "from the manifest. The byte distances printed on the findings are still the exact ones the checker measured."
        )
    if unplaced:
        notes.append(
            f"{unplaced:,} verified findings could not be placed on the map because no byte spans are recorded for their files."
        )
    out.extend(f'<p class="note">{_e(note)}</p>' for note in notes)
    return out


# ---------------------------------------------------------------------------
# 6. HTML: quote cards and page
# ---------------------------------------------------------------------------

def _context_window(lines: Sequence[str], start: int, end: int) -> list[tuple[int | None, str, bool]]:
    """(line number, text, is part of the match) for the match and CONTEXT_RADIUS lines on each side."""
    start = max(1, min(start, len(lines)))
    end = max(start, min(end, len(lines)))
    shown_end = min(end, start + _MAX_HIT_LINES_SHOWN - 1)
    first = max(1, start - CONTEXT_RADIUS)
    last = min(len(lines), shown_end + CONTEXT_RADIUS)
    out: list[tuple[int | None, str, bool]] = []
    for number in range(first, last + 1):
        if number == shown_end + 1 and shown_end < end:
            out.append((None, f"(the match continues to line {end}; the lines below follow line {shown_end})", False))
        text = lines[number - 1]
        if len(text) > _MAX_CONTEXT_LINE_CHARS:
            text = text[:_MAX_CONTEXT_LINE_CHARS] + " \u2026"
        out.append((number, text, start <= number <= shown_end))
    return out


def _html_context(inputs: _Inputs, data: Mapping[str, Any], side: str) -> list[str]:
    fid = data.get(f"{side}_file_resolved")
    start, end = data.get(f"{side}_line_actual"), data.get(f"{side}_line_end_actual")
    cited = data.get(f"{side}_line")
    if inputs.corpus_lines is None:
        return ['<p class="ctx-none">Context lines are not shown: the corpus text is not available for this report.</p>']
    lines = inputs.corpus_lines.get(fid) if isinstance(fid, str) else None
    if not lines:
        return ['<p class="ctx-none">Context lines are not shown: this file was not resolved in the corpus.</p>']
    if is_strict_int(start) and 1 <= start <= len(lines):
        caption = f"Corpus lines around the verified quote (\u00b1{CONTEXT_RADIUS} lines)"
        window = _context_window(lines, start, end if is_strict_int(end) else start)
        matched = True
    elif is_strict_int(cited) and 1 <= cited <= len(lines):
        caption = f"Corpus lines around the cited line {cited} (\u00b1{CONTEXT_RADIUS} lines). The quote was not verified here."
        window = _context_window(lines, cited, cited)
        matched = False
    else:
        return ['<p class="ctx-none">Context lines are not shown: there is no usable line for this side.</p>']
    out = ['<table class="ctx">', f"<caption>{_e(caption)}</caption>", "<tbody>"]
    for number, text, is_hit in window:
        if number is None:
            out.append(f'<tr class="gap"><td class="ln"></td><td class="tx">{_e(text)}</td></tr>')
            continue
        css = ("hit" if matched else "cite") if is_hit else "plain-line"
        out.append(f'<tr class="{css}"><td class="ln">{number}</td><td class="tx">{_e(text)}</td></tr>')
    out += ["</tbody>", "</table>"]
    return out


def _html_side(inputs: _Inputs, data: Mapping[str, Any], side: str) -> list[str]:
    file_text, line_text = _side_location(data, side)
    heading = "TARGET \u00b7 under review" if side == "target" else "AUTHORITY \u00b7 the final word"
    out = [
        f'<section class="side {side}">',
        f"<h4>{_e(heading)}</h4>",
        f'<p class="loc"><code>{_e(file_text)}</code> <span class="line">{_e(line_text)}</span> '
        f'<span class="check">check: {_e(_side_check(data, side))}</span></p>',
        f"<blockquote>{_e(data.get(f'{side}_quote'))}</blockquote>",
    ]
    out.extend(_html_context(inputs, data, side))
    out.append("</section>")
    return out


def _html_badges(row: _Row) -> str:
    badge, css = _verdict_badge(row)
    parts = [f'<span class="badge {css}">{_e(badge)}</span>']
    snap = _snap_badge(row)
    if snap is not None:
        parts.append(f'<span class="badge snap">{_e(snap[0])}</span>')
    return " ".join(parts)


def _html_card(inputs: _Inputs, row: _Row) -> list[str]:
    data = row.data
    verdict = _display_verdict(row)
    out = [f'<article class="card v-{verdict}" id="f{row.position}">']
    head = f'<h3><a class="anchor" href="#f{row.position}">#{_e(_row_number(row))}</a> {_html_badges(row)}'
    if row.kind in ("malformed", "unreadable"):
        out.append(head + "</h3>")
        if row.kind == "malformed":
            out.append(f'<p class="what">{_e(data.get("problem"))}</p>')
        out.append(f"<blockquote>{_e(_shorten(_text(data.get('raw')), 2000))}</blockquote>")
        if row.note:
            out.append(f'<p class="rownote">{_e(row.note)}</p>')
        out.append("</article>")
        return out

    out.append(head + f' <span class="conf">confidence: {_e(data.get("confidence")) or "unknown"}</span></h3>')
    out.append(f'<p class="what">{_e(data.get("what")) or "(no claim text)"}</p>')
    distance = _distance_parts(data)
    if distance is not None:
        out.append(
            f'<p class="dist">Distance between the two quotes: <b>{_e(distance[0])}</b> \u00b7 '
            f'<b class="est">{_e(distance[1])}</b> <span class="est-why">from whole-prompt token density, not an exact count</span></p>'
        )
    snap = _snap_badge(row)
    if snap is not None and snap[1]:
        out.append(f'<p class="snapline">SubQ Snap triage: {_e(snap[1])}</p>')
    out.append('<div class="sides">')
    out.extend(_html_side(inputs, data, "target"))
    out.extend(_html_side(inputs, data, "authority"))
    out.append("</div>")
    problems = data.get("problems")
    if isinstance(problems, list) and problems:
        out.append('<ul class="problems">')
        out.extend(f"<li>{_e(problem)}</li>" for problem in problems)
        out.append("</ul>")
    if row.kind == "merged":
        runs = data.get("runs") if isinstance(data.get("runs"), list) else []
        out.append(
            f'<p class="runs">Cited in {_e(_fmt_int(data.get("cited_in")))}, relocated in {_e(_fmt_int(data.get("relocated_in")))}, '
            f'verified in {_e(_fmt_int(data.get("verified_in")))} of {len(runs):,} runs: '
            + ", ".join(f"<code>{_e(run)}</code>" for run in runs) + "</p>"
        )
        claims = data.get("distinct_claims")
        if isinstance(claims, list) and len(claims) > 1:
            out.append("<details><summary>Distinct claims in this cluster</summary><ol>")
            out.extend(f"<li>{_e(claim)}</li>" for claim in claims)
            out.append("</ol></details>")
        members = data.get("members")
        if isinstance(members, list) and members:
            out.append("<details><summary>Member findings by run</summary>")
            out.append('<table class="members"><thead><tr><th>Run</th><th>#</th><th>Verdict</th><th>Target check</th><th>Authority check</th></tr></thead><tbody>')
            for index, member in enumerate(members):
                member = member if isinstance(member, Mapping) else {}
                run = runs[index] if index < len(runs) else ""
                out.append(
                    f"<tr><td>{_e(run)}</td><td>{_e(member.get('n'))}</td><td>{_e(member.get('verdict'))}</td>"
                    f"<td>{_e(_side_check(member, 'target'))}</td><td>{_e(_side_check(member, 'authority'))}</td></tr>"
                )
            out.append("</tbody></table></details>")
    if row.note:
        out.append(f'<p class="rownote">{_e(row.note)}</p>')
    out.append("</article>")
    return out


def _html_index(inputs: _Inputs) -> list[str]:
    out = [
        '<table class="index">',
        "<thead><tr><th>#</th><th>Verdict</th><th>Target</th><th>Authority</th>"
        "<th>Distance, bytes (exact)</th><th>Distance, tokens (estimate)</th></tr></thead>",
        "<tbody>",
    ]
    for row in inputs.rows:
        data = row.data
        if row.kind in ("malformed", "unreadable"):
            target = authority = ""
        else:
            target = " ".join(_side_location(data, "target"))
            authority = " ".join(_side_location(data, "authority"))
        d_bytes = f"{data['distance_bytes']:,}" if is_strict_int(data.get("distance_bytes")) else ""
        d_tokens = f"~{data['distance_tokens']:,} (estimate)" if is_strict_int(data.get("distance_tokens")) else ""
        out.append(
            f'<tr><td><a href="#f{row.position}">#{_e(_row_number(row))}</a></td><td>{_html_badges(row)}</td>'
            f"<td>{_e(target)}</td><td>{_e(authority)}</td><td class=\"num\">{_e(d_bytes)}</td><td class=\"num\">{_e(d_tokens)}</td></tr>"
        )
    out += ["</tbody>", "</table>"]
    return out


_CSS = """
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; padding: 24px; background: #0a1430; color: #e7ecfb;
  font: 15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif; }
main, header, footer { max-width: 1180px; margin: 0 auto; }
h1 { font-size: 26px; margin: 0 0 6px; }
h2 { font-size: 19px; margin: 34px 0 12px; border-bottom: 1px solid #263a6e; padding-bottom: 6px; }
h3 { font-size: 16px; margin: 0 0 8px; }
h4 { font-size: 12px; letter-spacing: 0.08em; margin: 0 0 6px; }
a { color: #8fb8ff; }
code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; font-size: 13px; overflow-wrap: anywhere; }
.sub { color: #a9b7de; margin: 0 0 4px; }
.planted { background: #4a1220; border: 2px solid #ff6b7d; color: #ffe3e7; padding: 12px 16px; border-radius: 8px;
  font-weight: 700; margin: 16px 0; }
.warnings { background: #33290d; border: 1px solid #c9a227; border-radius: 8px; padding: 10px 16px 10px 34px; }
.facts { list-style: none; padding: 0; margin: 12px 0; }
.facts li { margin: 2px 0; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: 5px 8px; border-bottom: 1px solid #1f3160; vertical-align: top; }
th { color: #a9b7de; font-weight: 600; font-size: 13px; }
td.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
tr.total td { font-weight: 700; border-top: 2px solid #3a5399; }
.note { color: #a9b7de; font-size: 13px; margin: 8px 0 0; }
.spanmap { width: 100%; height: auto; display: block; }
.spanmap .map-bg { fill: #0f1d44; stroke: #263a6e; }
.spanmap text { fill: #e7ecfb; font: 12px system-ui, sans-serif; }
.spanmap .map-title { font-size: 17px; font-weight: 700; }
.spanmap .used-label, .spanmap .tick-label, .spanmap .legend { fill: #a9b7de; }
.spanmap .window { fill: #0a1430; stroke: #3a5399; stroke-dasharray: 4 3; }
.spanmap .used { fill: #1b2c5c; }
.spanmap .tick { stroke: #3a5399; }
.spanmap .band.authority { fill: #f2c14e; }
.spanmap .band.reference { fill: #7f8db3; }
.spanmap .band.target { fill: #37c8b5; }
.spanmap .band-label { fill: #0a1430; font-weight: 700; font-size: 11px; }
.spanmap .arc { fill: none; stroke-width: 2; opacity: 0.85; }
.spanmap .arc.cited { stroke: #5fe08c; }
.spanmap .arc.relocated { stroke: #ffb454; stroke-dasharray: 6 4; }
.spanmap .arc-link:hover .arc, .spanmap .arc-link:focus .arc { stroke-width: 4; opacity: 1; }
.spanmap .end.authority { fill: #f2c14e; stroke: #0a1430; }
.spanmap .end.target { fill: #37c8b5; stroke: #0a1430; }
.spanmap .arc-label { font-size: 11px; paint-order: stroke; stroke: #0f1d44; stroke-width: 3px; stroke-linejoin: round; }
.spanmap .callout { fill: #a9b7de; }
.spanmap .callout-line { fill: none; stroke: #7f8db3; }
.spanmap .map-empty { fill: #a9b7de; font-size: 14px; }
.card { background: #101f4a; border: 1px solid #263a6e; border-left: 5px solid #7f8db3; border-radius: 8px;
  padding: 14px 16px; margin: 16px 0; }
.card.v-cited { border-left-color: #5fe08c; }
.card.v-relocated { border-left-color: #ffb454; }
.card.v-failed { border-left-color: #ff6b7d; }
.card:target { outline: 2px solid #8fb8ff; }
.anchor { text-decoration: none; margin-right: 6px; }
.badge { display: inline-block; font: 600 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  padding: 2px 6px; border-radius: 4px; border: 1px solid; overflow-wrap: anywhere; }
.badge.ok { color: #5fe08c; border-color: #2f7a4b; background: #0d2a1f; }
.badge.moved { color: #ffb454; border-color: #8a5f24; background: #2c200d; }
.badge.bad { color: #ff8b98; border-color: #8a2f3b; background: #2c0f15; }
.badge.plain { color: #c7d2f2; border-color: #4b5f99; background: #16275a; }
.badge.snap { color: #c9a8ff; border-color: #6a4fb0; background: #1f1646; }
.conf { color: #a9b7de; font-size: 13px; font-weight: 400; margin-left: 6px; }
.what { margin: 6px 0 8px; }
.dist { margin: 0 0 10px; color: #c7d2f2; }
.dist .est-why, .snapline, .runs, .rownote { color: #a9b7de; font-size: 13px; }
.rownote { border-top: 1px dashed #3a5399; padding-top: 6px; }
.sides { display: grid; grid-template-columns: 1fr 1fr; gap: 14px; }
@media (max-width: 860px) { .sides { grid-template-columns: 1fr; } }
.side { background: #0a1736; border: 1px solid #1f3160; border-radius: 6px; padding: 10px 12px; min-width: 0; }
.side.target h4 { color: #37c8b5; }
.side.authority h4 { color: #f2c14e; }
.loc { margin: 0 0 6px; font-size: 13px; }
.loc .line, .loc .check { color: #a9b7de; margin-left: 6px; }
blockquote { margin: 0 0 8px; padding: 8px 10px; border-left: 3px solid #4b5f99; background: #0f1d44;
  white-space: pre-wrap; overflow-wrap: anywhere; }
.ctx { font: 12px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; table-layout: fixed; }
.ctx caption { caption-side: top; text-align: left; color: #a9b7de; font: 12px system-ui, sans-serif; padding-bottom: 4px; }
.ctx td { border: 0; padding: 0 6px; white-space: pre-wrap; overflow-wrap: anywhere; }
.ctx .ln { width: 58px; text-align: right; color: #6f80b3; user-select: none; }
.ctx tr.hit td { background: #153a2c; }
.ctx tr.hit .ln { color: #5fe08c; }
.ctx tr.cite td { background: #3a1820; }
.ctx tr.gap td { color: #a9b7de; font-style: italic; }
.ctx-none { color: #a9b7de; font-size: 13px; margin: 0; }
.problems { margin: 10px 0 0; color: #ffc9cf; }
details { margin-top: 8px; }
summary { cursor: pointer; color: #8fb8ff; }
footer { color: #a9b7de; font-size: 12px; margin-top: 34px; }
"""


def _html_document(inputs: _Inputs) -> str:
    title = _title(inputs)
    out = [
        "<!DOCTYPE html>",
        '<html lang="en">',
        "<head>",
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; style-src 'unsafe-inline'; "
        "base-uri 'none'; form-action 'none'\">",
        '<meta name="referrer" content="no-referrer">',
        f"<title>driftread report: {_ea(title)}</title>",
        f"<style>{_CSS}</style>",
        "</head>",
        "<body>",
        "<header>",
        f"<h1>driftread report: {_e(title)}</h1>",
        f'<p class="sub">{_e(_findings_summary(inputs))}</p>',
    ]
    plants = _plants(inputs)
    if plants:
        out.append(f'<p class="planted" role="alert">WARNING: {_e(_plant_warning(plants))}</p>')
    if inputs.warnings:
        out.append('<ul class="warnings">')
        out.extend(f"<li>{_e(warning)}</li>" for warning in inputs.warnings)
        out.append("</ul>")
    out.append("</header>")
    out.append("<main>")

    out.append('<section id="span-map">')
    out.append("<h2>Context span map</h2>")
    out.extend(_span_map(inputs))
    out.append("</section>")

    out.append('<section id="corpus">')
    out.append("<h2>Corpus and runs</h2>")
    if inputs.manifest is not None:
        out.append(f'<p class="sub">{_e(_corpus_summary(inputs))}</p>')
        out.append('<table class="sections"><thead><tr><th>Section</th><th>Role</th><th>Source</th><th>Commit</th><th>Files</th></tr></thead><tbody>')
        for sec in _sections(inputs):
            out.append(
                f"<tr><td>{_e(sec['name'])}</td><td>{_e(sec['role'])}</td><td>{_e(sec['source'])}</td>"
                f"<td><code>{_e(sec['commit'][:12])}</code></td><td class=\"num\">{sec['files']:,}</td></tr>"
            )
        out.append("</tbody></table>")
    body, total = _telemetry_table(inputs)
    if body:
        out.append('<table class="runs-table"><thead><tr>' + "".join(f"<th>{_e(cell)}</th>" for cell in _TELEMETRY_HEAD) + "</tr></thead><tbody>")
        for cells in body:
            out.append("<tr>" + "".join(f"<td>{_e(cell)}</td>" for cell in cells) + "</tr>")
        if total:
            out.append('<tr class="total">' + "".join(f"<td>{_e(cell)}</td>" for cell in total) + "</tr>")
        out.append("</tbody></table>")
        out.append('<p class="note">Token counts are the ones the API reported. Cost is a list-price estimate.</p>')
    elif inputs.merged:
        out.append('<p class="note">Per-run token and cost totals are not available: the input run directories were not found.</p>')
    out.append("</section>")

    out.append('<section id="findings">')
    out.append("<h2>Findings</h2>")
    if inputs.rows:
        out.extend(_html_index(inputs))
        for row in inputs.rows:
            out.extend(_html_card(inputs, row))
    else:
        out.append('<p class="sub">No findings.</p>')
    out.append("</section>")
    out.append("</main>")
    out.append(f"<footer><p>{_e(_ESTIMATE_RULE)} This file is self-contained: it loads nothing and runs no script.</p></footer>")
    out.append("</body>")
    out.append("</html>")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------
# 7. Public entry points
# ---------------------------------------------------------------------------

def build_markdown_report(run_dir: Any, *, run_dirs: Mapping[str, Any] | Sequence[Any] | None = None) -> str:
    """Return the Markdown report for `run_dir` (single run or merged directory) without writing it."""
    return _markdown(_load_inputs(run_dir, run_dirs))


def build_html_report(run_dir: Any, *, run_dirs: Mapping[str, Any] | Sequence[Any] | None = None) -> str:
    """Return the standalone HTML report for `run_dir` without writing it."""
    return _html_document(_load_inputs(run_dir, run_dirs))


def _write_text(path: str, text: str) -> str:
    tmp_path = path + ".tmp"
    with open(tmp_path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.replace(tmp_path, path)
    return path


def render_markdown_report(
    run_dir: Any,
    *,
    run_dirs: Mapping[str, Any] | Sequence[Any] | None = None,
    out_path: Any = None,
) -> str:
    """Write `DIR/report.md` (or `out_path`) and return the path written.

    `run_dirs` names the input run directories of a merged report (a sequence of paths, or a
    `{label: path}` mapping) so per-run token and cost totals can be aggregated. Without it the
    renderer looks for the recorded run labels next to `run_dir`.
    Raises FileNotFoundError when `findings.json` is missing and RenderError on unreadable input.
    """
    run_dir = os.fspath(run_dir)
    text = build_markdown_report(run_dir, run_dirs=run_dirs)
    return _write_text(os.fspath(out_path) if out_path is not None else os.path.join(run_dir, REPORT_MD_NAME), text)


def render_html_report(
    run_dir: Any,
    *,
    run_dirs: Mapping[str, Any] | Sequence[Any] | None = None,
    out_path: Any = None,
) -> str:
    """Write the standalone zero-CDN `DIR/report.html` (or `out_path`) and return the path written.

    Raises FileNotFoundError when `findings.json` is missing and RenderError on unreadable input;
    the `html` subcommand maps either to exit code 1.
    """
    run_dir = os.fspath(run_dir)
    text = build_html_report(run_dir, run_dirs=run_dirs)
    return _write_text(os.fspath(out_path) if out_path is not None else os.path.join(run_dir, REPORT_HTML_NAME), text)


def html_command(run_dir: Any, *, stdout: Any = None, stderr: Any = None) -> int:
    """Body of `driftread html DIR`: 0 when report.html was written, 1 on a missing or bad input."""
    try:
        path = render_html_report(run_dir)
    except (OSError, ValueError) as exc:
        print(f"driftread html: {exc}", file=stderr if stderr is not None else sys.stderr)
        return 1
    print(f"wrote {path}", file=stdout if stdout is not None else sys.stdout)
    return 0


# ---------------------------------------------------------------------------
# 8. SARIF 2.1.0 and GitHub workflow annotations (Team Duet, WP-09, stretch #3)
# ---------------------------------------------------------------------------
#
# Appended by Team Duet (T-0003). Everything above this banner is Duet's delivered code, byte-unchanged.
#
# Public entry points:
#
#   build_sarif(run_dir, *, run_dirs=None) -> dict                                   returns the SARIF log
#   render_sarif(run_dir, *, run_dirs=None, out_path=None) -> str                    writes DIR/findings.sarif.json
#   build_github_annotations(run_dir, *, run_dirs=None) -> list[str]                 returns the command lines
#   emit_github_annotations(run_dir, *, run_dirs=None, stdout=None) -> list[str]     prints and returns them
#
# Inputs are loaded exactly as the Markdown and HTML reports load them (`_load_inputs`), and the error convention
# is the same: a missing findings.json raises FileNotFoundError, unreadable input raises RenderError.
#
# Which findings are emitted (doc 01, section 6.2): a row whose `verified_quote` is the boolean True AND that
# passed the frozen contract check in this render (`_Row.state == "validated"`, which includes v1 rows upgraded
# in memory). A row recorded without a manifest, or failing the contract check, is never emitted, for the same
# reason the reports never print VERIFIED for it.

import urllib.parse  # noqa: E402  (kept inside the appended section so Duet's import block stays byte-unchanged)

SARIF_NAME = "findings.sarif.json"
SARIF_VERSION = "2.1.0"
SARIF_SCHEMA_URI = "https://json.schemastore.org/sarif-2.1.0.json"
SARIF_TOOL_NAME = "driftread"
SARIF_DEFAULT_RULE_ID = "driftread/contradiction"
SARIF_AUTHORITY_PREFIX = "Contradicted authority rule: "
SARIF_LEVELS = {"high": "error", "medium": "warning", "low": "note"}

# RFC 3986 characters that may stay literal in a relative path reference; everything else is percent-encoded.
_URI_SAFE = "/-._~!$&'()*+,;=:@"


def _sarif_emittable(row: _Row) -> bool:
    return row.state == "validated" and row.data.get("verified_quote") is True


def _manifest_relpaths(manifest: Mapping[str, Any] | None) -> dict[str, str]:
    """{file id ("SECTION/path"): repo_relpath} from the manifest, tolerant of damaged entries."""
    out: dict[str, str] = {}
    raw_sections = manifest.get("sections") if isinstance(manifest, Mapping) else None
    if not isinstance(raw_sections, list):
        return out
    for sec in raw_sections:
        files = sec.get("files") if isinstance(sec, Mapping) else None
        if not isinstance(files, list):
            continue
        for entry in files:
            if not isinstance(entry, Mapping):
                continue
            fid, rel = entry.get("file"), entry.get("repo_relpath")
            if isinstance(fid, str) and isinstance(rel, str) and rel:
                out[fid] = rel
    return out


def _sarif_relpath(file_id: Any, relpaths: Mapping[str, str]) -> str | None:
    """Repo-relative path for a corpus file id: the manifest's repo_relpath, else the id with `SECTION/` stripped."""
    if not isinstance(file_id, str) or not file_id:
        return None
    rel = relpaths.get(file_id)
    if rel is None:
        rel = file_id.split("/", 1)[1] if "/" in file_id else file_id
    rel = rel.replace("\\", "/").lstrip("/")
    return rel or None


def _sarif_uri(file_id: Any, relpaths: Mapping[str, str]) -> str | None:
    """The repo-relative path as a SARIF URI reference (percent-encoded only where RFC 3986 requires it)."""
    rel = _sarif_relpath(file_id, relpaths)
    return urllib.parse.quote(rel, safe=_URI_SAFE) if rel is not None else None


def _sarif_region(data: Mapping[str, Any], side: str) -> dict[str, Any] | None:
    start, end = data.get(f"{side}_line_actual"), data.get(f"{side}_line_end_actual")
    if not is_strict_int(start) or start < 1:
        return None
    return {"startLine": start, "endLine": end if is_strict_int(end) and end >= start else start}


def _sarif_rule_id(data: Mapping[str, Any]) -> str:
    snap = data.get("snap_triage")
    if isinstance(snap, Mapping):
        cls = snap.get("classification")
        if isinstance(cls, str) and cls.strip():
            return cls
    return SARIF_DEFAULT_RULE_ID


def _sarif_level(data: Mapping[str, Any]) -> str:
    confidence = data.get("confidence")
    return SARIF_LEVELS.get(confidence, "warning") if isinstance(confidence, str) else "warning"


def _sarif_message(row: _Row) -> str:
    what = row.data.get("what")
    if isinstance(what, str) and what.strip():
        return what
    return f"driftread finding {_row_number(row)}"


def _sarif_result(row: _Row, relpaths: Mapping[str, str]) -> dict[str, Any] | None:
    data = row.data
    uri = _sarif_uri(data.get("target_file_resolved"), relpaths)
    region = _sarif_region(data, "target")
    if uri is None or region is None:
        return None
    quote = data.get("target_quote")
    if isinstance(quote, str):
        region["snippet"] = {"text": quote}
    result: dict[str, Any] = {
        "ruleId": _sarif_rule_id(data),
        "level": _sarif_level(data),
        "message": {"text": _sarif_message(row)},
        "locations": [{"physicalLocation": {"artifactLocation": {"uri": uri}, "region": region}}],
    }
    a_uri = _sarif_uri(data.get("authority_file_resolved"), relpaths)
    a_region = _sarif_region(data, "authority")
    if a_uri is not None and a_region is not None:
        a_quote = data.get("authority_quote")
        result["relatedLocations"] = [{
            "physicalLocation": {"artifactLocation": {"uri": a_uri}, "region": a_region},
            "message": {"text": SARIF_AUTHORITY_PREFIX + (a_quote if isinstance(a_quote, str) else "")},
        }]
    return result


def _sarif_log(inputs: _Inputs) -> dict[str, Any]:
    relpaths = _manifest_relpaths(inputs.manifest)
    results = []
    for row in inputs.rows:
        if not _sarif_emittable(row):
            continue
        result = _sarif_result(row, relpaths)
        if result is not None:
            results.append(result)
    return {
        "$schema": SARIF_SCHEMA_URI,
        "version": SARIF_VERSION,
        "runs": [{
            "tool": {"driver": {"name": SARIF_TOOL_NAME}},
            "results": results,
        }],
    }


def build_sarif(run_dir: Any, *, run_dirs: Mapping[str, Any] | Sequence[Any] | None = None) -> dict[str, Any]:
    """Return the SARIF 2.1.0 log for `run_dir` (single run or merged directory) without writing it."""
    return _sarif_log(_load_inputs(run_dir, run_dirs))


def render_sarif(
    run_dir: Any,
    *,
    run_dirs: Mapping[str, Any] | Sequence[Any] | None = None,
    out_path: Any = None,
) -> str:
    """Write `DIR/findings.sarif.json` (or `out_path`) and return the path written (doc 01, section 6.2).

    One SARIF result per finding with `verified_quote == True` that passed the frozen contract check in this
    render. Raises FileNotFoundError when `findings.json` is missing and RenderError on unreadable input.
    """
    run_dir = os.fspath(run_dir)
    log = build_sarif(run_dir, run_dirs=run_dirs)
    text = json.dumps(log, ensure_ascii=True, indent=2) + "\n"
    return _write_text(os.fspath(out_path) if out_path is not None else os.path.join(run_dir, SARIF_NAME), text)


def _gh_escape_data(value: str) -> str:
    """GitHub workflow-command escaping for the message: `%`, CR and LF."""
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _gh_escape_property(value: str) -> str:
    """GitHub workflow-command escaping for a property value: the data escapes plus `:` and `,`."""
    return _gh_escape_data(value).replace(":", "%3A").replace(",", "%2C")


def _gh_clean(value: str) -> str:
    """Drop control (tab and newline stay), surrogate and bidi-override characters, as the reports do."""
    return _UNSAFE_CHARS_RE.sub("\ufffd", value)


def _gh_annotation(row: _Row, relpaths: Mapping[str, str]) -> str | None:
    data = row.data
    path = _sarif_relpath(data.get("target_file_resolved"), relpaths)
    region = _sarif_region(data, "target")
    if path is None or region is None:
        return None
    props = [f"file={_gh_escape_property(_gh_clean(path))}", f"line={region['startLine']}"]
    if region["endLine"] != region["startLine"]:
        props.append(f"endLine={region['endLine']}")
    message = _sarif_message(row)
    a_path = _sarif_relpath(data.get("authority_file_resolved"), relpaths)
    a_region = _sarif_region(data, "authority")
    a_quote = data.get("authority_quote")
    if a_path is not None and a_region is not None and isinstance(a_quote, str):
        a_lines = f"{a_region['startLine']}" if a_region["endLine"] == a_region["startLine"] else (
            f"{a_region['startLine']}-{a_region['endLine']}"
        )
        message += f"\n{SARIF_AUTHORITY_PREFIX}{a_quote} ({a_path} l.{a_lines})"
    return f"::warning {','.join(props)}::{_gh_escape_data(_gh_clean(message))}"


def build_github_annotations(run_dir: Any, *, run_dirs: Mapping[str, Any] | Sequence[Any] | None = None) -> list[str]:
    """Return one `::warning ...::` workflow-command line per finding that `render_sarif` would emit."""
    inputs = _load_inputs(run_dir, run_dirs)
    relpaths = _manifest_relpaths(inputs.manifest)
    lines = []
    for row in inputs.rows:
        if not _sarif_emittable(row):
            continue
        line = _gh_annotation(row, relpaths)
        if line is not None:
            lines.append(line)
    return lines


def emit_github_annotations(
    run_dir: Any,
    *,
    run_dirs: Mapping[str, Any] | Sequence[Any] | None = None,
    stdout: Any = None,
) -> list[str]:
    """Print GitHub workflow annotations for the verified findings to `stdout` (default sys.stdout); return them.

    Doc 01 specifies no escaping, so the standard workflow-command scheme is used: in the message `%`, CR, LF
    become `%25`, `%0D`, `%0A`; property values also escape `:` and `,` as `%3A` and `%2C`.
    Raises FileNotFoundError when `findings.json` is missing and RenderError on unreadable input.
    """
    lines = build_github_annotations(run_dir, run_dirs=run_dirs)
    out = stdout if stdout is not None else sys.stdout
    for line in lines:
        print(line, file=out)
    return lines


__all__ += [
    "SARIF_NAME",
    "build_github_annotations",
    "build_sarif",
    "emit_github_annotations",
    "render_sarif",
]
