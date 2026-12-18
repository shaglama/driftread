"""driftlib/ensemble.py: authority-aware `merge` and cited-first `score` for driftread v2.

Package WP-04 (Team Duet), against the frozen Phase-0 contracts (Rev 7, `driftlib/contracts.py`
sha256 df5ea8834877e4b4ffd838bc406e367578e7f2e200b0ecaf5b9d9766c3bda353). Fixes:

- BUG-01: `merge` no longer collapses distinct findings that share a target line. Two findings join
  only under the 01 section 6.1 rule (same resolved target file within +-3 lines, AND the same resolved
  authority file within +-25 lines OR >= 0.55 similarity on `what + " " + authority_quote`), applied
  between EVERY pair of members (complete linkage), one vote per run; the strongest links combine
  first, so the grouping does not depend on run order. Every distinct `what` is kept in
  `distinct_claims` and rendered in the report.
- BUG-09: the merged directory gets the upcast v2 `manifest.json`, `key.json` (if any), and a
  `report.md` with the PLANTED-faults banner whenever `manifest.plants > 0`, the corpus title, the
  section sources and commits, and per-run and total token and cost telemetry.
- BUG-14: `score` prefers a cited finding over an uncited one for the same plant and writes
  `score.json`; an empty key scores 0 of 0 instead of crashing; `merge` deduplicates run directories
  by `os.path.realpath` and gives colliding basenames distinct labels (`a/run`, `b/run`).

`sweep` (Neon) and `triage` (Carbon) also belong in this module; they are separate packages and are
not here. Python 3.11+ standard library only.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
import copy
import difflib
import hashlib
import json
import os
import sys
from typing import Any

if __package__:  # package import (driftread.py -> driftlib.ensemble)
    from . import contracts as C
else:  # loaded by path in tests, which register a top-level `contracts` module first.
    # A bare `import contracts` here would be refused by scripts/bundle_singlefile.py
    # (neither stdlib nor driftlib) and could not be served inside the bundle either,
    # so take the registered module instead, the way driftlib/verify.py does.
    C = sys.modules["contracts"]  # type: ignore[no-redef]

# The 25 non-`n` single-run fields that a merged row copies from its representative member
# (the same tuple `validate_checked_finding_v2_invariants` compares).
REP_FIELDS: tuple[str, ...] = (
    "target_file", "target_line", "target_quote",
    "authority_file", "authority_line", "authority_quote",
    "what", "confidence",
    "target_check", "target_line_actual", "target_line_end_actual", "target_file_resolved", "target_how",
    "authority_check", "authority_line_actual", "authority_line_end_actual", "authority_file_resolved", "authority_how",
    "verdict", "cited", "verified_quote", "distance_bytes", "distance_tokens", "problems", "snap_triage",
)
SINGLE_KEYS: frozenset[str] = frozenset(("n",) + REP_FIELDS)

# score(): a plant is found by a finding whose located target quote sits within this many lines of
# the plant and overlaps the planted text (v1 rule, unchanged).
SCORE_LINE_TOLERANCE = 2
SCORE_JSON_VERSION = 1

_END_MARKER = "\n##### END #####\n"
_VERDICT_RANK = {"cited": 0, "relocated": 1, "failed": 2}


# ---------------------------------------------------------------- small helpers

def _die(msg: str) -> None:
    raise SystemExit(f"driftread: {msg}")


def _read(path: str) -> str:
    with open(path, encoding="utf-8", newline="") as fh:
        return fh.read()


def _write(path: str, text: str) -> None:
    with open(path, "w", encoding="utf-8", newline="") as fh:
        fh.write(text)


def _write_json(path: str, obj: Any) -> None:
    _write(path, json.dumps(obj, indent=1, ensure_ascii=False) + "\n")


def _load_json(path: str, what: str) -> Any:
    try:
        return json.loads(_read(path))
    except FileNotFoundError:
        _die(f"{path}: missing ({what})")
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        _die(f"{path}: unreadable {what}: {exc}")
    return None  # unreachable


def _is_malformed(row: Any) -> bool:
    """The 7-key fallback row `check` writes for an answer item that is not an object (v1: 'problem')."""
    return isinstance(row, Mapping) and "problem" in row


def _tline(row: Mapping[str, Any]) -> int | None:
    return row.get("target_line_actual") if row.get("target_line_actual") is not None else row.get("target_line")


def _aline(row: Mapping[str, Any]) -> int | None:
    return row.get("authority_line_actual") if row.get("authority_line_actual") is not None else row.get("authority_line")


# ---------------------------------------------------------------- score

def _overlaps(quote: Any, planted: Any) -> bool:
    """True when the finding's target quote shares a run of at least min(len(planted), 10) characters
    with the planted text (v1 rule; None-safe)."""
    a = quote if isinstance(quote, str) else ""
    b = planted if isinstance(planted, str) else ""
    if not a or not b:
        return False
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size >= min(len(b), 10)


def _verdict_of(row: Mapping[str, Any]) -> str:
    """v2 rows carry `verdict`; a v1 row has only `cited` (True means both quotes checked)."""
    v = row.get("verdict")
    if v in _VERDICT_RANK:
        return v
    return "cited" if row.get("cited") is True else "failed"


def _plant_hit(row: Mapping[str, Any], plant: Mapping[str, Any]) -> int | None:
    """Line distance from `plant` if `row` (or, for a merged row, any of its members) finds it, else None."""
    best: int | None = None
    for cand in [row] + [m for m in row.get("members") or [] if isinstance(m, Mapping)]:
        line = cand.get("target_line_actual")
        if (
            cand.get("target_file_resolved") == plant.get("file")
            and C.is_strict_int(line)
            and C.is_strict_int(plant.get("line"))
            and abs(line - plant["line"]) <= SCORE_LINE_TOLERANCE
            and _overlaps(cand.get("target_quote"), plant.get("planted"))
        ):
            off = abs(line - plant["line"])
            best = off if best is None else min(best, off)
    return best


def score(args: Any) -> dict[str, Any]:
    """Recall against the planted key: `DIR/key.json` vs `DIR/findings.json` (single or merged run).

    A plant is found by a finding whose located target quote is within 2 lines of it and overlaps the
    planted text; a finding counts for one plant at most. Among the findings that hit a plant, a cited
    one wins over a relocated one, which wins over a failed one (BUG-14); then the nearest line; then
    the finding listed first. Prints the summary and writes `DIR/score.json`. Exit 1 (SystemExit) when
    `key.json` or `findings.json` is missing or unreadable. An empty key scores 0 of 0.
    """
    d = args.dir
    key = _load_json(os.path.join(d, "key.json"), "plant key")
    rows = _load_json(os.path.join(d, "findings.json"), "checked findings")
    if not isinstance(key, list) or any(not isinstance(k, Mapping) for k in key):
        _die(f"{d}/key.json: expected a JSON array of plant objects")
    if not isinstance(rows, list):
        _die(f"{d}/findings.json: expected a JSON array of findings")
    rows = [r for r in rows if isinstance(r, Mapping) and not _is_malformed(r)]

    used: set[int] = set()
    plants_out: list[dict[str, Any]] = []
    print(f"{len(key)} planted faults:")
    for k in key:
        hits = []
        for idx, r in enumerate(rows):
            if idx in used:
                continue
            off = _plant_hit(r, k)
            if off is not None:
                hits.append((_VERDICT_RANK[_verdict_of(r)], off, idx))
        entry: dict[str, Any] = {
            "file": k.get("file"), "line": k.get("line"), "note": k.get("note", ""),
            "found": bool(hits), "finding": None, "verdict": None, "cited": None,
        }
        if hits:
            _, _, idx = min(hits)
            used.add(idx)
            r = rows[idx]
            entry.update(finding=r.get("n"), verdict=_verdict_of(r), cited=r.get("cited") is True)
            if "runs" in r:
                entry["runs"] = list(r["runs"])
            tail = "" if entry["verdict"] == "cited" else (
                ", relocated (quote found away from the cited line)" if entry["verdict"] == "relocated"
                else ", but its check failed")
            print(f"  FOUND  {k.get('file')} l.{k.get('line')}  (finding {r.get('n')}{tail})")
        else:
            print(f"  missed  {k.get('file')} l.{k.get('line')}")
        plants_out.append(entry)

    nfound = sum(1 for p in plants_out if p["found"])
    others = [r.get("n") for i, r in enumerate(rows) if i not in used]
    result = {
        "score_version": SCORE_JSON_VERSION,
        "plants": len(key),
        "found": nfound,
        "found_cited": sum(1 for p in plants_out if p["verdict"] == "cited"),
        "found_relocated": sum(1 for p in plants_out if p["verdict"] == "relocated"),
        "found_failed": sum(1 for p in plants_out if p["verdict"] == "failed"),
        "recall": (nfound / len(key)) if key else None,
        "findings": len(rows),
        "other_findings": others,
        "detail": plants_out,
    }
    _write_json(os.path.join(d, "score.json"), result)
    print(f"found {nfound} of {len(key)} planted; other findings: {len(others)} "
          "(each needs checking: real drift, or a false claim); score.json written")
    return result


# ---------------------------------------------------------------- merge: inputs

def _run_labels(real_dirs: Sequence[str]) -> list[str]:
    """Shortest unique trailing path suffix per directory: `run` alone, `a/run` + `b/run` on collision."""
    parts = [os.path.normpath(p).split(os.sep) for p in real_dirs]
    depth = [1] * len(parts)
    while True:
        labels = ["/".join(p[-k:]) if k <= len(p) else "/".join(p) for p, k in zip(parts, depth)]
        clash = {lab for lab in labels if labels.count(lab) > 1}
        if not clash:
            return labels
        progressed = False
        for i, lab in enumerate(labels):
            if lab in clash and depth[i] < len(parts[i]):
                depth[i] += 1
                progressed = True
        if not progressed:  # only possible for identical paths, which realpath dedupe removed
            return [f"{lab}#{i + 1}" for i, lab in enumerate(labels)]


def _dedupe_dirs(dirs: Sequence[str]) -> tuple[list[str], list[str], list[str]]:
    """-> (given paths kept, their realpaths, notes about dropped duplicates)."""
    kept, reals, notes, seen = [], [], [], {}
    for d in dirs:
        real = os.path.realpath(d)
        if real in seen:
            notes.append(f"{d} is the same directory as {seen[real]}; counted once")
            continue
        seen[real] = d
        kept.append(d)
        reals.append(real)
    return kept, reals, notes


def _corpus_parts(d: str) -> tuple[str, str] | None:
    """(prefix_text, task_text) for run dir `d`: v2 `corpus.prefix.md` + `corpus.task.md`, or a v1
    `corpus.md` split after its `##### END #####` line (v1 writes prefix + "\\n" + task-and-format, so the
    split keeps `sha256(prefix + "\\n" + task)` equal to the v1 `corpus_sha256`). None when absent."""
    p, t = os.path.join(d, "corpus.prefix.md"), os.path.join(d, "corpus.task.md")
    if os.path.exists(p) and os.path.exists(t):
        return _read(p), _read(t)
    c = os.path.join(d, "corpus.md")
    if os.path.exists(c):
        text = _read(c)
        i = text.find(_END_MARKER)
        if i < 0 or text[i + len(_END_MARKER):i + len(_END_MARKER) + 1] != "\n":
            _die(f"{c}: no '##### END #####' line followed by a blank line; cannot split it into prefix and task")
        cut = i + len(_END_MARKER)
        return text[:cut], text[cut + 1:]
    return None


def _run_meta(d: str, corpus_sha: str) -> tuple[dict[str, Any] | None, str | None]:
    """(v2 run meta, note). A meta written from another corpus is fatal; an unreadable one is reported."""
    path = os.path.join(d, "out", "meta.json")
    if not os.path.exists(path):
        return None, "no out/meta.json"
    meta = _load_json(path, "run telemetry")
    if not isinstance(meta, Mapping):
        return None, "out/meta.json is not an object"
    msha = meta.get("corpus_sha256")
    if msha is not None and msha != corpus_sha:
        _die(f"{d}: its answer was made from a different corpus than its manifest describes")
    try:
        if C.is_strict_int(meta.get("schema_version")) and meta.get("schema_version") == 2:
            C.validate_run_meta_v2_invariants(meta)
            return dict(meta), None
        return C.upgrade_v1_run_meta(meta, corpus_sha256=corpus_sha), None
    except ValueError as exc:
        return None, f"out/meta.json not usable: {exc}"


def _is_v2_single(row: Mapping[str, Any]) -> bool:
    return set(row.keys()) == SINGLE_KEYS


def _load_run(d: str, label: str, section_roles: Mapping[str, str], prefix_text: str,
              corpus_lines: Mapping[str, Sequence[str]], corpus_bytes: int,
              prompt_tokens: int | None) -> tuple[list[dict[str, Any]], int]:
    """-> (v2 single-run rows, count of malformed fallback rows). v1 rows are upcast honestly with
    `upgrade_v1_finding_row` against the run's corpus; v2 rows are validated as they are."""
    rows = _load_json(os.path.join(d, "findings.json"), "checked findings")
    if not isinstance(rows, list):
        _die(f"{d}/findings.json: expected a JSON array")
    out, malformed = [], 0
    for i, r in enumerate(rows, 1):
        if not isinstance(r, Mapping):
            _die(f"{d}/findings.json item {i}: not an object")
        if _is_malformed(r):
            malformed += 1
            continue
        if "members" in r or "runs" in r:
            _die(f"{d} is already a merged directory; merge the original runs instead")
        try:
            if _is_v2_single(r):
                C.validate_checked_finding_v2_invariants(r, section_roles=section_roles, corpus_lines=corpus_lines)
                v2 = copy.deepcopy(dict(r))
            else:
                v2 = C.upgrade_v1_finding_row(
                    r, section_roles=section_roles, corpus_text=prefix_text,
                    corpus_bytes=corpus_bytes, prompt_tokens=prompt_tokens,
                )
        except ValueError as exc:
            _die(f"{label} finding {r.get('n', i)}: {exc}")
        out.append(v2)
    return out, malformed


