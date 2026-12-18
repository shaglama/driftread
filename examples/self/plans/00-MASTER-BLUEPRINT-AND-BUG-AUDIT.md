# `driftread` v2: Master Blueprint, 17-Bug Audit & Savant Showcase Strategy
## Architectural & Competitive Blueprint (`00-MASTER-BLUEPRINT-AND-BUG-AUDIT.md` — Rev 7)

> **Provisional External Service Notice:**
> Live Subquadratic API specifications (`subq-savant-1.4`, `subq-snap-1.3`), rate limits (`5M` TPM / `5M` Concurrent Input), list prices (`$0.10/M` uncached, `$0.01/M` cached, `$0.50/M` output; Snap `$0.04/M` input, `$0.00` output), `1,800s` silent stream cap, and projected live run spends remain **provisional design assumptions** until confirmed by authenticated Phase-4 live traces.
>
> **Scope (Randy's Middle Path):**
> - **Guaranteed Floor:** All 17 reproduced bug fixes (`BUG-01`..`BUG-17`) + `driftlib/` restructure (`build`, `run`, `check`, `score`, `merge`, `all`).
> - **Stretch Features (Descope Order: `ask` -> `Snap` -> `SARIF` -> `sweep`):** `fetch`, `html` (`report.html`), `sweep`, `--sarif`, `triage` (SubQ Snap), `ask`.

---

## 1. Strategic Positioning Against the Official Contextmaxxing Rubric

Subquadratic evaluates entries across all fitting prize categories ($20K Grand Prize, $5K Document Intelligence, $5K Coding Application / Harness, $5K Agent Workflow, $5K Most Viral) on four criteria, with **ties broken by Use of Long Context**:

1. **Use of Long Context:**
   - Contradiction detection across a complete specification, compiler codebase, and tutorial (`3.62M–3.64M` Savant tokens in archived `v1` runs) cannot be solved reliably by chunked RAG because you have no retrieval query before knowing which rule drifted, and contradicting lines sit millions of tokens apart across `SPECIFICATION`, `IMPLEMENTATION`, and `DOCUMENTATION`.
   - **v2 Upgrade:** Every verified finding records exact UTF-8 `distance_bytes` (`>= 1` across distinct target and authority files) inside `corpus.prefix.md` and displays an **estimated token separation (`distance_tokens`)** scaled by the run's whole-prompt token/byte density (`prompt_tokens / corpus_bytes`, falling back to `1 / 3.15` when usage is absent or `0`).
2. **Technical Execution:**
   - Python 3.11+ standard-library-only tool with SHA-256 manifests, deterministic mechanical quote checking, planted-fault recall measurement, natural answer-key evaluations (`nitwasm` vs V8, `NIKOS` vs LLVM 20 C++), and separated Draft 2020-12 raw vs. checked JSON Schemas paired with strict Python invariant validators.
   - **v2 Upgrade:** Fixes all **17 reproduced v1 bugs/drifts**, separates byte-stable corpus prefixes (`corpus.prefix.md`) from dynamic task prompts (`corpus.task.md`), adds 250-line SSA continuation anchors, enforces role-aware checked-row truth-table & source-provenance validation (`4 / 5 / 72` status partition in `validate_checked_finding_v2_invariants` with required `section_roles`), and gates concurrency + rolling `>= 60.0s` TPM independently with exact rational `Fraction` expiry, read-only window limits, and zero-wait-tolerance admission via `SavantLaunchBudget`.
3. **Usefulness:**
   - Archived `v1` runs caught `nitwasm` validation defect `A23` (table initializer reading a defined global, missed by 5 Claude reviews and confirmed on V8) and `NIKOS` v2.5.2 `--inline-all` pass-ordering bug `C5` + 5 documentation contradictions.
   - **v2 Stretch Polish:** Standalone zero-CDN `report.html` span visualizer, `driftread fetch` 1-command pinned shallow cloning, SARIF 2.1.0 (`--sarif`), multi-run/multi-lens `sweep`, `SubQ Snap` `/v1/systemone` batch triage, and warm-cache `ask`.
4. **Originality:**
   - Combines single-pass 4M-window long-context reading (`subq-savant-1.4`) with deterministic 3-tier mechanical quote verification (`cited` / `relocated` / `failed`) and optional System-1 probabilistic decision triage (`subq-snap-1.3`).

---

## 2. Complete 17-Bug, Edge-Case & Self-Drift Audit of `driftread` (`87e88aa`)

All 17 items below were reproduced against unmodified `v1` (`87e88aa`, `driftread.py` `610` lines, `README.md` `180` lines) in `P0B-BASELINE-neon.md`, incorporating Neon's four baseline audit corrections.

### Tier 1: Critical Data-Loss, Parser & Timeout Bugs (Floor)

- **`BUG-01` — `merge()` Collapses Distinct Bugs Sharing a Target Line (`driftread.py l.550–578`):**
  `merge()` joins cross-run findings whenever `target_file_resolved` matches within `±2` lines, ignoring `authority_file`, `authority_line`, and `what`, then prints only `best['what']`. Merging `results/nitwasm-2026-12-15-{low1,high1,low2}` collapses 4 distinct claims into 3 and drops `low2`'s marquee `A23` table-initializer bug (`instructions.rst l.1424`) into global-ordering (`modules.rst l.292`) at `exec.npk l.6297`. **Fix:** Require authority proximity (`±25` lines in same authority file) or `>= 0.55` normalized similarity on `what + authority_quote`, enforce unique run votes, target-file & `±3`-line member consistency, and full representative-member equality, and preserve all distinct `what` strings in `distinct_claims`.
- **`BUG-02` — `_parse()` First-Bracket `[1]` Hijack (`driftread.py l.415–425`):**
  `_parse()` scans every `[` and returns the first valid JSON `list`, so prose like `Note [1]:` or `sections [1, 2]:` before the JSON payload returns `[1]` and discards every real finding. **Fix:** Default to `SAVANT_RESPONSE_FORMAT` (`{"findings": [...]}`), unwrap `"findings"`, parse fenced blocks first, and score candidate arrays by valid finding-dict keys.
- **`BUG-03` — `_File` Double-Space Join Breaks Multi-Line Quotes Across Blank Lines (`driftread.py l.327–334`):**
  Empty lines (and `***` dividers under `loose=True`) append `""` to `parts`, so `' '.join(parts)` inserts two spaces `"  "` while `_norm(quote)` collapses whitespace to one space `" "`. **Fix:** Join non-empty normalized lines with single spaces (`find_quote_spans_in_lines`) while tracking exact 1-based `(start_line, end_line)` offsets across blank lines.
- **`BUG-04` — 900s Socket Timeout < 1,800s Server Cap & Dropped Telemetry (`driftread.py l.246, 274–277`):**
  `timeout=900` is shorter than `SERVER_CAP = 1800` and archived 27.3-minute runs (`1,638s`, `first_text_s = 1526.2s`), and `v1` dropped `first_reasoning_s`, `first_text_s`, and `prompt_bytes` from `out/meta.json`. *(Offline baseline verified code/mock args; live `>900s` stall recorded `COULD-NOT-TEST` offline.)* **Fix:** `SAVANT_SOCKET_READ_TIMEOUT_SEC = 1920` (`+120s` margin), restore telemetry fields (preserving unrecorded legacy fields as `None` on upcast instead of inventing `0`/`False`), and add 15s TTY progress heartbeats.
- **`BUG-05` — `_diagnose()` Misses Mid-JSON `finish_reason == "length"` Truncation & Non-SSE HTTP 200 Errors (`driftread.py l.247–304`):**
  `finish_reason == 'length' and not answer.strip()` misses runs truncated mid-JSON (`answer` non-empty, `run` exits `0`, `check` crashes); `not done_seen` with partial content can slip through; non-SSE HTTP 200 JSON error responses yield `events == 0` and discard the body. **Fix:** Fail every `finish_reason == 'length'`, fail any `not done_seen`, and capture redacted non-SSE bodies when `events == 0`.

### Tier 2: Verification Boundary, Security & Prefix-Cache Bugs (Floor)

- **`BUG-06` — `_locate()` Rejects Short Quotes Before Resolving Filenames (`driftread.py l.394–396, 452`):**
  `_locate()` rejects `<12`-char quotes before calling `_candidates()`. In archived `nikos-low2` #1, Savant cited `DOCUMENTATION/README.md l.36` with 11-char `"Only values"` (verbatim prefix of `l.36` for true finding `C4`) and failed `check`; unresolved short filenames like `"README.md"` also trigger cascading `"target is in README.md, a None section"`. **Fix:** Always resolve filenames first and apply `classify_quote_match` (`8..11` `loose`-normalized chars — including NFKC expansions like 6-char `"abcde…"` -> 8 norm chars — accepted as `"exact"` with `how="short-exact"` **only** within `offset <= 1`).
- **`BUG-07` — Range Strings (`"103-105"`, `"l.103"`) & Multi-Line End Citations Report Bogus `far` (`driftread.py l.363–367, 407–409`):**
  `_as_int("10-12")` returns `None`, mapping `off = None` to `status = 'far'` (`"target quote far (it is at l.10)"`), and multi-line matches measure `off` only from `start_line`. **Fix:** `parse_cited_line` enforces a single closed unsigned line/range grammar (`CITED_LINE_PREFIX_RE`, rejecting signed `"+1-500"` and unsupported range suffixes like `"1–500"`), `line_offset` returns `0` inside `[start_line, end_line]`, and unparseable lines follow `classify_quote_match` (`"relocated"` only for unique `>=20`-char matches, else `"bad line"`).
- **`BUG-08` — `HTTPError` Slice-Before-Redact Leak & Incomplete Bearer/Fragment Scrubbing (`driftread.py l.269, 271`):**
  At `driftread.py l.269` (`HTTPError`), `[:2000].replace(key, '<key>')` slices before redacting, leaking key prefixes straddling byte `2000` into `out/meta.json` (`l.271` already redacts before `[:500]`, though neither scrubs echoed `Authorization: Bearer ...` headers or overlapping `>=8`-char partial key echoes). **Fix:** `contracts.redact_secrets` computes all `Bearer <token>` value spans and `find_key_intervals` full-key/`>=8`-char fragment intervals in source coordinates on `raw_text` before inserting any markers (covering configured keys intersecting the retained `Bearer ` prefix while never scanning generated `<redacted-token>` markers) and slices last.
- **`BUG-16` — Prompt Ordering Busts Prefix Cache & 25k-Line Files Suffer 5-Digit Line Slip (`driftread.py l.147, 178–180, 236–237`):**
  Putting dynamic `TASK` before the 11.4 MB corpus changes byte `158` on a 1-word edit and omits `prompt_cache_key`; `DECISIONS.md` (`25,214` lines, 0 intermediate anchors) had unique 46-char quote at `l.15245` cited as `l.24245` (`run1`) and `l.23245` (`run4`). *(Live cache hit & live BPE slip recorded `COULD-NOT-TEST` offline.)* **Fix:** 2-message `[corpus.prefix.md, corpus.task.md]` split + `prompt_cache_key`, 250-line `===== CONT: ... =====` anchors on files `>300` lines, and 3-tier `cited` / `relocated` / `failed` verification.
- **`BUG-17` — `README.md` Rate-Limit Advice Violates 5M Concurrent Input Pool & Lacks Retry/Rolling-TPM Budget (`README.md l.42`, `driftread.py`):**
  `README.md l.42` advises starting one 3.6M-token run per minute, which puts `7.24M > 5.0M` concurrent input tokens in flight across overlapping 14–27 minute runs, and `driftread.py` lacks concurrency pacing, rolling 60-second TPM enforcement across fast completions/retries, and 429 retry backoff. *(Note: `v1` `driftread.py l.22` already defaults to exact `'subq-savant-1.4'`; live 429 recorded `COULD-NOT-TEST` offline.)* **Fix:** Correct `README.md l.42`, enforce `max_safe_concurrent_runs` + `min_launch_spacing_seconds` + `>=60.0s`-finite zero-wait `SavantLaunchBudget` (on both initial launches and retries), and retry zero-content `429`/`502`/`503`/`504`/`529` with exponential backoff.

### Tier 3: Reproducibility, Self-Drift & Hygiene Bugs (Floor)

- **`BUG-09` (`README.md l.54` vs `driftread.py l.568–579`):** Merged `report.md` omits the promised **PLANTED faults** warning banner, corpus title, commits, and `manifest.json`.
- **`BUG-10` (`driftread.py l.65–85, 118`):** Building `--out run1` then `--out run2` with `dir = "."` ingests `run1/` artifacts into `run2`'s prompt.
- **`BUG-11` (`driftread.py l.55–61`):** `git ls-tree` without `-z` crashes on UTF-8 paths (`docs/λ-calculus & quotes.md`) and spawns `N` `git show` subprocesses.
- **`BUG-12` (`driftread.py l.78, 121–158`):** Missing config validation allows `0` authority sections, duplicate section names, duplicate overlapping paths, and unnormalized Windows `os.sep`.
- **`BUG-13` (`driftread.py l.312–318`):** Quotes across Markdown `[label](url)` links and rST `:ref:\`label <target>\`` roles fail both `strict` and `loose` normalization.
- **`BUG-14` (`driftread.py l.187, 512–522, 541–563, 588–589`):** `score()` picks uncited hit #1 over cited hit #2 and writes no `score.json`; `all_()` crashes on 0-plant `plants.toml`; `merge` double-counts `run1` vs `./run1` and collides `a/run` vs `b/run` labels.
- **`BUG-15` (`README.md l.112, 135–141`, `examples/*/corpus.toml`):** `README.md l.138, 141` says NIKOS run 2 had `7` findings (`19 cited`), disagreeing with `results/nikos-2026-12-15-CHECKED.md` (`8 (one not cited, dropped)`, `20 findings`); missing git clones crash with raw `CalledProcessError`; `https://github.com/shaglama/nitwasm` requires live incognito HTTP 200 verification in Phase 4.
