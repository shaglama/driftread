#!/usr/bin/env python3
"""driftlib/verify.py — 3-Tier Mechanical Quote Verifier for driftread v2 (Track C).

Implements:
  - BUG-03: Blank-line-safe `_File` carrying 1-based `(start_line, end_line)` spans
    and per-line UTF-8 byte offsets from `corpus.prefix.md` / `corpus.md`.
  - BUG-02 (parser half): Scored `_parse` unwrapping `{"findings": [...]}` and
    fenced JSON blocks while ignoring prose bracket citations like `Note [1]:`.
  - BUG-06: File-first `_locate` resolving filenames before quote-length checks
    and supporting `8..11`-char `short-exact` matches within `+-1` line.
  - BUG-07: Closed string-range / prefix line parsing (`parse_cited_line`) and
    span-aware line offsets (`line_offset`), erasing past-EOF citations (`cited > n_lines`)
    to `None` on resolved files per Governing Rulings 1 & 2.
  - BUG-13: `markup` normalization tier stripping rST roles, Markdown links, and
    inline HTML tags (`loose:markup`).
  - BUG-16 (verdict half): 3-tier verdicts (`cited`, `relocated`, `failed`),
    `===== CONT: ... =====` breadcrumb stripping in `_load`, exact UTF-8
    `distance_bytes`, whole-prompt density `distance_tokens` estimates, and
    `validate_checked_finding_v2_invariants(..., section_roles=..., corpus_lines=...)`
    with `verify_side_against_corpus_lines` provenance enforcement.

Python 3.11+ standard library only.
"""
from __future__ import annotations

import bisect
from collections.abc import Mapping, Sequence
import hashlib
import inspect
import importlib
import json
import os
import re
import sys
from typing import Any

if __package__:
    from . import contracts as _contracts
else:  # pragma: no cover - standalone spec_from_file_location loader support
    import importlib.util as _importlib_util
    import pathlib as _pathlib

    if "driftlib.contracts" in sys.modules:
        _contracts = sys.modules["driftlib.contracts"]
    elif "contracts" in sys.modules:
        _contracts = sys.modules["contracts"]
    else:
        _cpath = _pathlib.Path(__file__).resolve().with_name("contracts.py")
        _cspec = _importlib_util.spec_from_file_location("driftlib.contracts", _cpath)
        if _cspec is None or _cspec.loader is None:
            raise ImportError(f"Unable to load frozen contracts from {_cpath}")
        _contracts = _importlib_util.module_from_spec(_cspec)
        sys.modules["driftlib.contracts"] = _contracts
        _cspec.loader.exec_module(_contracts)

CHECK_STATUSES = _contracts.CHECK_STATUSES
CONFIDENCES = _contracts.CONFIDENCES
EXACT_LINE_TOLERANCE = _contracts.EXACT_LINE_TOLERANCE
EXACT_SHORT_LINE_FLOOR = _contracts.EXACT_SHORT_LINE_FLOOR
HOW_TAGS = _contracts.HOW_TAGS
MIN_QUOTE_NORM_CHARS = _contracts.MIN_QUOTE_NORM_CHARS
NEAR_LINE_TOLERANCE = _contracts.NEAR_LINE_TOLERANCE
QUOTE_NORM_MODES = _contracts.QUOTE_NORM_MODES
RELOCATED_MIN_QUOTE_CHARS = _contracts.RELOCATED_MIN_QUOTE_CHARS
SHORT_QUOTE_LINE_TOLERANCE = _contracts.SHORT_QUOTE_LINE_TOLERANCE
VERDICTS = _contracts.VERDICTS

CheckStatus = _contracts.CheckStatus
LocateResult = _contracts.LocateResult
QuoteNormMode = _contracts.QuoteNormMode
Verdict = _contracts.Verdict

classify_quote_match = _contracts.classify_quote_match
compute_expected_verdict = _contracts.compute_expected_verdict
estimate_token_distance = _contracts.estimate_token_distance
find_quote_spans_in_lines = _contracts.find_quote_spans_in_lines
format_how_tags = _contracts.format_how_tags
index_corpus_file_lines = _contracts.index_corpus_file_lines
index_corpus_line_byte_offsets = _contracts.index_corpus_line_byte_offsets
is_strict_int = _contracts.is_strict_int
is_valid_nonplaceholder_sha256 = _contracts.is_valid_nonplaceholder_sha256
line_offset = _contracts.line_offset
match_corpus_file_candidates = _contracts.match_corpus_file_candidates
normalize_quote = _contracts.normalize_quote
parse_cited_line = _contracts.parse_cited_line
resolve_corpus_file = _contracts.resolve_corpus_file
section_roles_from_manifest = _contracts.section_roles_from_manifest
strip_echoed_line_prefix = _contracts.strip_echoed_line_prefix
validate_checked_finding_v2_invariants = _contracts.validate_checked_finding_v2_invariants
verify_side_against_corpus_lines = _contracts.verify_side_against_corpus_lines