# ---------------------------------------------------------------- merge: clustering

def _claim_text(row: Mapping[str, Any]) -> str:
    return C.normalize_quote(f"{row.get('what') or ''} {row.get('authority_quote') or ''}", "loose").casefold()


def _similarity(a: str, b: str) -> float:
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


def _pair_joins(r: Mapping[str, Any], m: Mapping[str, Any], r_text: str, m_text: str) -> tuple[bool, float]:
    """01 section 6.1 point 3 for one pair -> (joins, similarity)."""
    tf = r.get("target_file_resolved")
    rt, mt = _tline(r), _tline(m)
    if tf is None or tf != m.get("target_file_resolved") or rt is None or mt is None:
        return False, 0.0
    if abs(rt - mt) > C.MERGE_TARGET_LINE_TOLERANCE:
        return False, 0.0
    sim = _similarity(r_text, m_text)
    af, ra, ma = r.get("authority_file_resolved"), _aline(r), _aline(m)
    if af is not None and af == m.get("authority_file_resolved") and ra is not None and ma is not None \
            and abs(ra - ma) <= C.MERGE_AUTHORITY_LINE_TOLERANCE:
        return True, sim
    return sim >= C.MERGE_TEXT_SIMILARITY_THRESHOLD, sim


def cluster_findings(runs: Sequence[tuple[str, Sequence[Mapping[str, Any]]]]) -> list[dict[str, Any]]:
    """Best-first complete-linkage clustering under the 01 section 6.1 join rule.

    Every finding starts alone. Two clusters may combine only if they share no run and EVERY
    cross pair satisfies the join rule (complete linkage), so a cluster never holds two findings
    that would not join on their own and all members stay within +-3 target lines of each other.
    Among the clusters that may combine, the pair whose least similar cross pair is most similar
    combines first; this repeats until no pair may combine. Taking the strongest link first makes
    the result independent of run order except for exact ties, which go to the earlier findings.
    -> [{"runs": [...], "members": [...]}], members in input order, clusters by first member.
    """
    items: list[tuple[str, Mapping[str, Any], str]] = []
    for label, rows in runs:
        for r in rows:
            items.append((label, r, _claim_text(r)))
    edges: dict[tuple[int, int], float] = {}
    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            if items[i][0] == items[j][0]:
                continue
            ok, sim = _pair_joins(items[i][1], items[j][1], items[i][2], items[j][2])
            if ok:
                edges[(i, j)] = sim
    owner = list(range(len(items)))           # item -> cluster id (cluster id = its first item)
    clusters: dict[int, list[int]] = {i: [i] for i in range(len(items))}
    while True:
        best: tuple[float, int, int] | None = None
        best_pair: tuple[int, int] | None = None
        seen: set[tuple[int, int]] = set()
        for (i, j) in edges:
            ca, cb = sorted((owner[i], owner[j]))
            if ca == cb or (ca, cb) in seen:
                continue
            seen.add((ca, cb))
            A, B = clusters[ca], clusters[cb]
            if {items[x][0] for x in A} & {items[y][0] for y in B}:
                continue
            link = 2.0
            for x in A:
                for y in B:
                    sim = edges.get((min(x, y), max(x, y)))
                    if sim is None:
                        link = -1.0
                        break
                    link = min(link, sim)
                if link < 0:
                    break
            if link < 0:
                continue
            key = (link, -ca, -cb)
            if best is None or key > best:
                best, best_pair = key, (ca, cb)
        if best_pair is None:
            break
        ca, cb = best_pair
        clusters[ca] = sorted(clusters[ca] + clusters.pop(cb))
        for y in clusters[ca]:
            owner[y] = ca
    out = []
    for cid in sorted(clusters):
        idx = clusters[cid]
        out.append({"runs": [items[x][0] for x in idx], "members": [items[x][1] for x in idx]})
    return out


