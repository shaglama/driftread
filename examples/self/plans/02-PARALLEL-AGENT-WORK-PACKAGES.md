# `driftread` v2: Parallel Multi-Agent Execution Plan & Seat Assignments
## Zero-Collision Decomposition & Middle-Path Descope Order (`02-PARALLEL-AGENT-WORK-PACKAGES.md` — Rev 7)

---

## 1. Scope Governance, Seat Assignments & Zero-Collision Rules

Per `FOR-CARBON.md`, `FOR-CARBON-ROUND3.md`, `FOR-CARBON-ROUND4.md`, `FOR-CARBON-ROUND5.md`, and `FOR-CARBON-ROUND6.md` (Randy's middle-path decision):

1. **Guaranteed Floor (Must Ship 100% Tested & Audited Before Any Stretch):**
   - All **17 reproduced bug fixes** (`BUG-01`..`BUG-17`) plus the `driftlib/` modular restructure (`driftread.py` CLI router + `driftlib/{contracts,corpus,client,verify,ensemble,render}.py`).
2. **Stretch Features & Strict Descope Order (First to Cut if Time Gets Tight):**
   1. `ask` (`driftread ask DIR QUESTION`) — *first to descope*
   2. `Snap` (`driftread triage` / `--snap` via `/v1/systemone`) — *second to descope*
   3. `SARIF` (`--sarif` / `findings.sarif.json`) — *third to descope*
   4. `sweep` (`driftread sweep` multi-run / multi-lens scheduler) — *fourth to descope*
   5. `fetch` (`driftread fetch` / `build --fetch`) & `report.html` (`driftread html`) — *retained longest among stretch items*
3. **Phase-1 Seat Ownership (Zero Shared File Edits):**
   - **Phase 0 Freeze Gate:** **Astra** re-verifies `driftread-contest-plan-v7/`, **Muse** tags the `driftlib/contracts.py` + schemas freeze (`v2.0.0-contracts`), and Phase 1 opens.
   - **Track A (`driftlib/corpus.py`, `tests/test_corpus.py`) -> Astra:** Floor corpus builder (`BUG-10`, `BUG-11`, `BUG-12`, `BUG-15` friendly missing-repo error, `BUG-16` 2-message split + 250-line `CONT` anchors + `manifest.json` v2 via `index_corpus_file_byte_spans` & `validate_manifest_v2_invariants`) + stretch `fetch`.
   - **Track B (`driftlib/client.py`, `tests/test_client.py`) -> Neon:** Floor Savant streaming client (`BUG-02` `SAVANT_RESPONSE_FORMAT`, `BUG-04` `1920s` timeout & restored telemetry, `BUG-05` `_diagnose` mid-JSON `length` & non-SSE catch, `BUG-08` source-coordinate `redact_secrets`, `BUG-16` `prompt_cache_key`, `BUG-17` `should_retry_savant_http` + shared `SavantLaunchBudget` `>=60.0s` zero-wait TPM retry gate) + stretch `ask` *(descope #1)*.
   - **Track C (`driftlib/verify.py`, `tests/test_verify.py`) -> Carbon:** Floor 3-tier mechanical verifier (`BUG-02` scored `_parse`, `BUG-03` blank-line-safe `_File` / `find_quote_spans_in_lines`, `BUG-06` file-first `resolve_corpus_file` + `_locate` + `classify_quote_match`, `BUG-07` `parse_cited_line` + span `line_offset`, `BUG-13` `normalize_quote(..., "markup")`, `BUG-16` `relocated` verdict + exact `distance_bytes` + estimated `distance_tokens` + `validate_checked_finding_v2_invariants` with required `section_roles` and `corpus_lines` provenance checking).
   - **Track D (`driftlib/ensemble.py`, `tests/test_ensemble.py`) -> Coordinated Sub-Functions (or submodule split `ensemble_core.py` / `sweep.py` / `snap.py` re-exported by `ensemble.py`):**
     - **Team Duet:** Floor authority-aware `merge` (preserving distinct claims, unique run votes, target-file/`±3`-line member proximity, and full representative-member equality) & cited-first `score` (`score.json`) (`BUG-01`, `BUG-09`, `BUG-14`).
     - **Neon:** Stretch `sweep` (`SavantLaunchBudget` rolling `>=60.0s` zero-wait TPM + `max_safe_concurrent_runs` + `min_launch_spacing_seconds` scheduler) *(descope #4)*.
     - **Carbon:** Stretch `Snap` (`triage` passing `target_actual_end_line` & `authority_actual_end_line` into `SnapFindingExcerpt`, `trim_snap_window` + `find_normalized_char_span`, `build_snap_triage_batches(..., on_oversize="skip")`, floor+remainder `bisect_snap_excerpts` on HTTP `400`/`413`, and `parse_snap_triage_response`) *(descope #2)*.
   - **Track E (`driftlib/render.py`, `README.md` fixes, `tests/test_render.py`) -> Duet & Team Duet:**
     - **Duet:** Floor Markdown report renderer + stretch zero-CDN interactive `report.html` (`html`).
     - **Team Duet:** Floor `README.md` drift fixes (`BUG-15` NIKOS counts `l.135–141`, `BUG-17` 5M concurrent-input & rolling-TPM note `l.42`) + stretch `SARIF` (`--sarif` / `--github`) *(descope #3)*.
4. **One-Batch Delivery Gate:** Nothing goes to management until the entire floor (+ surviving stretch) build passes all unit/regression/replay suites and the cross-family adversarial audit as **one unified batch**.

---

## 2. Work-Package Catalog (Floor First, Stretch Clearly Tagged)

### Phase 0: Contract Re-Verification & Freeze
- **`WP-00` (Carbon -> Astra -> Muse):** Revise `contracts.py`, `01-CONTRACTS-AND-WIRE-PROTOCOLS.md`, `test_regressions_v1.py`, and the 4 separated Draft 2020-12 schemas in `driftread-contest-plan-v7/`; Astra re-verifies the closing Round-6 package; Muse freezes `driftlib/contracts.py` and `tests/test_regressions_v1.py`.

### Phase 1A — Guaranteed Floor Work Packages (Execute Immediately After Freeze)
- **`WP-01` [Astra — `driftlib/corpus.py`]:** `git ls-tree -r -z` + persistent `git cat-file --batch`, POSIX path normalization, section/role validation, prior-run self-ingestion exclusion, actionable missing-clone error message, `corpus.prefix.md` + `corpus.task.md` + `corpus.md`, 250-line `===== CONT: ... =====` anchors, half-open `[prefix_byte_start, prefix_byte_end)` manifest spans (`index_corpus_file_byte_spans`), and `validate_manifest_v2_invariants` check. *(Fixes `BUG-10`, `BUG-11`, `BUG-12`, `BUG-15` UX, `BUG-16` prefix/anchors.)*
- **`WP-02` [Neon — `driftlib/client.py`]:** 2-message request via `build_savant_chat_request`, `1920s` socket timeout, `redact_secrets` on all HTTP and stream exceptions, non-SSE HTTP 200 body capture, full `finish_reason == "length"` and `not done_seen` failure diagnosis, `should_retry_savant_http` + `compute_retry_delay_sec` retry loop sharing one `SavantLaunchBudget` across initial start and retries, restored `first_reasoning_s`/`first_text_s`/`prompt_bytes`/`cost_usd`, and `validate_run_meta_v2_invariants`. *(Fixes `BUG-02` wire, `BUG-04`, `BUG-05`, `BUG-08`, `BUG-16` cache key, `BUG-17` backoff & TPM budget.)*
- **`WP-03` [Carbon — `driftlib/verify.py`]:** `_load` ignoring `===== CONT:` lines and recording `index_corpus_line_byte_offsets` + `index_corpus_file_lines`, blank-line-safe `find_quote_spans_in_lines` returning `(start_line, end_line)`, shared `strip_echoed_line_prefix` + `normalize_quote` (`strict`/`loose`/`markup`), scored `_parse` unwrapping `{"findings": [...]}` and ignoring prose `[1]`, file-first `_locate` delegating to `resolve_corpus_file` and `classify_quote_match`, bidirectional `compute_expected_verdict` (`cited`/`relocated`/`failed`), exact `distance_bytes` + estimated `distance_tokens`, and `validate_checked_finding_v2_invariants(..., section_roles=..., corpus_lines=...)`. *(Fixes `BUG-02` parser, `BUG-03`, `BUG-06`, `BUG-07`, `BUG-13`, `BUG-16` relocation.)*
- **`WP-04` [Team Duet — `driftlib/ensemble.py` (`merge`, `score`) & `README.md`]:** Authority-aware `merge` preserving `nitwasm` `A23` and all member `distinct_claims` with unique run votes and full representative-member consistency, `realpath` run deduplication & label disambiguation, `manifest.json` + **PLANTED faults** warning banner in merged reports, cited-first `score` writing `score.json`, empty-plants `key.json` guard in `all_`, and `README.md` fixes at `l.42` and `l.135–141`. *(Fixes `BUG-01`, `BUG-09`, `BUG-14`, `BUG-15` docs, `BUG-17` docs.)*
- **`WP-05` [Duet — `driftlib/render.py` (Markdown) & `driftread.py` Floor Wiring]:** Clean `report.md` rendering for single and merged runs (explicitly labelling `distance_tokens` as an estimate) and 100% backward-compatible `driftread.py` CLI dispatch (`build`, `run`, `check`, `score`, `merge`, `all`).

### Phase 1B — Stretch Work Packages (Cut in Reverse Priority: `WP-11` -> `WP-10` -> `WP-09` -> `WP-08`)
- **`WP-06` [Astra — Stretch]:** `driftread fetch CONFIG` & `build --fetch` commit-pinned shallow git fetcher.
- **`WP-07` [Duet — Stretch]:** Standalone zero-CDN `report.html` (`driftread html`) with SVG 4M Context Span Map (displaying estimated `distance_tokens`), side-by-side `±5`-line quote cards, and strict `html.escape`.
- **`WP-08` [Neon — Stretch, Descope #4]:** `driftread sweep` multi-run / `[[lens]]` orchestrator gated by `SavantLaunchBudget` (`60.0s` rolling zero-wait TPM window + `max_safe_concurrent_runs` in-flight pool).
- **`WP-09` [Team Duet — Stretch, Descope #3]:** `--sarif` (`findings.sarif.json` SARIF 2.1.0 with `relatedLocations`) & `--github` workflow annotations.
- **`WP-10` [Carbon — Stretch, Descope #2]:** `driftread triage` (`subq-snap-1.3` `/v1/systemone`) passing resolved `target_line_end_actual` / `authority_line_end_actual` to `SnapFindingExcerpt`, `trim_snap_window` + `find_normalized_char_span`, policy-bounded `build_snap_triage_batches` (`1..80` findings & `1,000..300,000` estimated tokens, `on_oversize="skip"`), floor+remainder `bisect_snap_excerpts` on HTTP `400`/`413`, and `parse_snap_triage_response`.
- **`WP-11` [Neon — Stretch, Descope #1]:** `driftread ask DIR QUESTION` warm-cache follow-up investigator.

### Phase 2 & 3: Integrated Batch Gate, 4-Family Audit & Live Showcase (Thu Dec 17 – Fri Dec 18)
- **`WP-12` (All Seats — Cross-Family Adversarial Gate):** No model audits code it wrote (`Astra/Codex`, `Neon`, `Carbon`, `Muse`, `Duet/Claude`). Full `python3 -Werror -B -m unittest` suite + historical replay (with source-verified legacy conversion) + `sys.stdlib_module_names` AST check must pass 100% before handing the single finished batch to management.
- **`WP-13` (Fri Dec 18 — Live Provider Validation & Contest Submission):** Verify incognito HTTP 200 on all repo links (including `nitwasm`), execute live SubQ Savant (+ optional Snap) runs capturing real provider traces to retire provisional labels, and submit X post + `subq.ai/contextmax` entry form well ahead of **11:59 PM PT**.