_FINDING_KEYS: frozenset[str] = frozenset(
    {
        "target_file",
        "target_line",
        "target_quote",
        "authority_file",
        "authority_line",
        "authority_quote",
        "what",
        "confidence",
    }
)

_FENCED_BLOCK_RE = re.compile(r"```(?:[a-zA-Z0-9_+-]+)?[ \t]*\r?\n?(.*?)```", re.DOTALL)


def _read_utf8(path: str | os.PathLike[str]) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def _write_utf8(path: str | os.PathLike[str], text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


def _write_json(path: str | os.PathLike[str], obj: Any) -> None:
    _write_utf8(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def _as_int(raw_line: Any) -> int | None:
    """Parse a positive 1-based cited line or closed ascending range/prefix string (`BUG-07`)."""
    return parse_cited_line(raw_line)


class _File:
    """One corpus file with blank-line-safe normalized haystacks, `(start, end)` spans, and byte offsets."""

    def __init__(
        self,
        lines: Sequence[str],
        byte_offsets: Sequence[int] | None = None,
    ) -> None:
        if isinstance(lines, (str, bytes)) or not isinstance(lines, Sequence):
            raise ValueError("lines must be a sequence of strings")
        cleaned_lines = list(lines)
        if any(not isinstance(ln, str) for ln in cleaned_lines):
            raise ValueError("every line in _File must be a string")
        self.lines: list[str] = cleaned_lines

        if byte_offsets is not None:
            if isinstance(byte_offsets, (str, bytes)) or not isinstance(byte_offsets, Sequence):
                raise ValueError("byte_offsets must be a sequence of non-negative integers or None")
            cleaned_offsets = list(byte_offsets)
            if len(cleaned_offsets) != len(self.lines):
                raise ValueError(
                    f"byte_offsets length ({len(cleaned_offsets)}) does not match lines length ({len(self.lines)})"
                )
            if any(not is_strict_int(off) or off < 0 for off in cleaned_offsets):
                raise ValueError("every entry in byte_offsets must be a non-negative strict integer")
            self.byte_offsets: list[int] | None = cleaned_offsets
        else:
            self.byte_offsets = None

        self._index_cache: dict[QuoteNormMode, tuple[str, list[int], list[int], list[int]]] = {}

    def __len__(self) -> int:
        return len(self.lines)

    def line_byte_offset(self, line_1: int) -> int | None:
        """Return 0-based UTF-8 byte offset of 1-based `line_1`, or `None` if offsets were not indexed."""
        if not is_strict_int(line_1) or not (1 <= line_1 <= len(self.lines)):
            raise ValueError(f"line_1 ({line_1!r}) out of bounds 1..{len(self.lines)}")
        if self.byte_offsets is None:
            return None
        return self.byte_offsets[line_1 - 1]

    @staticmethod
    def _resolve_mode(loose: bool | QuoteNormMode = False) -> QuoteNormMode:
        if isinstance(loose, bool):
            return "loose" if loose else "strict"
        if isinstance(loose, str) and loose in QUOTE_NORM_MODES:
            return loose  # type: ignore[return-value]
        raise ValueError(f"Unsupported normalization mode {loose!r}; expected bool or one of {QUOTE_NORM_MODES}")

    def _get_index(self, mode: QuoteNormMode) -> tuple[str, list[int], list[int], list[int]]:
        cached = self._index_cache.get(mode)
        if cached is not None:
            return cached

        parts: list[str] = []
        starts: list[int] = []
        ends: list[int] = []
        lnos: list[int] = []
        cursor = 0
        for idx, raw_ln in enumerate(self.lines, 1):
            ln_norm = normalize_quote(raw_ln, mode)
            if not ln_norm:
                continue
            if parts:
                cursor += 1
            start_c = cursor
            end_c = cursor + len(ln_norm)
            parts.append(ln_norm)
            starts.append(start_c)
            ends.append(end_c)
            lnos.append(idx)
            cursor = end_c

        built = (" ".join(parts), starts, ends, lnos)
        self._index_cache[mode] = built
        return built

    def find(self, quote: str, loose: bool | QuoteNormMode = False) -> list[tuple[int, int]]:
        """Find all 1-based `(start_line, end_line)` occurrences matching `quote` under `loose` / tier mode.

        Produces identical `(start_line, end_line)` occurrence lists to
        `driftlib.contracts.find_quote_spans_in_lines(self.lines, quote, mode)`.
        """
        if not isinstance(quote, str):
            raise ValueError(f"quote must be a string (got {quote!r})")
        mode = self._resolve_mode(loose)
        q_norm = normalize_quote(strip_echoed_line_prefix(quote), mode)
        if not q_norm:
            return []
        hay, starts, ends, lnos = self._get_index(mode)
        if not hay:
            return []

        spans: list[tuple[int, int]] = []
        pos = hay.find(q_norm)
        q_len = len(q_norm)
        while pos != -1:
            end_pos = pos + q_len - 1
            s_line = lnos[bisect.bisect_right(ends, pos)]
            e_line = lnos[bisect.bisect_right(starts, end_pos) - 1]
            spans.append((s_line, e_line))
            pos = hay.find(q_norm, pos + 1)
        return spans


def _load(dir_: str | os.PathLike[str]) -> dict[str, _File]:
    """Load corpus files and per-line UTF-8 byte offsets from `DIR/corpus.prefix.md` (or `DIR/corpus.md`).

    Strips periodic `===== CONT: ... =====` continuation breadcrumbs and stops at `##### END #####`
    via `index_corpus_file_lines` and `index_corpus_line_byte_offsets`.
    """
    prefix_path = os.path.join(dir_, "corpus.prefix.md")
    corpus_path = os.path.join(dir_, "corpus.md")
    source_path = prefix_path if os.path.exists(prefix_path) else corpus_path
    text = _read_utf8(source_path)
    lines_by_file = index_corpus_file_lines(text)
    offsets_by_file = index_corpus_line_byte_offsets(text)
    return {
        fid: _File(flines, byte_offsets=offsets_by_file[fid])
        for fid, flines in lines_by_file.items()
    }


def _entry_lines(entry: _File | Sequence[str]) -> Sequence[str]:
    if isinstance(entry, _File):
        return entry.lines
    if isinstance(entry, (str, bytes)) or not isinstance(entry, Sequence):
        raise ValueError("files mapping values must be _File instances or sequences of line strings")
    return entry


def _entry_find(entry: _File | Sequence[str], raw_quote: str, mode: QuoteNormMode) -> list[tuple[int, int]]:
    if isinstance(entry, _File):
        return entry.find(raw_quote, mode)
    return find_quote_spans_in_lines(_entry_lines(entry), raw_quote, mode)


def _locate(
    files: Mapping[str, _File | Sequence[str]],
    fname: str | None,
    line: Any,
    quote: str | None,
) -> LocateResult:
    """Locate `quote` in `files` using file-first resolution, 3-tier normalization, and unified v2 bounds.

    Governing Rulings 1 & 2:
      - `cited = parse_cited_line(line)` extracts the positive 1-based start line (or `None`);
        range upper endpoints exceeding `n_lines` do not fail live `verify.py` in Phase 1.
      - On a resolved file of `n_lines = len(files[resolved_file])`, a raw citation past EOF
        (`cited > n_lines`) is erased to `cited = None` and follows the `cited is None` branch
        of `classify_quote_match` (`"relocated"` iff `L >= 20` and `len(hits) == 1`, else
        `"too short"`, `"not found"`, or `"bad line"`).
    """
    if not isinstance(files, Mapping):
        raise ValueError("files must be a mapping of file IDs to _File or line sequences")
    raw_file = "" if fname is None else fname
    if not isinstance(raw_file, str):
        raise ValueError(f"fname must be a string or None (got {fname!r})")
    raw_quote = "" if quote is None else quote
    if not isinstance(raw_quote, str):
        raise ValueError(f"quote must be a string or None (got {quote!r})")

    cited = parse_cited_line(line)
    q_norm_len = len(normalize_quote(strip_echoed_line_prefix(raw_quote), "loose"))

    # 1. Resolve file FIRST (BUG-06) — mirrors `contracts.resolve_corpus_file` using cached `_File` indices.
    cands = match_corpus_file_candidates(files, raw_file)
    if len(cands) == 1:
        resolved_file = cands[0]
        base_how: tuple[str, ...] = ()
    else:
        fail_status: CheckStatus = "ambiguous file" if cands else "no such file"
        if q_norm_len < MIN_QUOTE_NORM_CHARS:
            return LocateResult(fail_status, None, None, None, "")
        pool = cands if cands else list(files.keys())
        matching_files = [
            fid
            for fid in pool
            if any(_entry_find(files[fid], raw_quote, tier) for tier in QUOTE_NORM_MODES)
        ]
        if len(matching_files) == 1:
            resolved_file = matching_files[0]
            base_how = ("file by quote",)
        else:
            return LocateResult(fail_status, None, None, None, "")

    entry = files[resolved_file]
    n_lines = len(_entry_lines(entry))

    # 2. Past-EOF citation erasure on resolved file (Governing Rulings 1 & 2).
    if cited is not None and cited > n_lines:
        cited = None

    # 3. Short-quote floor (< 8 loose-normalized chars) before tier search.
    if q_norm_len < EXACT_SHORT_LINE_FLOOR:
        return classify_quote_match(q_norm_len, cited, [], resolved_file, base_how, max_lines=n_lines)

    # 4. 3-tier search: strict -> loose -> markup (`BUG-13`).
    hit_tier: QuoteNormMode | None = None
    hits: list[tuple[int, int]] = []
    for tier in QUOTE_NORM_MODES:
        cand_hits = _entry_find(entry, raw_quote, tier)
        if cand_hits:
            hit_tier = tier
            hits = cand_hits
            break

    tier_tags: list[str] = list(base_how)
    if hit_tier == "loose":
        tier_tags.append("loose")
    elif hit_tier == "markup":
        tier_tags.append("loose:markup")

    return classify_quote_match(q_norm_len, cited, hits, resolved_file, tier_tags, max_lines=n_lines)


def _is_standalone_span(text: str, start: int, end: int) -> bool:
    line_start = text.rfind("\n", 0, start) + 1
    line_end = text.find("\n", end)
    if line_end == -1:
        line_end = len(text)
    return not text[line_start:start].strip() and not text[end:line_end].strip()


def _score_findings_candidate(
    arr: list[Any],
    *,
    wrapped: bool,
    fenced: bool,
    standalone: bool,
    order: int,
) -> tuple[int, ...]:
    finding_dicts = 0
    matched_keys = 0
    any_dict = 0
    for item in arr:
        if isinstance(item, dict):
            any_dict = 1
            mk = len(set(item.keys()) & _FINDING_KEYS)
            if mk >= 1:
                finding_dicts += 1
                matched_keys += mk

    is_empty = int(len(arr) == 0)
    if finding_dicts >= 1:
        return (4, matched_keys, finding_dicts, int(wrapped), int(fenced), int(standalone), -order)
    if wrapped:
        return (3, int(fenced), int(standalone), is_empty, len(arr), -order)
    if fenced:
        return (2, any_dict, is_empty, int(standalone), len(arr), -order)
    if standalone or any_dict or is_empty:
        return (1, int(standalone), any_dict, is_empty, len(arr), -order)
    return (0, 0, 0, 0, len(arr), -order)


def _scan_json_candidates(
    text: str,
    *,
    fenced: bool,
    skip_ranges: Sequence[tuple[int, int]] = (),
    start_order: int = 0,
) -> tuple[list[tuple[tuple[int, ...], list[Any]]], int]:
    dec = json.JSONDecoder()
    candidates: list[tuple[tuple[int, ...], list[Any]]] = []
    order = start_order
    skip_until = -1

    for m in re.finditer(r"[\[{]", text):
        pos = m.start()
        if pos < skip_until:
            continue
        if any(rs <= pos < re_end for rs, re_end in skip_ranges):
            continue
        try:
            obj, end_pos = dec.raw_decode(text, pos)
        except json.JSONDecodeError:
            continue

        standalone = _is_standalone_span(text, pos, end_pos)
        if isinstance(obj, dict):
            if "findings" in obj:
                inner = obj["findings"]
                if not isinstance(inner, list):
                    continue
                score = _score_findings_candidate(
                    inner,
                    wrapped=True,
                    fenced=fenced,
                    standalone=standalone,
                    order=order,
                )
                candidates.append((score, inner))
                order += 1
                skip_until = end_pos
        elif isinstance(obj, list):
            score = _score_findings_candidate(
                obj,
                wrapped=False,
                fenced=fenced,
                standalone=standalone,
                order=order,
            )
            candidates.append((score, obj))
            order += 1
            if score[0] >= 4:
                skip_until = end_pos

    return candidates, order


def _parse(answer: str) -> list[Any]:
    """Extract the findings list from `answer`, unwrapping `{'findings': [...]}` and ignoring prose `[1]` (`BUG-02`)."""
    if not isinstance(answer, str):
        raise ValueError("answer must be a string")
    stripped = answer.strip()
    if not stripped:
        raise ValueError("no JSON array in empty answer")

    # 1. Fast path: entire stripped answer is one JSON document.
    try:
        whole = json.loads(stripped)
    except json.JSONDecodeError:
        whole = None
    else:
        if isinstance(whole, dict):
            findings = whole.get("findings")
            if isinstance(findings, list):
                return findings
            raise ValueError("JSON object in answer has no 'findings' list")
        if isinstance(whole, list):
            return whole
        raise ValueError("no JSON findings array in the answer")

    # 2. Extract candidates from Markdown fenced blocks first, then unfenced text.
    candidates: list[tuple[tuple[int, ...], list[Any]]] = []
    fenced_spans: list[tuple[int, int]] = []
    order = 0

    for fm in _FENCED_BLOCK_RE.finditer(answer):
        fenced_spans.append((fm.start(), fm.end()))
        block = fm.group(1).strip()
        if not block:
            continue
        try:
            fobj = json.loads(block)
        except json.JSONDecodeError:
            sub_cands, order = _scan_json_candidates(block, fenced=True, start_order=order)
            candidates.extend(sub_cands)
        else:
            if isinstance(fobj, dict) and isinstance(fobj.get("findings"), list):
                inner = fobj["findings"]
                score = _score_findings_candidate(
                    inner, wrapped=True, fenced=True, standalone=True, order=order
                )
                candidates.append((score, inner))
                order += 1
            elif isinstance(fobj, list):
                score = _score_findings_candidate(
                    fobj, wrapped=False, fenced=True, standalone=True, order=order
                )
                candidates.append((score, fobj))
                order += 1

    unfenced_cands, order = _scan_json_candidates(
        answer,
        fenced=False,
        skip_ranges=fenced_spans,
        start_order=order,
    )
    candidates.extend(unfenced_cands)

    if not candidates:
        raise ValueError("no JSON array in the answer")

    best_score, best_list = max(candidates, key=lambda item: item[0])
    return best_list


def _format_actual_span(start_line: int | None, end_line: int | None) -> str:
    if start_line is None:
        return "l.?"
    if end_line is not None and end_line != start_line:
        return f"l.{start_line}-{end_line}"
    return f"l.{start_line}"


def _render_markdown_report(
    man: Mapping[str, Any],
    meta: Mapping[str, Any],
    rows: Sequence[Mapping[str, Any]],
    files: Mapping[str, _File],
) -> str:
    u = meta.get("usage") if isinstance(meta.get("usage"), Mapping) else {}
    n_cited = sum(1 for r in rows if r.get("verdict") == "cited")
    n_relocated = sum(1 for r in rows if r.get("verdict") == "relocated")
    n_failed = len(rows) - n_cited - n_relocated

    sections = man.get("sections") if isinstance(man.get("sections"), list) else []
    total_files = sum(len(s.get("files") or []) for s in sections if isinstance(s, Mapping))
    c_bytes = man.get("corpus_bytes")
    c_bytes_str = f"{c_bytes:,}" if is_strict_int(c_bytes) else str(c_bytes)

    rep: list[str] = [f"# driftread report: {man.get('title', '')}", ""]
    plants = man.get("plants")
    if is_strict_int(plants) and plants > 0:
        rep += [
            f"**This corpus has {plants} PLANTED faults: it measures recall; it is not a real review.**",
            "",
        ]

    rep += [
        f"Corpus: {total_files} files, {c_bytes_str} bytes; "
        f"model {meta.get('model')}, effort {meta.get('effort', 'not recorded')}: "
        f"{u.get('prompt_tokens')} prompt tokens, {u.get('completion_tokens')} output tokens, "
        f"{meta.get('seconds')} s.",
        "",
    ]
    for s in sections:
        if not isinstance(s, Mapping):
            continue
        commit = s.get("commit")
        commit_suffix = f" @ {commit[:12]}" if isinstance(commit, str) and commit else ""
        s_files = s.get("files") if isinstance(s.get("files"), list) else []
        rep.append(f"- {s.get('name')} ({s.get('role')}): {s.get('source')}{commit_suffix}, {len(s_files)} files")
    rep += [
        "",
        f"**{len(rows)} findings: {n_cited} cited (both quotes found within {NEAR_LINE_TOLERANCE} lines of the cited "
        f"lines, each in the right kind of section), {n_relocated} relocated (unique >=20-char quote verified elsewhere "
        f"in the resolved file), {n_failed} failed.** Verified quotes prove the cited text exists in the corpus; "
        "each finding still needs a person, or a test, to decide.",
        "",
    ]

    for r in rows:
        if "problem" in r and "raw" in r:
            rep += [
                f"## {r['n']}. [NOT CHECKED] {r['problem']}: {json.dumps(r['raw'], ensure_ascii=False)[:300]}",
                "",
            ]
            continue

        verdict = r["verdict"]
        if verdict == "cited":
            mark = "cited"
        elif verdict == "relocated":
            mark = "relocated: " + "; ".join(r["problems"])
        else:
            mark = "CHECK FAILED: " + "; ".join(r["problems"])

        rep += [
            f"## {r['n']}. [{mark}] {r.get('target_file')} l.{r['target_line']} ({r.get('confidence')})",
            "",
            f"{r.get('what', '')}",
            "",
        ]
        if r.get("verified_quote") and r.get("distance_bytes") is not None and r.get("distance_tokens") is not None:
            rep.append(
                f"- context separation: {r['distance_bytes']:,} UTF-8 bytes "
                f"(~{r['distance_tokens']:,} estimated tokens)"
            )
        for side in ("target", "authority"):
            st = r[f"{side}_check"]
            act = r[f"{side}_line_actual"]
            end_act = r[f"{side}_line_end_actual"]
            fr = r[f"{side}_file_resolved"]
            how_str = r[f"{side}_how"]
            label = "under review" if side == "target" else "authority"
            span_label = _format_actual_span(act, end_act)
            moved = act is not None and (
                act != r[f"{side}_line"]
                or (end_act is not None and end_act != act)
                or fr != r.get(f"{side}_file")
            )
            rep.append(
                f'- {label}, {r.get(f"{side}_file")} l.{r[f"{side}_line"]}: "{r.get(f"{side}_quote")}": {st}'
                + (f" (found at {fr} {span_label})" if moved else "")
                + (f" [{how_str}]" if how_str else "")
            )
            if act is not None and isinstance(fr, str) and fr in files:
                rep.append(f"  - corpus l.{act}: `{files[fr].lines[act - 1][:300]}`")
        rep.append("")

    return "\n".join(rep)


def _extract_raw_string_field(item: Mapping[str, Any], key: str) -> str:
    val = item.get(key)
    if val is None:
        return ""
    if not isinstance(val, str):
        raise ValueError(f"finding field {key!r} must be a string (got {type(val).__name__})")
    return val


def _extract_confidence_field(item: Mapping[str, Any]) -> str:
    if "confidence" not in item or item["confidence"] is None:
        return "low"
    conf = item["confidence"]
    if not isinstance(conf, str) or conf not in CONFIDENCES:
        raise ValueError(f"finding field 'confidence' must be one of {CONFIDENCES} (got {conf!r})")
    return conf


def _validate_dir_digests(dir_: str | os.PathLike[str], man: Mapping[str, Any], meta: Mapping[str, Any]) -> int | None:
    """Validate manifest, run-meta, and on-disk corpus SHA-256 / byte-extent consistency.

    Returns validated `corpus_bytes` (`int | None`) or raises `ValueError` on any mismatch.
    """
    man_c_sha = man.get("corpus_sha256")
    if not is_valid_nonplaceholder_sha256(man_c_sha):
        raise ValueError(f"manifest.json has invalid or placeholder corpus_sha256: {man_c_sha!r}")

    man_p_sha = man.get("prefix_sha256")
    if man_p_sha is not None and not is_valid_nonplaceholder_sha256(man_p_sha):
        raise ValueError(f"manifest.json has invalid or placeholder prefix_sha256: {man_p_sha!r}")

    meta_c_sha = meta.get("corpus_sha256")
    if meta_c_sha is not None:
        if not is_valid_nonplaceholder_sha256(meta_c_sha):
            raise ValueError(f"out/meta.json has invalid or placeholder corpus_sha256: {meta_c_sha!r}")
        if meta_c_sha != man_c_sha:
            raise ValueError("out/meta.json was made from a different corpus than manifest.json describes")

    meta_p_sha = meta.get("prefix_sha256")
    if meta_p_sha is not None:
        if not is_valid_nonplaceholder_sha256(meta_p_sha):
            raise ValueError(f"out/meta.json has invalid or placeholder prefix_sha256: {meta_p_sha!r}")
        if man_p_sha is not None and meta_p_sha != man_p_sha:
            raise ValueError("out/meta.json prefix_sha256 disagrees with manifest.json")

    prefix_path = os.path.join(dir_, "corpus.prefix.md")
    corpus_path = os.path.join(dir_, "corpus.md")
    if not os.path.exists(prefix_path) and not os.path.exists(corpus_path):
        raise FileNotFoundError(f"Neither corpus.prefix.md nor corpus.md found in {dir_}")

    measured_min_bytes = 0
    if os.path.exists(prefix_path):
        with open(prefix_path, "rb") as fh:
            p_bytes = fh.read()
        measured_min_bytes = max(measured_min_bytes, len(p_bytes))
        # The prefix is the text quotes are located in, so its bytes must be verified
        # against a recorded hash before anything is certified from it: the manifest's
        # prefix_sha256 when it has one, otherwise the run meta's (a legacy manifest
        # may lack the field while out/meta.json still records it). A prefix no
        # recorded hash vouches for fails closed rather than certifying stale text.
        recorded_p_sha = man_p_sha if man_p_sha is not None else meta_p_sha
        if recorded_p_sha is None:
            raise ValueError(
                "corpus.prefix.md is present but neither manifest.json nor out/meta.json "
                "records a prefix_sha256 to verify it against; refusing to certify quotes from it"
            )
        actual_p_sha = hashlib.sha256(p_bytes).hexdigest()
        if actual_p_sha != recorded_p_sha:
            raise ValueError(
                f"corpus.prefix.md SHA-256 ({actual_p_sha}) disagrees with the recorded prefix_sha256 ({recorded_p_sha})"
            )

    if os.path.exists(corpus_path):
        with open(corpus_path, "rb") as fh:
            c_bytes = fh.read()
        measured_min_bytes = max(measured_min_bytes, len(c_bytes))
        actual_c_sha = hashlib.sha256(c_bytes).hexdigest()
        if actual_c_sha != man_c_sha:
            raise ValueError(f"corpus.md SHA-256 ({actual_c_sha}) disagrees with manifest.json ({man_c_sha})")

    raw_c_bytes = man.get("corpus_bytes")
    if raw_c_bytes is not None:
        if not is_strict_int(raw_c_bytes) or raw_c_bytes < max(2, measured_min_bytes):
            raise ValueError(
                f"manifest.json corpus_bytes ({raw_c_bytes!r}) is invalid or smaller than corpus extent ({measured_min_bytes})"
            )
        return raw_c_bytes
    return measured_min_bytes if measured_min_bytes > 0 else None


def _try_optional_render_hooks(args: Any, dir_: str) -> None:
    """Invoke optional Phase-1/2 `driftlib.render` hooks (`--sarif`, `--github`, HTML) when `render.py` is installed."""
    want_sarif = bool(getattr(args, "sarif", False))
    want_github = bool(getattr(args, "github", False))
    no_html = bool(getattr(args, "no_html", False))
    try:
        render_mod = importlib.import_module("driftlib.render")
    except ImportError:
        return

    def _call_if_single_dir(fn_name: str) -> None:
        fn = getattr(render_mod, fn_name, None)
        if not callable(fn):
            return
        try:
            sig = inspect.signature(fn)
            req = [
                p
                for p in sig.parameters.values()
                if p.default is inspect.Parameter.empty
                and p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
            ]
            if len(req) == 1:
                fn(dir_)
        except (TypeError, ValueError):
            return

    if not no_html:
        _call_if_single_dir("render_html_report")
    if want_sarif:
        _call_if_single_dir("render_sarif")
    if want_github:
        _call_if_single_dir("emit_github_annotations")


def check(args: Any) -> int:
    """Verify every finding in `args.dir/out/answer.md` against the corpus; write `findings.json` and `report.md`.

    Exit codes (`01-CONTRACTS-AND-WIRE-PROTOCOLS.md` §7):
      - `0`: verification completed cleanly.
      - `1`: missing file, bad JSON, invariant failure, or corpus SHA-256 mismatch.
      - `2`: `--fail-on-cited` set and `>= 1` row has `verdict in ("cited", "relocated")`.
    """
    dir_ = args.dir
    try:
        man_obj = json.loads(_read_utf8(os.path.join(dir_, "manifest.json")))
        if not isinstance(man_obj, Mapping):
            raise ValueError("manifest.json root must be a JSON object")
        roles = section_roles_from_manifest(man_obj)

        meta_path = os.path.join(dir_, "out", "meta.json")
        if os.path.exists(meta_path):
            meta_obj = json.loads(_read_utf8(meta_path))
            if not isinstance(meta_obj, Mapping):
                raise ValueError("out/meta.json root must be a JSON object")
        else:
            meta_obj = {}

        corpus_bytes_val = _validate_dir_digests(dir_, man_obj, meta_obj)
        files = _load(dir_)
        answer_text = _read_utf8(os.path.join(dir_, "out", "answer.md"))
        found = _parse(answer_text)

        usage_obj = meta_obj.get("usage")
        raw_prompt_tokens = usage_obj.get("prompt_tokens") if isinstance(usage_obj, Mapping) else None
        if raw_prompt_tokens is not None and (not is_strict_int(raw_prompt_tokens) or raw_prompt_tokens < 0):
            raise ValueError(f"out/meta.json usage.prompt_tokens must be a non-negative integer (got {raw_prompt_tokens!r})")
        prompt_tokens_val: int | None = raw_prompt_tokens

        corpus_lines: dict[str, list[str]] = {fid: fobj.lines for fid, fobj in files.items()}
        rows: list[dict[str, Any]] = []

        for n, f in enumerate(found, 1):
            if not isinstance(f, dict):
                malformed_row: dict[str, Any] = {
                    "n": n,
                    "raw": f,
                    "cited": False,
                    "verdict": "failed",
                    "verified_quote": False,
                    "problem": "not an object",
                    "problems": ["not an object"],
                }
                validate_checked_finding_v2_invariants(
                    malformed_row,
                    section_roles=roles,
                    corpus_lines=corpus_lines,
                )
                rows.append(malformed_row)
                continue

            t_file_raw = _extract_raw_string_field(f, "target_file")
            t_quote_raw = _extract_raw_string_field(f, "target_quote")
            a_file_raw = _extract_raw_string_field(f, "authority_file")
            a_quote_raw = _extract_raw_string_field(f, "authority_quote")
            what_raw = _extract_raw_string_field(f, "what")
            conf_raw = _extract_confidence_field(f)

            tl = parse_cited_line(f.get("target_line"))
            al = parse_cited_line(f.get("authority_line"))

            t = _locate(files, t_file_raw, tl, t_quote_raw)
            a = _locate(files, a_file_raw, al, a_quote_raw)

            # Governing Ruling 1: erase raw citations past EOF (`cited > n_lines`) to `None` on resolved files.
            if t.file is not None and tl is not None and tl > len(files[t.file].lines):
                tl = None
            if a.file is not None and al is not None and al > len(files[a.file].lines):
                al = None

            problems: list[str] = []
            for side, loc, want_role in (("target", t, "target"), ("authority", a, "authority")):
                if loc.status not in ("exact", "near"):
                    if loc.status in ("relocated", "far_ambiguous") and loc.line is not None:
                        problems.append(
                            f"{side} quote {loc.status} (it is at {_format_actual_span(loc.line, loc.end_line)})"
                        )
                    else:
                        problems.append(f"{side} quote {loc.status}")
                if loc.file is not None:
                    sec = loc.file.split("/", 1)[0]
                    if roles.get(sec) != want_role:
                        problems.append(f"{side} is in {sec}, a {roles.get(sec)} section")

            verdict = compute_expected_verdict(t.status, a.status, t.file, a.file, roles)
            cited = verdict == "cited"
            verified_quote = verdict in ("cited", "relocated")

            distance_bytes: int | None = None
            distance_tokens: int | None = None
            if verified_quote:
                assert t.file is not None and a.file is not None
                assert t.line is not None and a.line is not None
                t_off = files[t.file].line_byte_offset(t.line)
                a_off = files[a.file].line_byte_offset(a.line)
                if t_off is None or a_off is None:
                    raise ValueError("Missing per-line UTF-8 byte offsets for verified finding")
                distance_bytes = abs(t_off - a_off)
                distance_tokens = estimate_token_distance(
                    distance_bytes,
                    corpus_bytes=corpus_bytes_val,
                    prompt_tokens=prompt_tokens_val,
                )

            # Full bidirectional invariant & corpus provenance check (`verify_side_against_corpus_lines` runs on both sides).
            row: dict[str, Any] = {
                "n": n,
                "target_file": t_file_raw,
                "target_line": tl,
                "target_quote": t_quote_raw,
                "authority_file": a_file_raw,
                "authority_line": al,
                "authority_quote": a_quote_raw,
                "what": what_raw,
                "confidence": conf_raw,
                "target_check": t.status,
                "target_line_actual": t.line,
                "target_line_end_actual": t.end_line,
                "target_file_resolved": t.file,
                "target_how": t.how,
                "authority_check": a.status,
                "authority_line_actual": a.line,
                "authority_line_end_actual": a.end_line,
                "authority_file_resolved": a.file,
                "authority_how": a.how,
                "cited": cited,
                "verdict": verdict,
                "verified_quote": verified_quote,
                "distance_bytes": distance_bytes,
                "distance_tokens": distance_tokens,
                "problems": problems,
                "snap_triage": None,
            }
            validate_checked_finding_v2_invariants(
                row,
                section_roles=roles,
                corpus_lines=corpus_lines,
            )
            rows.append(row)

        _write_json(os.path.join(dir_, "findings.json"), rows)
        report_md = _render_markdown_report(man_obj, meta_obj, rows, files)
        _write_utf8(os.path.join(dir_, "report.md"), report_md)
        _try_optional_render_hooks(args, dir_)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        print(f"driftread: {exc}", file=sys.stderr)
        return 1

    n_cited = sum(1 for r in rows if r.get("verdict") == "cited")
    n_relocated = sum(1 for r in rows if r.get("verdict") == "relocated")
    plants = man_obj.get("plants")
    planted_note = f" (a corpus with {plants} PLANTED faults)" if is_strict_int(plants) and plants > 0 else ""
    print(f"{len(rows)} findings, {n_cited} cited, {n_relocated} relocated; report.md written{planted_note}")

    if getattr(args, "fail_on_cited", False) and any(r.get("verdict") in ("cited", "relocated") for r in rows):
        return 2
    return 0
