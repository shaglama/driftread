# `driftread` v2: Regression Test Spec, Verification Matrix & Contest Playbook
## Quality Assurance & Submission Operations (`03-REGRESSION-TEST-SPEC-AND-LAUNCH-PLAYBOOK.md` — Rev 7)

---

## 1. Automated Offline Verification Architecture (`< 3.0s`, Zero Network, Zero Non-Stdlib Deps)

Every Phase-0 and Phase-1 offline test run MUST be executed under **`python3 -Werror -B`** from both the parent workspace and the package directory:

```sh
TMPDIR="$PWD" python3 -Werror -B -m unittest -v suite.test_regressions_v1
(cd suite && TMPDIR="$PWD/.." python3 -Werror -B -m unittest -v test_regressions_v1.py)
python3 -Werror -B -Wall -c 'from suite import contracts'
```

| Layer | Suite File | Scope & Assertions |
|---|---|---|
| **Layer 0: Frozen Contract Gate** | `tests/test_regressions_v1.py::TestPhase0Contracts` (`27` tests / `34` total, `0` warnings under `-Werror`, `< 3.0s` — `~0.6s` in sandbox / `~1.5s` offline — passing now) | Source-coordinate Bearer + interval-union overlapping fragment redaction (covering keys/fragments intersecting the retained `Bearer ` prefix such as `"ABCDEBearer"` / `"ABCDEBearerZZZZ"`, marker-word keys, Astra's Round-2 counterexamples, 861 slices, and 400 straddle starts at `500`/`2,000`), `SavantLaunchBudget` `>=60.0s`-finite window constraint + strict zero-wait (`wait > 0.0`) admission rejecting `59.9999999995` and `math.nextafter(60.0, 0.0)` while admitting `60.0`, strict Python `int` vs Draft 2020-12 mathematical `integer` (`100.0`) billing/telemetry checks, `+120s` socket timeout margin (`>=1920s`), `.fullmatch` & non-placeholder hash checks, unified 300-case short-quote boundary matrix + NFKC-expansion quote length parity (`"abcde…"`), Snap `1..80` & `1,000..300,000` policy bounds + `actual_end_line` multiline preservation + normalized hits in `>8,000`-char lines + exact `8,000`-char core preservation + floor+remainder odd splits (`2..5`), exhaustive `9x9x3` (`4 / 5 / 72` and swapped `0 / 0 / 81`) role-aware checked-row truth table + case-insensitive role diagnostics, merged representative/member consistency, nonzero-origin float (`2.09 -> nextafter(62.09, 0.0)` rejected, `62.09` admitted) AND extreme integer clock-origin (`2**53 + 1 -> 2**53 + 60` rejected with `1.0s` wait, `2**53 + 61` admitted) direct `Fraction` TPM window expiry + read-only `@property` `tpm_window_sec`, 1,000-case seeded redaction oracle checks, selected-occurrence Snap window preservation across repeated text (`(36, 36)` vs `(36, 37)` resolved by verified span / `cited_line`), echoed line-label quotes (`"36: 36: alpha text"`), oversized multi-line numbered spans, decomposed `NFKC` (`cafe\u0301`), and nested link-label HTML (`[<b>linked</b>](url)`) across both serialized windows, `108` strict-`int` mutations (`66` float + `42` boolean replacements across `66` integer paths in `K`/`M`/`R`, verified directly by assertion), 25-field merged representative equality (including `snap_triage`) + non-null multi-member target consistency, and honest `v1 -> v2` conversion enforcing full 25-field top-level merged representative validation against one eligible member, a single closed citation/range grammar (`+1-500` & `1–500` rejected), consistent `corpus_bytes` byte-extent checks across `corpus_text`/offsets/`corpus_lines` paths, physical minimum inter-file byte separations, citation & actual-span EOF bounds before tolerances, `resolve_corpus_file` unique file selection, unique-occurrence relocation (`len(hits) == 1` even on one line), and component manifest digest checks (`prefix_sha256`/`task_sha256`); plus the four Round-7 regressions built from Astra's Round-6 reproductions and their positive controls: `test_round7_1a_*` (boolean and malformed top-level merged `snap_triage` rejected before member matching, parity with the single converter, schema `K`, and direct v2 validation), `test_round7_1b_*` (`authority_line=2` selects `A/c:2` in both member orders; no-member and globally malformed inputs still raise), `test_round7_1c_*` (285-byte prefix / 291-byte corpus: lines-only stored `100` rejected, `216`, `202`, and `100` at `corpus_bytes=302` accepted, mirrored fixture), and `test_round7_5_*` (unnumbered window keeps `[9022, 9042)` and its second line with explicit or inferred end, numbered parity for seven selector combinations, ambiguous copies raise). |
| **Layer 1: 17-Bug Functional Gate** | `tests/test_regressions_v1.py::TestDriftreadV2Regressions` (`7` tests) + Neon's 10 `repro_bug*.py` tests | Fails `7/7` on unmodified `v1` (`87e88aa`) as verified in `P0B-BASELINE-neon.md`; must pass 100% on `v2` floor build. |
| **Layer 2: Track Unit Suites** | `tests/test_{corpus,client,verify,ensemble,render}.py` | UTF-8 git filenames (`ls-tree -z` + `cat-file --batch`), run-dir self-ingestion guard, 250-line `CONT` anchors, loopback `127.0.0.1` Mock-SSE (`429 -> 200` retry sharing `SavantLaunchBudget`, `1,800s` cut, mid-JSON `length`, non-SSE 200 error) & Mock-Snap (`413` floor+remainder bisection), historical `results/*` replay (`nitwasm` 4 claims preserving `A23`), and XSS escaping (`<script>` -> `&lt;script&gt;`). |
| **Layer 3: Schema Metaschema & Dual-Layer Instance Check** | Draft 2020-12 + `validate_*_invariants` | All 4 schemas (`savant-findings.schema.json`, `checked-findings-v2.schema.json`, `manifest-v2.schema.json`, `run-meta-v2.schema.json`) validated with `Draft202012Validator.check_schema` (`jsonschema 4.10.3` on Muse's VM in `FOR-CARBON-ROUND5.md`, `jsonschema 4.23.0` in Carbon's sandbox, and `jsonschema 4.26.0` in Team Duet's Round-7 run recorded in `REVISION-NOTES-v7.md`), paired with offline `_stdlib_schema_valid` (both Draft 2020-12 mathematical-integer and strict-Python-integer modes) + `validate_*_invariants`. |

---

## 2. Live-Service & Network-Dependent Verification Register (Phase 4 Gate)

Because Phases 0–2 run strictly offline without external network access, the following items are tracked explicitly as **provisional / offline `COULD-NOT-TEST`** until executed with live network & `$SUBQ_API_KEY` in Phase 4:

1. **Public Repo URL Reachability (`BUG-15`):** Unauthenticated incognito HTTP 200 verification on `https://github.com/shaglama/driftread`, `https://github.com/alternative-intelligence-cp/nitpick`, `https://github.com/alternative-intelligence-cp/nitpick-docs`, `https://github.com/alternative-intelligence-cp/nikos`, and `https://github.com/shaglama/nitwasm` (updating `nitwasm` URL to `alternative-intelligence-cp/nitwasm` if `shaglama/nitwasm` is private).
2. **Live SubQ Savant Wire Acceptance:** Live `/v1/chat/completions` acceptance of 2-message `[prefix, task]` + `prompt_cache_key` + strict `SAVANT_RESPONSE_FORMAT` + `metadata`, recording real `prompt_tokens_details.cached_tokens` hit telemetry.
3. **Live SubQ Snap Wire Acceptance *(if Snap stretch ships)*:** Live `/v1/systemone` batch triage call recording `output_tokens == 0`, actual provider context fit against `BYTES_PER_SNAP_TOKEN = 3.0`, and probability payload shape.
4. **Live Transient `429` / `>900s` Stream Resilience:** Confirmed against live long-context runs (supplementing deterministic loopback Mock-SSE tests).

---

## 3. Pre-Submission Contest Checklist & Copy (Friday, Dec 18 — Cutoff 11:59 PM PT)

### 3.1 Contest Form Short Description (`484 / 500` Characters)
```text
driftread feeds an entire spec, codebase, and docs (up to 3.64M tokens) to SubQ Savant in ONE unchunked request to find every spec-vs-doc and spec-vs-code contradiction, mechanically verifying every quote against the numbered corpus and triaging findings with SubQ Snap. Zero dependencies (Python stdlib). Found 5 real contradictions + 1 working C++ bug in an LLVM 20 static analyzer (1.54M tokens) and a WebAssembly interpreter bug that 5 full Claude Opus reviews missed.
```

### 3.2 High-Signal X Entry Post (`@subquadratic #BuiltWithSavant #contest`)
```text
RAG misses contradictions whenever the spec rule and the doc bug land in different chunks.

We built driftread: feed an entire spec + codebase + docs (3.64M tokens) to @subquadratic Savant in ONE request, then mechanically verify every cited quote—zero chunking, zero pip dependencies.

Real receipts:
- Found a WebAssembly interpreter validation bug (1.37M tokens vs Wasm 3.0 spec) that 5 full Claude Opus reviews missed (confirmed on V8)
- Found 5 undocumented contradictions + 1 working C++ --inline-all bug in an LLVM 20 static analyzer (1.54M tokens), 0 false claims
- Byte-stable prefix caching + mechanical 3-tier quote verification stop invented citations before anyone wastes time on them

Repo + interactive 4M-window span reports:
https://github.com/shaglama/driftread

#BuiltWithSavant #contest
```

### 3.3 20-Second Demo Video Storyboard (Consistent with `checked-findings-v2.schema.json` Enums)
- **0:00–0:04:** `driftread` banner + terminal showing `1,535,558 prompt tokens in 1 request | cached input: 99.995% (100.00% rounded, $0.015355)`.
- **0:04–0:13:** `report.html` dark-navy **4M-Token Context Span Map**: highlight an arc spanning an **estimated ~3.18M tokens** (`distance_bytes` exact, `distance_tokens` estimated) from `SPECIFICATION` to `DOCUMENTATION`; scroll to side-by-side verified quote card (`[VERIFIED: cited / exact]` + optional `[SubQ Snap: genuine 0.96 · spec_contradiction]`).
- **0:13–0:20:** Show `[CHECK FAILED: target quote not found]` catching an invented `"macro"` citation automatically before human review, closing on `github.com/shaglama/driftread — Python 3.11+ stdlib only`.