def build_merged_row(n: int, runs: Sequence[str], members: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    """The 33-key merged row: representative = first member carrying the cluster verdict (cited first)."""
    cited_in = sum(1 for m in members if m["verdict"] == "cited")
    reloc_in = sum(1 for m in members if m["verdict"] == "relocated")
    cluster_verdict = "cited" if cited_in else ("relocated" if reloc_in else "failed")
    rep = next(m for m in members if m["verdict"] == cluster_verdict)
    claims: list[str] = []
    for m in members:
        w = m["what"].strip()
        if w and w not in claims:
            claims.append(w)
    row: dict[str, Any] = {"n": n}
    for k in REP_FIELDS:
        row[k] = copy.deepcopy(rep[k])
    row.update({
        "file": rep["target_file_resolved"],
        "runs": list(runs),
        "cited_in": cited_in,
        "relocated_in": reloc_in,
        "verified_in": cited_in + reloc_in,
        "distinct_claims": claims,
        "members": [copy.deepcopy(dict(m)) for m in members],
    })
    return row


# ---------------------------------------------------------------- merge: report

def _fmt_int(v: Any) -> str:
    return f"{v:,}" if C.is_strict_int(v) else "unrecorded"


def _telemetry_rows(runs_info: Sequence[Mapping[str, Any]]) -> tuple[list[str], dict[str, Any]]:
    lines = ["| run | model | effort | prompt tokens | cached | output tokens | seconds | est. cost (USD) |",
             "|---|---|---|---:|---:|---:|---:|---:|"]
    tot = {"prompt_tokens": 0, "cached_tokens": 0, "completion_tokens": 0, "seconds": 0.0, "cost_usd": 0.0}
    known = {k: 0 for k in tot}
    for ri in runs_info:
        meta = ri.get("meta") or {}
        usage = meta.get("usage") or {}
        pt = usage.get("prompt_tokens")
        ct = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") if usage else None
        ot = usage.get("completion_tokens")
        secs = meta.get("seconds")
        cost = (meta.get("cost_usd") or {}).get("total")
        for k, v in (("prompt_tokens", pt), ("cached_tokens", ct), ("completion_tokens", ot)):
            if C.is_strict_int(v):
                tot[k] += v
                known[k] += 1
        if isinstance(secs, (int, float)) and not isinstance(secs, bool):
            tot["seconds"] += secs
            known["seconds"] += 1
        if isinstance(cost, (int, float)) and not isinstance(cost, bool):
            tot["cost_usd"] += cost
            known["cost_usd"] += 1
        lines.append(
            f"| {ri['label']} | {meta.get('model') or 'unrecorded'} | {meta.get('effort') or 'unrecorded'} | "
            f"{_fmt_int(pt)} | {_fmt_int(ct)} | {_fmt_int(ot)} | "
            f"{f'{secs:,.1f}' if isinstance(secs, (int, float)) and not isinstance(secs, bool) else 'unrecorded'} | "
            f"{f'{cost:.4f}' if isinstance(cost, (int, float)) and not isinstance(cost, bool) else 'unrecorded'} |"
            + (f" {ri['meta_note']}" if ri.get("meta_note") else "")
        )
    n = len(runs_info)

    def cell(k: str, fmt: str) -> str:
        if not known[k]:
            return "unrecorded"
        s = format(tot[k], fmt)
        return s if known[k] == n else f"{s} ({known[k]} of {n} runs)"

    lines.append(f"| **total** | | | {cell('prompt_tokens', ',')} | {cell('cached_tokens', ',')} | "
                 f"{cell('completion_tokens', ',')} | {cell('seconds', ',.1f')} | {cell('cost_usd', '.4f')} |")
    totals = {k: (tot[k] if known[k] else None) for k in tot}
    totals["runs_with_telemetry"] = {k: known[k] for k in known}
    return lines, totals


def render_merged_report(manifest: Mapping[str, Any], merged: Sequence[Mapping[str, Any]],
                         runs_info: Sequence[Mapping[str, Any]], notes: Sequence[str]) -> str:
    """Markdown for `OUT/report.md` of a merged directory (01 section 6.1 point 4, BUG-09)."""
    nruns = len(runs_info)
    plants = manifest.get("plants", 0)
    rep: list[str] = []
    if C.is_strict_int(plants) and plants > 0:
        rep += [f"> **WARNING: this corpus contains {plants} PLANTED fault{'s' if plants != 1 else ''}.** "
                "They were written into the files under review on purpose, to measure recall; the key is in "
                "key.json and was never sent. This is a measurement, not a real review: a finding at a "
                "planted line is a hit on the plant, not a defect in the project.", ""]
    rep += [f"# driftread: {nruns} run{'s' if nruns != 1 else ''} merged", ""]
    if manifest.get("title"):
        rep += [f"**Corpus:** {manifest['title']}", ""]
    rep += [f"- corpus sha256 `{manifest.get('corpus_sha256')}`, {_fmt_int(manifest.get('corpus_bytes'))} bytes, "
            f"about {_fmt_int(manifest.get('est_tokens'))} tokens (estimate)", ""]
    rep += ["| section | role | source | commit | files |", "|---|---|---|---|---:|"]
    for s in manifest.get("sections", []):
        rep.append(f"| {s.get('name')} | {s.get('role')} | {s.get('url') or s.get('source') or ''} | "
                   f"{s.get('commit') or 'not a git source'} | {len(s.get('files', []))} |")
    rep.append("")
    tlines, _ = _telemetry_rows(runs_info)
    rep += ["## Runs", "", *tlines, "",
            "Costs are estimates at the provisional list prices in driftlib/contracts.py, not invoices.", ""]
    for note in notes:
        rep.append(f"- note: {note}")
    if notes:
        rep.append("")

    verified = sum(1 for g in merged if g["verified_in"] > 0)
    cited = sum(1 for g in merged if g["cited_in"] > 0)
    rep += [f"**{len(merged)} distinct findings**; {cited} cited in at least one run, "
            f"{verified} verified (cited or relocated) in at least one run.", ""]
    for g in merged:
        tl = _tline(g)
        mark = {"cited": "cited", "relocated": "RELOCATED", "failed": "CHECK FAILED"}[g["verdict"]]
        rep += [f"## {g['n']}. {g['file'] or g['target_file']} l.{tl if tl is not None else '?'}: "
                f"in {len(g['runs'])} of {nruns} runs; cited in {g['cited_in']}, relocated in {g['relocated_in']} ({mark})",
                ""]
        if len(g["distinct_claims"]) == 1:
            rep += [g["distinct_claims"][0], ""]
        else:
            rep += [f"The runs state {len(g['distinct_claims'])} distinct claims here:", ""]
            rep += [f"{i}. {c}" for i, c in enumerate(g["distinct_claims"], 1)] + [""]
        if g["verdict"] != "failed" and C.is_strict_int(g.get("distance_bytes")):
            rep += [f"Distance target to authority: {g['distance_bytes']:,} bytes, about "
                    f"{_fmt_int(g.get('distance_tokens'))} tokens (estimate).", ""]
        for m, lab in zip(g["members"], g["runs"]):
            far = "" if m["authority_check"] in ("exact",) or m.get("authority_line_actual") is None \
                else f", at l.{m['authority_line_actual']}"
            tfar = "" if m["target_check"] in ("exact",) or m.get("target_line_actual") is None \
                else f", at l.{m['target_line_actual']}"
            rep.append(f"- {lab} #{m['n']} ({m['verdict']}): target {m['target_file']} l.{m.get('target_line')} "
                       f"({m['target_check']}{tfar}), authority {m['authority_file']} l.{m.get('authority_line')} "
                       f"({m['authority_check']}{far})"
                       + ("" if not m["problems"] else f"; problems: {'; '.join(m['problems'])}"))
        rep.append("")
    return "\n".join(rep)


def _write_merged_report(out: str, dirs: Sequence[str], manifest: Mapping[str, Any],
                         merged: Sequence[Mapping[str, Any]], runs_info: Sequence[Mapping[str, Any]],
                         notes: Sequence[str]) -> None:
    """Write OUT/report.md for a merged directory (01 section 6.1 point 4, BUG-09).

    P2 integration: the report is rendered by driftlib.render
    (`render_markdown_report` with the merge's input directories passed as
    `run_dirs`, per Duet's T-0004 report section 9 item 2); render reads the
    manifest.json/findings.json merge has just written into OUT.
    `render_merged_report` above remains the fallback for by-path loaders
    (the T-0002 test layout), where the package import is unavailable.
    """
    if __package__:
        from . import render as _render
        try:
            _render.render_markdown_report(out, run_dirs=dirs)
        except (OSError, ValueError) as exc:
            _die(f"merge: cannot render report.md for {out}: {exc}")
        return
    _write(os.path.join(out, "report.md"), render_merged_report(manifest, merged, runs_info, notes))


def _write_merged_sarif(out: str, dirs: Sequence[str]) -> None:
    """Write OUT/findings.sarif.json for a merged directory (`merge --sarif`, E2).

    Mirrors `_write_merged_report`: the SARIF renderer is driftlib.render
    (Team Duet, T-0003), called with the merge's input directories passed as
    `run_dirs`. By-path loaders have no package render module to call, so
    the flag fails loudly there instead of silently writing nothing.
    """
    if __package__:
        from . import render as _render
        try:
            _render.render_sarif(out, run_dirs=dirs)
        except (OSError, ValueError) as exc:
            _die(f"merge: cannot render findings.sarif.json for {out}: {exc}")
        return
    _die("merge --sarif needs driftlib.render (package layout); cannot render findings.sarif.json")


def _load_sibling_render() -> Any:
    """Load the render.py beside this file, for by-path loaders (P3 fix).

    Unlike the markdown report, merge has no local fallback HTML renderer,
    so the by-path layout (the frozen suite and the ensemble tests) needs
    driftlib.render itself. render.py opens with `from .contracts import
    ...`, so it can only run under its package name: register a `driftlib`
    package shell pointing at this directory plus the contracts module this
    module already holds, then load render.py by path as `driftlib.render`
    — the way driftlib/verify.py loads contracts.py by path. Dies loudly
    when no sibling render.py exists, rather than skipping report.html.
    """
    existing = sys.modules.get("driftlib.render")
    if existing is not None:
        return existing
    import importlib.util
    import pathlib
    import types

    rpath = pathlib.Path(__file__).resolve().with_name("render.py")
    if not rpath.exists():
        _die("merge: report.html needs driftlib.render; no render.py beside ensemble.py "
             "and no package import available")
    if "driftlib" not in sys.modules:
        pkg = types.ModuleType("driftlib")
        pkg.__path__ = [str(rpath.parent)]  # type: ignore[attr-defined]
        sys.modules["driftlib"] = pkg
    if "driftlib.contracts" not in sys.modules:
        sys.modules["driftlib.contracts"] = C
    spec = importlib.util.spec_from_file_location("driftlib.render", rpath)
    if spec is None or spec.loader is None:
        _die(f"merge: cannot load {rpath} as driftlib.render")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["driftlib.render"] = mod
    spec.loader.exec_module(mod)
    return mod


def _write_merged_html(out: str, dirs: Sequence[str]) -> None:
    """Write OUT/report.html for a merged directory (01 section 7; P3 fix).

    Carbon's P3 HIGH: merge never wrote report.html and never read
    --no-html, though section 7 lists report.html among merge's outputs and
    `check` writes it. Mirrors `_write_merged_report` / `_write_merged_sarif`:
    the HTML renderer is driftlib.render (Duet, T-0004), called with the
    merge's input directories passed as `run_dirs`; by-path loaders get the
    sibling render.py via `_load_sibling_render`.
    """
    if __package__:
        from . import render as _render
    else:
        _render = _load_sibling_render()
    try:
        _render.render_html_report(out, run_dirs=dirs)
    except (OSError, ValueError) as exc:
        _die(f"merge: cannot render report.html for {out}: {exc}")


# ---------------------------------------------------------------- merge

def merge(args: Any) -> dict[str, Any]:
    """`driftread merge OUT DIR...`: union the checked findings of several runs of ONE corpus.

    Writes OUT/manifest.json (v2), OUT/findings.json (33-key merged rows, each validated by
    `validate_checked_finding_v2_invariants`), OUT/key.json (when the runs have one), OUT/report.md
    and OUT/report.html (unless `args.no_html`).
    Exit 1 (SystemExit) on a corpus sha256 mismatch, a missing or unreadable input, or a finding
    that cannot be upcast honestly. Returns a summary dict.
    """
    dirs, reals, notes = _dedupe_dirs(list(args.dirs))
    if not dirs:
        _die("merge needs at least one run directory")
    labels = _run_labels(reals)
    for note in notes:
        print(f"driftread: {note}", file=sys.stderr)

    raw_mans = [_load_json(os.path.join(d, "manifest.json"), "manifest") for d in dirs]
    for d, m in zip(dirs, raw_mans):
        if not isinstance(m, Mapping) or not isinstance(m.get("corpus_sha256"), str):
            _die(f"{d}/manifest.json: no corpus_sha256")
    shas = {m["corpus_sha256"] for m in raw_mans}
    if len(shas) != 1:
        _die("merge runs on the same corpus only (corpus_sha256 differs)")
    corpus_sha = shas.pop()

    parts = None
    for d in dirs:
        parts = _corpus_parts(d)
        if parts is not None:
            break
    if parts is None:
        _die("no run directory holds its corpus (corpus.prefix.md + corpus.task.md, or v1 corpus.md); "
             "merge needs it to check every finding honestly. Rebuild with `driftread build` "
             "and confirm the corpus_sha256 matches")
    prefix_text, task_text = parts
    if hashlib.sha256((prefix_text + "\n" + task_text).encode("utf-8")).hexdigest() != corpus_sha:
        _die("the corpus on disk does not match the manifests' corpus_sha256")

    manifest: dict[str, Any] | None = None
    for d, m in zip(dirs, raw_mans):
        try:
            up = C.upgrade_v1_manifest(m, prefix_text=prefix_text, task_text=task_text)
        except ValueError as exc:
            _die(f"{d}/manifest.json: {exc}")
        if manifest is None:
            manifest = up
    assert manifest is not None
    section_roles = C.section_roles_from_manifest(manifest)
    corpus_lines = C.index_corpus_file_lines(prefix_text)

    runs_info: list[dict[str, Any]] = []
    run_rows: list[tuple[str, list[dict[str, Any]]]] = []
    for d, lab in zip(dirs, labels):
        meta, meta_note = _run_meta(d, corpus_sha)
        usage = (meta or {}).get("usage") or {}
        pt = usage.get("prompt_tokens") if C.is_strict_int(usage.get("prompt_tokens")) else None
        rows, malformed = _load_run(d, lab, section_roles, prefix_text, corpus_lines,
                                    manifest["corpus_bytes"], pt)
        if malformed:
            notes.append(f"{lab}: {malformed} answer item(s) were not objects and are not merged "
                         f"(see {lab}/findings.json)")
        runs_info.append({"label": lab, "dir": d, "meta": meta, "meta_note": meta_note})
        run_rows.append((lab, rows))

    clusters = cluster_findings(run_rows)
    order = sorted(range(len(clusters)), key=lambda i: (
        -len(clusters[i]["runs"]),
        -sum(1 for m in clusters[i]["members"] if m["verdict"] == "cited"),
        -sum(1 for m in clusters[i]["members"] if m["verdict"] == "relocated"),
        i,
    ))
    merged = [build_merged_row(n, clusters[i]["runs"], clusters[i]["members"]) for n, i in enumerate(order, 1)]
    for row in merged:
        try:
            C.validate_checked_finding_v2_invariants(row, section_roles=section_roles, corpus_lines=corpus_lines)
        except ValueError as exc:  # e.g. every member's `what` is empty: no claim to keep (QUESTIONS.md)
            who = ", ".join(f"{lab} #{m['n']}" for lab, m in zip(row["runs"], row["members"]))
            _die(f"merged finding {row['n']} ({who}) cannot be written: {exc}")

    keys = [(d, _read(os.path.join(d, "key.json"))) for d in dirs if os.path.exists(os.path.join(d, "key.json"))]
    if keys and any(k != keys[0][1] for _, k in keys[1:]):
        _die("the runs' key.json files differ although their corpus is the same")

    os.makedirs(args.out, exist_ok=True)
    _write_json(os.path.join(args.out, "manifest.json"), manifest)
    _write_json(os.path.join(args.out, "findings.json"), merged)
    if keys:
        _write(os.path.join(args.out, "key.json"), keys[0][1])
    _write_merged_report(args.out, dirs, manifest, merged, runs_info, notes)
    if not getattr(args, "no_html", False):
        _write_merged_html(args.out, dirs)
    if getattr(args, "sarif", False):
        _write_merged_sarif(args.out, dirs)
    print(f"{len(merged)} distinct findings from {len(dirs)} runs; report.md written")
    _, totals = _telemetry_rows(runs_info)
    return {"out": args.out, "runs": labels, "findings": len(merged), "telemetry": totals, "notes": list(notes)}
