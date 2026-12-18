# `driftread` v2: Frozen Phase-0 Contracts & Subquadratic Wire Protocols
## Normative Interface, Schema & Algorithm Specification (`01-CONTRACTS-AND-WIRE-PROTOCOLS.md` — Rev 7)

> **Phase-0 Contract Wall:**
> Once Phase 0 tags `v2.0.0-contracts`, **no parallel workstream (Tracks A–E) may alter `driftlib/contracts.py` or the four JSON Schemas** without a Coordinator-approved Contract Change Request (`CCR`). Every module imports shared constants, builders, normalizers, schedulers, validators, and schemas exclusively from `driftlib.contracts`.
>
> **Provisional External Service Notice:**
> All Subquadratic endpoint URLs, versioned model IDs (`subq-savant-1.4`, `subq-snap-1.3`), context limits, organization rate pools, list prices, prefix-caching behaviors, and stream cutoffs specified below are **provisional December 2026 design assumptions** until confirmed with authenticated live provider traces in Phase 4.
>
> **Scope Alignment (Randy's Middle Path):**
> - **Guaranteed Floor:** All 17 bug fixes (`BUG-01`..`BUG-17`) plus the `driftlib/` modular restructure (`build`, `run`, `check`, `score`, `merge`, `all`).
> - **Stretch Features (Descope Order if Time Tightens: `ask` -> `Snap triage` -> `SARIF` -> `sweep`):** `fetch`, `ask`, `sweep`, `triage` (SubQ Snap), `--sarif` / `--github`, and `html` (`report.html`). Contracts for both floor and stretch live frozen in `driftlib/contracts.py` so stretch modules remain drop-in optional without touching frozen interfaces.

---

## 0. Complete Bidirectional Interface Inventory (`driftlib/contracts.py` <-> Tracks A–E)

### 0.1 Shared Symbols Exported by `driftlib/contracts.py` (100% AST Parity — 125 Top-Level Definitions, Zero Truncation)

Every top-level constant, typed constant, `Literal` alias, compiled regex, schema dictionary, dataclass, class, and function in `contracts.py` is listed **in full without ellipsis truncation** below:

| Symbol (`driftlib.contracts`) | Category | Exact Value / Signature / Shape (Zero Truncation) |
|---|---|---|
| `SAVANT_CHAT_URL_DEFAULT` | Constant (`str`) | `'https://api.subq.ai/v1/chat/completions'` |
| `SNAP_DECISIONS_URL_DEFAULT` | Constant (`str`) | `'https://api.subq.ai/v1/systemone'` |
| `SAVANT_MODEL_DEFAULT` | Constant (`str`) | `'subq-savant-1.4'` |
| `SNAP_MODEL_DEFAULT` | Constant (`str`) | `'subq-snap-1.3'` |
| `SAVANT_RAW_BINARY_WINDOW_TOKENS` | Constant (`int`) | `4194304` |
| `SAVANT_WINDOW_TOKENS` | Constant (`int`) | `4000000` |
| `SAVANT_SAFETY_OUTPUT_RESERVE` | Constant (`int`) | `200000` |
| `SAVANT_SERVER_WALL_CAP_SEC` | Constant (`int`) | `1800` |
| `SAVANT_SOCKET_READ_TIMEOUT_SEC` | Constant (`int`) | `1920` |
| `SAVANT_ORG_TPM_INPUT` | Constant (`int`) | `5000000` |
| `SAVANT_TPM_WINDOW_SEC` | Constant (`float`) | `60.0` |
| `SAVANT_ORG_CONCURRENT_INPUT` | Constant (`int`) | `5000000` |
| `SAVANT_ORG_CONCURRENT_REQS` | Constant (`int`) | `10` |
| `SAVANT_CONCURRENT_SAFETY_FACTOR` | Constant (`float`) | `0.94` |
| `SAVANT_RETRYABLE_HTTP_CODES` | Typed Constant (`tuple[int, ...]`) | `(429, 502, 503, 504, 529)` |
| `SAVANT_FATAL_HTTP_CODES` | Typed Constant (`tuple[int, ...]`) | `(400, 401, 402, 403, 413, 422)` |
| `SAVANT_MAX_RETRIES` | Constant (`int`) | `4` |
| `SAVANT_RETRY_BASE_SEC` | Constant (`float`) | `8.0` |
| `SAVANT_RETRY_CAP_SEC` | Constant (`float`) | `90.0` |
| `SAVANT_RETRY_JITTER_MIN_SEC` | Constant (`float`) | `0.5` |
| `SAVANT_RETRY_JITTER_MAX_SEC` | Constant (`float`) | `4.0` |
| `SNAP_WINDOW_TOKENS` | Constant (`int`) | `384000` |
| `SNAP_BATCH_TOKEN_BUDGET` | Constant (`int`) | `300000` |
| `BYTES_PER_SNAP_TOKEN` | Constant (`float`) | `3.0` |
| `SNAP_MAX_QUESTIONS_PER_CALL` | Constant (`int`) | `256` |
| `SNAP_QUESTIONS_PER_FINDING` | Constant (`int`) | `3` |
| `SNAP_MAX_FINDINGS_PER_BATCH` | Constant (`int`) | `80` |
| `SNAP_CONTEXT_WINDOW_RADIUS` | Constant (`int`) | `35` |
| `SNAP_EXCERPT_MAX_CHARS` | Constant (`int`) | `8000` |
| `SNAP_OVERFLOW_HTTP_CODES` | Typed Constant (`tuple[int, ...]`) | `(400, 413)` |
| `SNAP_ORG_RPM` | Constant (`int`) | `1200` |
| `SNAP_ORG_TPM` | Constant (`int`) | `6000000` |
| `SAVANT_PRICE_IN_UNCACHED` | Constant (`float`) | `0.1` |
| `SAVANT_PRICE_IN_CACHED` | Constant (`float`) | `0.01` |
| `SAVANT_PRICE_OUT` | Constant (`float`) | `0.5` |
| `SNAP_PRICE_TEXT_IN` | Constant (`float`) | `0.04` |
| `SNAP_PRICE_OUT` | Constant (`float`) | `0.0` |
| `BYTES_PER_SAVANT_TOKEN` | Constant (`float`) | `3.15` |
| `BREADCRUMB_INTERVAL_LINES` | Constant (`int`) | `250` |
| `BREADCRUMB_MIN_FILE_LINES` | Constant (`int`) | `300` |
| `PROMPT_CACHE_KEY_PREFIX` | Constant (`str`) | `'driftread-'` |
| `PROMPT_CACHE_KEY_HEX_LEN` | Constant (`int`) | `24` |
| `ZERO_SHA256` | Constant (`str`) | `'0000000000000000000000000000000000000000000000000000000000000000'` |
| `ROLES` | Typed Constant (`tuple[str, ...]`) | `('authority', 'reference', 'target')` |
| `EFFORTS` | Typed Constant (`tuple[str, ...]`) | `('low', 'high', 'max')` |
| `CONFIDENCES` | Typed Constant (`tuple[str, ...]`) | `('high', 'medium', 'low')` |
| `QUOTE_NORM_MODES` | Typed Constant (`tuple[str, ...]`) | `('strict', 'loose', 'markup')` |
| `CHECK_STATUSES` | Typed Constant (`tuple[str, ...]`) | `('exact', 'near', 'relocated', 'far_ambiguous', 'not found', 'too short', 'no such file', 'ambiguous file', 'bad line')` |
| `VERDICTS` | Typed Constant (`tuple[str, ...]`) | `('cited', 'relocated', 'failed')` |
| `HOW_TAGS` | Typed Constant (`tuple[str, ...]`) | `('file by quote', 'short-exact', 'loose', 'loose:markup')` |
| `SNAP_CLASSIFICATIONS` | Typed Constant (`tuple[str, ...]`) | `('spec_contradiction', 'doc_overclaim', 'code_defect', 'authority_ambiguity', 'false_positive_scope', 'wording_nit')` |
| `EXACT_SHORT_LINE_FLOOR` | Constant (`int`) | `8` |
| `SHORT_QUOTE_LINE_TOLERANCE` | Constant (`int`) | `1` |
| `MIN_QUOTE_NORM_CHARS` | Constant (`int`) | `12` |
| `EXACT_LINE_TOLERANCE` | Constant (`int`) | `3` |
| `NEAR_LINE_TOLERANCE` | Constant (`int`) | `50` |
| `RELOCATED_MIN_QUOTE_CHARS` | Constant (`int`) | `20` |
| `MERGE_TARGET_LINE_TOLERANCE` | Constant (`int`) | `3` |
| `MERGE_AUTHORITY_LINE_TOLERANCE` | Constant (`int`) | `25` |
| `MERGE_TEXT_SIMILARITY_THRESHOLD` | Constant (`float`) | `0.55` |
| `SECRET_MIN_FRAGMENT_LEN` | Constant (`int`) | `8` |
| `Role` | Type Alias (`Literal`) | `Literal['authority', 'reference', 'target']` |
| `Effort` | Type Alias (`Literal`) | `Literal['low', 'high', 'max']` |
| `Confidence` | Type Alias (`Literal`) | `Literal['high', 'medium', 'low']` |
| `QuoteNormMode` | Type Alias (`Literal`) | `Literal['strict', 'loose', 'markup']` |
| `SnapOversizePolicy` | Type Alias (`Literal`) | `Literal['error', 'skip']` |
| `CheckStatus` | Type Alias (`Literal`) | `Literal['exact', 'near', 'relocated', 'far_ambiguous', 'not found', 'too short', 'no such file', 'ambiguous file', 'bad line']` |
| `Verdict` | Type Alias (`Literal`) | `Literal['cited', 'relocated', 'failed']` |
| `SnapClassification` | Type Alias (`Literal`) | `Literal['spec_contradiction', 'doc_overclaim', 'code_defect', 'authority_ambiguity', 'false_positive_scope', 'wording_nit']` |
| `HEX64_RE` | Compiled Regex | `re.compile('^[0-9a-f]{64}$')` |
| `PROMPT_CACHE_KEY_RE` | Compiled Regex | `re.compile('^driftread-[0-9a-f]{24}$')` |
| `SNAP_TAG_RE` | Compiled Regex | `re.compile('^f[0-9]{3,4}$')` |
| `CITED_LINE_PREFIX_RE` | Compiled Regex | `re.compile('^[ \\t]*(?:[Ll](?:ines?)?\\.?[ \\t]*)?([1-9][0-9]*)(?:[ \\t]*(?:-|\\.\\.)[ \\t]*([1-9][0-9]*))?[ \\t]*$')` |
| `ECHOED_LINE_PREFIX_RE` | Compiled Regex | `re.compile('^\\s*\\d+:\\s+')` |
| `HOW_STRING_RE` | Compiled Regex | `re.compile('^(?:file by quote(?:, short-exact)?(?:, loose(?::markup)?)?|short-exact(?:, loose(?::markup)?)?|loose(?::markup)?)?$')` |
| `BEARER_TOKEN_RE` | Compiled Regex | `re.compile('(Bearer[ \\t]+)[^\\s"\\\'<>]+', re.IGNORECASE)` |
| `MARKUP_INLINE_RE` | Compiled Regex | `re.compile(':[a-zA-Z0-9_+-]+:`([^`<]+?)(?:\\s*<[^`>]+>)?`|\\[([^\\[\\]]+)\\]\\([^()\\s]+\\)|</?[a-zA-Z][a-zA-Z0-9-]*(?:\\s+[^<>]*)?>')` |
| `SAVANT_RAW_FINDINGS_SCHEMA` | Typed Constant (`dict[str, Any]`) | `{'type': 'object', 'additionalProperties': False, 'required': ['findings'], 'properties': {'findings': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['target_file', 'target_line', 'target_quote', 'authority_file', 'authority_line', 'authority_quote', 'what', 'confidence'], 'properties': {'target_file': {'type': 'string'}, 'target_line': {'type': 'integer'}, 'target_quote': {'type': 'string'}, 'authority_file': {'type': 'string'}, 'authority_line': {'type': 'integer'}, 'authority_quote': {'type': 'string'}, 'what': {'type': 'string'}, 'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']}}}}}}` |
| `SAVANT_RESPONSE_FORMAT` | Typed Constant (`dict[str, Any]`) | `{'type': 'json_schema', 'json_schema': {'name': 'driftread_findings_v2', 'strict': True, 'schema': {'type': 'object', 'additionalProperties': False, 'required': ['findings'], 'properties': {'findings': {'type': 'array', 'items': {'type': 'object', 'additionalProperties': False, 'required': ['target_file', 'target_line', 'target_quote', 'authority_file', 'authority_line', 'authority_quote', 'what', 'confidence'], 'properties': {'target_file': {'type': 'string'}, 'target_line': {'type': 'integer'}, 'target_quote': {'type': 'string'}, 'authority_file': {'type': 'string'}, 'authority_line': {'type': 'integer'}, 'authority_quote': {'type': 'string'}, 'what': {'type': 'string'}, 'confidence': {'type': 'string', 'enum': ['high', 'medium', 'low']}}}}}}}}` |
| `is_strict_int` | Function | `is_strict_int(val: 'Any') -> 'bool'` |
| `is_valid_nonplaceholder_sha256` | Function | `is_valid_nonplaceholder_sha256(val: 'Any') -> 'bool'` |
| `make_prompt_cache_key` | Function | `make_prompt_cache_key(prefix_sha256: 'str') -> 'str'` |
| `build_savant_chat_request` | Function | `build_savant_chat_request(prefix_text: 'str', task_text: 'str', *, prefix_sha256: 'str', corpus_sha256: 'str', effort: 'Effort' = 'low', model: 'str' = 'subq-savant-1.4', max_tokens: 'int | None' = None, structured_output: 'bool' = True, lens: 'str' = 'default') -> 'dict[str, Any]'` |
| `should_retry_savant_http` | Function | `should_retry_savant_http(status_code: 'int', committed_content_chars: 'int', attempt: 'int') -> 'bool'` |
| `compute_retry_delay_sec` | Function | `compute_retry_delay_sec(attempt: 'int', jitter: 'float | None' = None) -> 'float'` |
| `find_normalized_char_span` | Function | `find_normalized_char_span(body: 'str', raw_quote: 'str', *, start_line: 'int | None' = None, end_line: 'int | None' = None, cited_line: 'int | None' = None) -> 'tuple[int, int] | None'` |
| `trim_snap_window` | Function | `trim_snap_window(window: 'str', *, actual_line: 'int', actual_end_line: 'int | None' = None, cited_line: 'int | None' = None, quote: 'str' = '', max_chars: 'int' = 8000) -> 'str'` |
| `SnapFindingExcerpt` | Dataclass (`frozen=True`) | `Fields: tag: str; finding_n: int; savant_claim: str; target_file: str; target_cited_line: int | None; target_actual_line: int; target_quote: str; target_window: str; authority_file: str; authority_cited_line: int | None; authority_actual_line: int; authority_quote: str; authority_window: str; target_actual_end_line: int | None = None; authority_actual_end_line: int | None = None; Methods: to_state_entry(self) -> 'dict[str, Any]'` |
| `build_snap_questions_for_finding` | Function | `build_snap_questions_for_finding(tag: 'str') -> 'dict[str, dict[str, Any]]'` |
| `estimate_snap_payload_tokens` | Function | `estimate_snap_payload_tokens(payload: 'Mapping[str, Any]') -> 'int'` |
| `bisect_snap_excerpts` | Function | `bisect_snap_excerpts(excerpts: 'Sequence[SnapFindingExcerpt]') -> 'tuple[list[SnapFindingExcerpt], list[SnapFindingExcerpt]]'` |
| `build_snap_triage_batches` | Function | `build_snap_triage_batches(corpus_title: 'str', excerpts: 'Sequence[SnapFindingExcerpt]', *, model: 'str' = 'subq-snap-1.3', max_findings_per_batch: 'int' = 80, token_budget: 'int' = 300000, on_oversize: 'SnapOversizePolicy' = 'error') -> 'list[dict[str, Any]]'` |
| `parse_snap_triage_response` | Function | `parse_snap_triage_response(response_obj: 'Mapping[str, Any]', tag: 'str', *, model: 'str' = 'subq-snap-1.3') -> 'dict[str, Any]'` |
| `find_key_intervals` | Function | `find_key_intervals(text: 'str', key: 'str', min_frag: 'int') -> 'list[tuple[int, int, bool]]'` |
| `redact_key_fragments` | Function | `redact_key_fragments(text: 'str', key: 'str', min_frag: 'int' = 8) -> 'str'` |
| `redact_secrets` | Function | `redact_secrets(raw_text: 'str', api_key: 'str | None' = None, max_len: 'int' = 2000) -> 'str'` |
| `compute_savant_cost_usd` | Function | `compute_savant_cost_usd(usage: 'Mapping[str, Any] | None') -> 'dict[str, float] | None'` |
| `max_safe_concurrent_runs` | Function | `max_safe_concurrent_runs(est_prompt_tokens: 'int', *, window_tokens: 'int' = 4000000, concurrent_input_limit: 'int' = 5000000, max_concurrent_reqs: 'int' = 10) -> 'int'` |
| `min_launch_spacing_seconds` | Function | `min_launch_spacing_seconds(est_prompt_tokens: 'int', *, window_tokens: 'int' = 4000000, tpm_input_limit: 'int' = 5000000) -> 'float'` |
| `SavantLaunchBudget` | Class | `Properties (read-only): window_tokens(self) -> 'int'; safe_tpm(self) -> 'int'; safe_concurrent_pool(self) -> 'int'; max_concurrent_reqs(self) -> 'int'; tpm_window_sec(self) -> 'float'; enforce_spacing(self) -> 'bool'; Methods: __init__(self, *, window_tokens: 'int' = 4000000, tpm_input_limit: 'int' = 5000000, concurrent_input_limit: 'int' = 5000000, max_concurrent_reqs: 'int' = 10, tpm_window_sec: 'float' = 60.0, enforce_spacing: 'bool' = True) -> 'None'; validate_request_tokens(self, est_prompt_tokens: 'int') -> 'None'; in_flight_requests(self) -> 'int'; in_flight_tokens(self) -> 'int'; tokens_used_in_window(self, now: 'float') -> 'int'; seconds_until_launch_allowed(self, est_prompt_tokens: 'int', now: 'float') -> 'float | None'; record_launch(self, est_prompt_tokens: 'int', now: 'float') -> 'int'; record_completion(self, ticket_id: 'int') -> 'None'` |
| `strip_echoed_line_prefix` | Function | `strip_echoed_line_prefix(raw_quote: 'str') -> 'str'` |
| `normalize_quote` | Function | `normalize_quote(text: 'str', mode: 'QuoteNormMode' = 'loose') -> 'str'` |
| `parse_cited_line` | Function | `parse_cited_line(raw_line: 'Any') -> 'int | None'` |
| `line_offset` | Function | `line_offset(cited_line: 'int', start_line: 'int', end_line: 'int') -> 'int'` |
| `format_how_tags` | Function | `format_how_tags(tags: 'Sequence[str]') -> 'str'` |
| `estimate_token_distance` | Function | `estimate_token_distance(distance_bytes: 'int', *, corpus_bytes: 'int | None' = None, prompt_tokens: 'int | None' = None) -> 'int'` |
| `index_corpus_file_byte_spans` | Function | `index_corpus_file_byte_spans(prefix_text: 'str') -> 'dict[str, tuple[int, int]]'` |
| `index_corpus_line_byte_offsets` | Function | `index_corpus_line_byte_offsets(corpus_or_prefix_text: 'str') -> 'dict[str, list[int]]'` |
| `index_corpus_file_lines` | Function | `index_corpus_file_lines(corpus_or_prefix_text: 'str') -> 'dict[str, list[str]]'` |
| `find_quote_spans_in_lines` | Function | `find_quote_spans_in_lines(lines: 'Sequence[str]', raw_quote: 'str', mode: 'QuoteNormMode' = 'loose') -> 'list[tuple[int, int]]'` |
| `match_corpus_file_candidates` | Function | `match_corpus_file_candidates(corpus_files: 'Mapping[str, Any] | Sequence[str]', raw_file: 'str') -> 'list[str]'` |
| `resolve_corpus_file` | Function | `resolve_corpus_file(corpus_lines: 'Mapping[str, Sequence[str]]', raw_file: 'str', raw_quote: 'str') -> 'tuple[str | None, CheckStatus | None, tuple[str, ...]]'` |
| `LensSpec` | Dataclass (`frozen=True`) | `Fields: name: str; focus_prompt: str; effort: Effort = 'low'; max_findings: int = 25; Methods: none` |
| `LocateResult` | Dataclass (`frozen=False`) | `Fields: status: CheckStatus; line: int | None; end_line: int | None; file: str | None; how: str = ''; Methods: to_dict(self) -> 'dict[str, Any]', __getitem__(self, key: 'str') -> 'Any', __iter__(self) -> 'Iterator[str]', __len__(self) -> 'int'` |
| `classify_quote_match` | Function | `classify_quote_match(norm_loose_len: 'int', cited_line: 'int | None', hits: 'Sequence[tuple[int, int]]', resolved_file: 'str', base_how: 'Sequence[str]' = (), *, max_lines: 'int | None' = None) -> 'LocateResult'` |
| `section_roles_from_manifest` | Function | `section_roles_from_manifest(manifest: 'Mapping[str, Any]') -> 'dict[str, str]'` |
| `validate_section_roles_map` | Function | `validate_section_roles_map(section_roles: 'Mapping[str, str]') -> 'None'` |
| `compute_expected_verdict` | Function | `compute_expected_verdict(t_chk: 'str', a_chk: 'str', t_file_res: 'str | None', a_file_res: 'str | None', section_roles: 'Mapping[str, str]') -> 'Verdict'` |
| `verify_side_against_corpus_lines` | Function | `verify_side_against_corpus_lines(side: 'str', chk: 'str', cited_line: 'int | None', raw_quote: 'str', s_act: 'int | None', e_act: 'int | None', f_res: 'str | None', how_val: 'str', corpus_lines: 'Mapping[str, Sequence[str]]', *, raw_file: 'str | None' = None) -> 'None'` |
| `upgrade_v1_finding_row` | Function | `upgrade_v1_finding_row(row: 'Mapping[str, Any]', *, section_roles: 'Mapping[str, str]', line_byte_offsets: 'Mapping[str, Sequence[int]] | None' = None, corpus_text: 'str | None' = None, corpus_lines: 'Mapping[str, Sequence[str]] | None' = None, corpus_bytes: 'int | None' = None, prompt_tokens: 'int | None' = None) -> 'dict[str, Any]'` |
| `upgrade_v1_manifest` | Function | `upgrade_v1_manifest(man: 'Mapping[str, Any]', *, prefix_text: 'str | None' = None, task_text: 'str | None' = None) -> 'dict[str, Any]'` |
| `upgrade_v1_run_meta` | Function | `upgrade_v1_run_meta(meta: 'Mapping[str, Any]', *, corpus_sha256: 'str | None' = None) -> 'dict[str, Any]'` |
| `validate_manifest_v2_invariants` | Function | `validate_manifest_v2_invariants(manifest: 'Mapping[str, Any]') -> 'None'` |
| `validate_run_meta_v2_invariants` | Function | `validate_run_meta_v2_invariants(meta: 'Mapping[str, Any]') -> 'None'` |
| `validate_checked_finding_v2_invariants` | Function | `validate_checked_finding_v2_invariants(row: 'Mapping[str, Any]', *, section_roles: 'Mapping[str, str]', corpus_lines: 'Mapping[str, Sequence[str]] | None' = None) -> 'None'` |

### 0.2 Caller-Owned Symbols & Module Boundaries (Explicitly Outside `driftlib/contracts.py`)

To prevent boundary ambiguity, the following operations are **not** defined in `contracts.py`; they are owned exclusively by their assigned Phase-1 modules and consume `driftlib.contracts`:

| Module & Phase-1 Owner | Caller-Owned Functions / Classes | Consumes from `driftlib.contracts` |
|---|---|---|
| `driftlib/corpus.py` (**Astra**) | `_files_from_git` (`git ls-tree -z` + `git cat-file --batch`), `_files_from_dir` (run-dir poisoning guard), `_apply_plants`, `fetch`, `build`, `_estimate` | `ROLES`, `Role`, `BYTES_PER_SAVANT_TOKEN`, `BREADCRUMB_INTERVAL_LINES`, `BREADCRUMB_MIN_FILE_LINES`, `SAVANT_WINDOW_TOKENS`, `SAVANT_SAFETY_OUTPUT_RESERVE`, `SAVANT_SERVER_WALL_CAP_SEC`, `SAVANT_PRICE_IN_UNCACHED`, `SAVANT_PRICE_IN_CACHED`, `SAVANT_PRICE_OUT`, `is_valid_nonplaceholder_sha256`, `index_corpus_file_byte_spans`, `max_safe_concurrent_runs`, `validate_manifest_v2_invariants` |
| `driftlib/client.py` (**Neon**) | `_key`, `_NoRedirect`, `run`, `_diagnose`, `ask` *(stretch #1 to descope)* | `SAVANT_CHAT_URL_DEFAULT`, `SAVANT_MODEL_DEFAULT`, `SAVANT_SERVER_WALL_CAP_SEC`, `SAVANT_SOCKET_READ_TIMEOUT_SEC`, `build_savant_chat_request`, `should_retry_savant_http`, `compute_retry_delay_sec`, `SavantLaunchBudget`, `redact_secrets`, `compute_savant_cost_usd`, `validate_run_meta_v2_invariants` |
| `driftlib/verify.py` (**Carbon**) | `_File` (blank-line-safe normalized index + per-line UTF-8 prefix byte offsets), `_load` (ignores `^===== CONT: .* =====$`), `_locate`, `_parse`, `check` | `CHECK_STATUSES`, `VERDICTS`, `HOW_TAGS`, `EXACT_SHORT_LINE_FLOOR`, `SHORT_QUOTE_LINE_TOLERANCE`, `MIN_QUOTE_NORM_CHARS`, `EXACT_LINE_TOLERANCE`, `NEAR_LINE_TOLERANCE`, `RELOCATED_MIN_QUOTE_CHARS`, `LocateResult`, `strip_echoed_line_prefix`, `normalize_quote`, `parse_cited_line`, `line_offset`, `format_how_tags`, `find_quote_spans_in_lines`, `match_corpus_file_candidates`, `resolve_corpus_file`, `classify_quote_match`, `compute_expected_verdict`, `verify_side_against_corpus_lines`, `estimate_token_distance`, `index_corpus_line_byte_offsets`, `index_corpus_file_lines`, `section_roles_from_manifest`, `validate_checked_finding_v2_invariants` |
| `driftlib/ensemble.py` (**Team Duet**: `merge`/`score`; **Neon**: `sweep`; **Carbon**: `triage`) | `_overlaps`, `score` (`score.json`), `merge` (authority-aware clustering), `sweep` *(stretch #4)*, `triage` *(stretch #2)* | `MERGE_TARGET_LINE_TOLERANCE`, `MERGE_AUTHORITY_LINE_TOLERANCE`, `MERGE_TEXT_SIMILARITY_THRESHOLD`, `LensSpec`, `max_safe_concurrent_runs`, `min_launch_spacing_seconds`, `SavantLaunchBudget`, `SNAP_DECISIONS_URL_DEFAULT`, `SNAP_MODEL_DEFAULT`, `SNAP_CONTEXT_WINDOW_RADIUS`, `SNAP_OVERFLOW_HTTP_CODES`, `SnapFindingExcerpt` (populating `target_actual_end_line` & `authority_actual_end_line`), `find_normalized_char_span`, `trim_snap_window`, `build_snap_triage_batches`, `bisect_snap_excerpts`, `parse_snap_triage_response`, `section_roles_from_manifest`, `index_corpus_line_byte_offsets`, `index_corpus_file_lines`, `upgrade_v1_finding_row`, `upgrade_v1_manifest`, `upgrade_v1_run_meta` |
| `driftlib/render.py` (**Duet**: `report.html`; **Team Duet**: `SARIF`) | `render_markdown_report`, `render_html_report` (`html` subcommand), `render_sarif` (`--sarif`, *stretch #3*), `emit_github_annotations` (`--github`) | `SAVANT_WINDOW_TOKENS`, `VERDICTS`, `SNAP_CLASSIFICATIONS`, `section_roles_from_manifest`, `index_corpus_line_byte_offsets`, `index_corpus_file_lines`, `upgrade_v1_finding_row`, `upgrade_v1_manifest`, `upgrade_v1_run_meta` |
| `driftread.py` (Integration Router) | `all_`, `main` (`argparse` CLI router & exit-code enforcement, including `--fail-on-cited`) | Dispatches to `corpus`, `client`, `verify`, `ensemble`, `render` |

---

## 1. Separated JSON Schema Entry Points, Enforcement Boundary & Honest Legacy Conversion

Raw Savant wire outputs and checked disk artifacts are validated by **separate Draft 2020-12 root schemas** (with all row variants expanded inline and zero `$ref` / `$defs` indirection; all four schemas validated against the Draft 2020-12 metaschema via `Draft202012Validator.check_schema`):

1. **`savant-findings.schema.json` (`F` — Raw Wire Output Schema Only):**
   - Validates Savant's streamed JSON response object (`{"findings": [...]}`).
   - Stripped of `$schema`, `$id`, `title`, and `description` annotations, it is **byte-for-byte structurally identical** to `SAVANT_RAW_FINDINGS_SCHEMA` inside `SAVANT_RESPONSE_FORMAT`.
   - Imposes **no** `minLength: 12` or `minimum: 1` constraint on raw model strings/integers so short exact-line quotes (such as 11-character `"Only values"` in `nikos-low2` #1 or 6-character `"abcde…"` expanding to `8` characters under `NFKC`/`… -> ...`) are never rejected at decode/schema time before `check` runs.
2. **`checked-findings-v2.schema.json` (`K` — Checked & Merged `DIR/findings.json` Disk Schema Only):**
   - Root `type: "array"` schema whose `items` match `oneOf` three closed (`additionalProperties: false`) object variants:
     1. **Single-Run Checked Row (`26` required keys):** `n`, the `8` raw keys (`target_file`, `target_line` \[nullable `>= 1`\], `target_quote`, `authority_file`, `authority_line` \[nullable `>= 1`\], `authority_quote`, `what`, `confidence`), `5` target check keys (`target_check`, `target_line_actual`, `target_line_end_actual`, `target_file_resolved`, `target_how`), `5` authority check keys (`authority_check`, `authority_line_actual`, `authority_line_end_actual`, `authority_file_resolved`, `authority_how`), and `7` outcome/metric keys (`cited`, `verdict`, `verified_quote`, `distance_bytes`, `distance_tokens`, `problems`, `snap_triage`).
     2. **Merged Checked Row (`33` required keys):** all `26` single-run keys above plus `7` required merge keys (`file`, `runs`, `cited_in`, `relocated_in`, `verified_in`, `distinct_claims`, `members`, where each item in `members` validates against the complete `26`-key single-run schema).
     3. **Malformed Fallback Row (`7` required keys):** emitted when `--no-structured` encounters a non-object array item (`n`, `raw` \[`not: {"type": "object"}`\], `cited: false`, `verdict: "failed"`, `verified_quote: false`, `problem`, `problems`).
3. **`manifest-v2.schema.json` (`M` — `DIR/manifest.json`):**
   - Requires all `12` root keys (`schema_version = 2`, `title`, `breadcrumb_interval` \[`0` or `>= 50`, default `250`\], `corpus_bytes >= 2`, `corpus_sha256` \[64-hex, `not: "0"*64`\], `prefix_bytes >= 1`, `prefix_sha256` \[64-hex, `not: "0"*64`\], `task_sha256` \[64-hex, `not: "0"*64`\], `est_tokens` \[`1..4,000,000`\], `max_concurrent_runs_5m_pool` \[`1..10`\], `plants >= 0`, `sections` \[`minItems: 2`, `contains` at least one `"authority"` and one `"target"` section; non-placeholder file `sha256`\]).
4. **`run-meta-v2.schema.json` (`R` — `DIR/out/meta.json`):**
   - Requires `20` of `22` telemetry keys (`lens` and `diagnosis` optional nullable), enforces non-empty `model`, non-placeholder 64-hex `corpus_sha256` / `prefix_sha256` (`not: "0"*64`), `prompt_cache_key` matching `^driftread-[0-9a-f]{24}$` (or `null`), `max_tokens >= 1` (or `null`), `retries` in `0..4` (or `null` when unknown in legacy runs), nullable `prompt_bytes` / `seconds` / `done_seen` / `structured_output` / `events` / `reasoning_chars` (preserving unrecorded legacy telemetry as `null` instead of manufacturing `0` or `false`), typed `usage` requiring mathematical integer `prompt_tokens >= 0` when non-null (rejecting `{}`), and `usage` <-> `cost_usd` nullability parity.
5. **Honest Legacy `v1 -> v2` Conversion Policy (`upgrade_v1_finding_row`, `upgrade_v1_manifest`, `upgrade_v1_run_meta`):**
   - Archived `v1` artifacts (`results/*`) remain untouched on disk. In-memory conversion **never manufactures evidence**:
     - **Supported legacy vocabulary, strict input types, closed citation grammar & full 25-field top-level merge validation:** Legacy `findings.json` rows map `*_check == "far"` -> `"far_ambiguous"` and strip `"strict"` from `*_how` (unknown or non-string `how` tags raise `ValueError`), and parse string line citations through the single closed `CITED_LINE_PREFIX_RE` grammar (unsigned positive integers with optional `l.`/`line`/`lines` prefix and optional `-` or `..` ascending upper endpoint, rejecting leading signs like `"+1-500"`, en/em-dash ranges like `"1–500"`, reversed ranges like `"12-10"`, and range suffixes on actual lines). All string fields (`target_quote`, `authority_quote`, `target_file`, `authority_file`, `what`, `*_check`, and present `*_how`) must already be strings, `cited` / `verified_quote` must be booleans whenever present, `verdict` must be in `VERDICTS` whenever present, and legacy merged rows normalize and validate **all** supplied top-level aggregate fields (`cited`, `verified_quote`, `verdict`, `cited_in`, `relocated_in`, `verified_in`, `file`, `distinct_claims`) and **all 25 representative fields** (including `target_line`, `authority_line` and range upper bounds, `target_how`, `authority_how`, explicit `null` checks on `distance_bytes` / `distance_tokens` / `*_line_end_actual` distinguishing absent keys from explicit `None`, non-cited `problems` lists, and `snap_triage`) simultaneously against **one** eligible cluster-verdict member before copying it (never silently rewriting conflicting top-level citations, provenance tags, null distances, or diagnostics). **Rev 7 — typed top-level `snap_triage` (Astra Round 6 §1A):** a supplied non-null top-level `snap_triage` is checked for the same shape and types as schema `K` / `validate_checked_finding_v2_invariants` (a mapping with exactly the five keys, non-empty string `model`, `classification` in `SNAP_CLASSIFICATIONS`, and non-boolean `int`/`float` `genuine_prob` and `classification_confidence` in `[0, 1]` and `severity_score` in `[1, 5]`) **before** any member comparison, so `genuine_prob=True` no longer matches a member's `1.0` through Python equality (`True == 1.0`, `False == 0.0`); two well-formed numbers that are the same JSON number (`1` and `1.0`) still match, and the member's own value is the one emitted. **Rev 7 — candidate-local failures eliminate only that candidate (Astra Round 6 §1B):** globally malformed supplied line fields (wrong type, `< 1`, reversed range, range or non-line text on an actual line) are rejected once, independent of any member; whether a well-formed value fits **a given member's** file bounds (`1 <= line <= len(file)` for `*_line`, its range end, `*_line_actual`, `*_line_end_actual`) or parses under that member's check status only removes that member from the candidates, in either member order. The row is rejected only when no cluster-verdict member satisfies every supplied field (the error lists the candidate-local eliminations).
     - **Citation & actual-span EOF bounds, consistent byte-extent checks, physical separation floors & file resolution before certification:** `upgrade_v1_finding_row` requires `section_roles`; validates known byte extents against `corpus_bytes` across **all** paths (`len(corpus_text.encode("utf-8")) <= corpus_bytes` on the `corpus_text` path — permitting prefixes shorter than the combined prompt while rejecting `corpus_bytes` smaller than `corpus_text` — `last_end_off <= corpus_bytes` on `line_byte_offsets`, and minimum header+line UTF-8 extent on `corpus_lines`) **before** computing or comparing `estimate_token_distance`; rejects physically impossible inter-file byte separations (such as `distance_bytes=1` across distinct files, enforced in both `upgrade_v1_finding_row` and `validate_checked_finding_v2_invariants`); on the lines-only path (`corpus_lines` without `corpus_text` or `line_byte_offsets`) a stored `distance_bytes` must fit **one** file ordering for **both** bounds at once (**Rev 7, Astra Round 6 §1C**) — target-first needs `distance_bytes >= target_tail + authority_header + authority_prefix` **and** `target_header + target_prefix + distance_bytes + authority_tail <= corpus_bytes`, authority-first needs the mirrored pair, and the extent half applies only when `corpus_bytes` is known — so a 100-byte gap that satisfies the minimum gap only target-first (`39`) and the corpus extent only authority-first is rejected (authority-first needs a gap `>= 202`; target-first needs `302 > 291` corpus bytes); bounds **all three** of `*_line` (including range upper endpoints), `*_line_actual`, and `*_line_end_actual` (`1 <= line <= len(file)`) against `line_byte_offsets` and `corpus_lines` **before** applying tolerances or relocation; and requires `corpus_text` or `corpus_lines` before certifying any verified (`cited` / `relocated`) row so `resolve_corpus_file`, quote occurrence, tier provenance, and unique-occurrence relocation (`len(hits) == 1`) are verified against the actual corpus.
     - **Component digest comparison, authentic byte spans & exact line counts in manifests:** `upgrade_v1_manifest` requires `prefix_text` and `task_text` whenever `schema_version != 2`, compares **all** supplied digests (`corpus_sha256`, `prefix_sha256`, and `task_sha256`) and byte/worker counts against `prefix_text` + `task_text` **before** replacement (rejecting `'0'*64`, `'e'*64`, or any mismatched component digest instead of silently overwriting it), verifies exact bidirectional file set & line counts (`lines=99` on a 1-line file raises `ValueError`), and passes `est_tokens` directly to `max_safe_concurrent_runs`.
     - **No manufactured telemetry observations or conflicting hashes:** `upgrade_v1_run_meta` requires explicit `model` and `effort` in legacy `meta` (rejecting empty `{}`), rejects `'0'*64` digests, verifies `meta["corpus_sha256"] == corpus_sha256` whenever both are supplied (conflicting hashes raise `ValueError`), validates `error` / `finish_reason` / `diagnosis` as `str | None` (rejecting `error=17` in Python as well as `R`), strips `None` optional `usage` subkeys, and preserves unrecorded telemetry counters/booleans (`prompt_bytes`, `seconds`, `done_seen`, `structured_output`, `events`, `reasoning_chars`, `retries`) as `None` instead of inventing `0` or `False`.

### 1.6 Explicit Division of Static JSON Schema Enforcement vs. Python Cross-Field & Type Validation

JSON Schema Draft 2020-12 cannot compare sibling numeric fields, look up dynamic TOML section roles, check source-corpus text occurrence, or distinguish Python `int` (`100`) from an integral IEEE-754 `float` (`100.0`, which satisfies Draft 2020-12's mathematical `"type": "integer"`). Every artifact writer and test gate runs **both** the JSON Schema root and the corresponding Python validator in `driftlib.contracts`:

| Artifact & Schema | Enforced Statically by JSON Schema (`F`, `K`, `M`, `R`) | Enforced in Python (`validate_*_invariants`, Required in Write & Test Paths) |
|---|---|---|
| Raw Wire (`savant-findings.schema.json` · `F`) | Closed root `{"findings": [...]}`, closed 8-key items, JSON types (mathematical `integer` for lines), `confidence` enum. | Matched identically by `SAVANT_RAW_FINDINGS_SCHEMA` inside `SAVANT_RESPONSE_FORMAT`. |
| Checked Findings (`checked-findings-v2.schema.json` · `K`) | Root `array`, closed `26` / `33` / `7` key sets, mathematical JSON `"type": "integer"` (rejects booleans like `relocated_in: false`, accepts integral JSON floats like `2.0`), deduplicated ordered `HOW_STRING_RE`, `SECTION/path` pattern on resolved files, non-whitespace (`\S`, `minLength: 1`) raw quotes on `exact`/`near`/`relocated`/`far_ambiguous`/`not found`/`bad line` (reconciled so NFKC-expanding quotes like 6-char `"abcde…"` -> 8 norm chars pass `K`), non-null `*_line` on `exact`/`near`/`far_ambiguous` and null `*_line` on `bad line`, `distance_bytes >= 1` on verified rows and `null` distances/`snap_triage` on `failed` rows, case-insensitive `(?:[Ss][Ee][Cc][Tt][Ii][Oo][Nn]\|[Rr][Oo][Ll][Ee])` diagnostic check on `verdict == "failed"` when both quotes matched (`4 / 5 / 72` static partition when diagnostic lacks `"section"`/`"role"`, or `4 / 5 / 81` in `K` alone when `"role"`/`"section"` appears in `problems`), and merged `cited_in` / `relocated_in` / `verified_in` positivity/zero parity with `verdict`. | `validate_checked_finding_v2_invariants(row, section_roles=..., corpus_lines=...)` (**`section_roles` required**): enforces `is_strict_int` on **every** integer field (including `n`, `*_line`, `*_line_actual`, `*_line_end_actual`, `distance_bytes`, `distance_tokens`, and merged `cited_in` / `relocated_in` / `verified_in`, rejecting both integral floats like `2.0` and booleans like `False`), role-aware `4 / 5 / 72` truth-table partition (`0 / 0 / 81` when target/authority roles are swapped; rejects false failures when roles match even if `problems` mentions `"role"`), requires a case-insensitive `"section"`/`"role"` diagnostic in `problems` whenever **any** resolved side violates its required role (even if the other side is `"not found"`), enforces static `raw_file` <-> `file_resolved` / `"file by quote"` consistency, `1 <= *_line_actual <= *_line_end_actual`, governing normalized length `L = len(normalize_quote(strip_echoed_line_prefix(q), "loose"))` (`<8`, `8..11` <-> `short-exact`, `>=12`, `>=20`), exact `line_offset` thresholds (`<=1`, `<=3`, `4..50`, `>=51`), distinct `target_file_resolved != authority_file_resolved` and physical minimum inter-file UTF-8 byte separation (`distance_bytes >= min_interfile_bytes`) on verified rows, full 25-field merged representative-member equality (including `what`, `confidence`, `distance_bytes`, `distance_tokens`, `problems`, and `snap_triage`), non-null `target_file_resolved` & `±3`-line target proximity across **all** members of any multi-member cluster (`len(members) >= 2`, keeping unresolved-target or line-less failed rows as singletons `len(members) == 1`), unique `runs` labels, lossless `distinct_claims`, and (when `corpus_lines` is supplied) full `resolve_corpus_file` re-execution, citation & actual-span EOF bounds (`1 <= line <= len(lines)`), quote occurrence, unique-occurrence relocation (`len(hits) == 1`), and `how`-tag provenance. |
| Manifest (`manifest-v2.schema.json` · `M`) | Closed `12`-key root, mathematical integer `schema_version == 2`, `breadcrumb_interval` (`0` or `>=50`), non-placeholder 64-hex digests (`not: "0"*64`), `est_tokens` in `1..4,000,000`, `max_concurrent_runs_5m_pool` in `1..10`, `minItems: 2` sections containing `>=1` `"authority"` and `>=1` `"target"`, `SECTION/path` file IDs. | `validate_manifest_v2_invariants(manifest)`: closed key sets and `is_strict_int` on **every** integer field (including `schema_version`, `breadcrumb_interval`, `prefix_bytes`, `corpus_bytes`, `est_tokens`, `max_concurrent_runs_5m_pool`, `plants`, `skipped_binary`, `lines`, `prefix_byte_start`, and `prefix_byte_end`, rejecting integral floats like `3.0` and booleans), `1 <= prefix_bytes < corpus_bytes`, `max_concurrent_runs_5m_pool == max_safe_concurrent_runs(est_tokens)`, unique section names and file IDs, `file` prefixed by its owning `section.name + "/"`, `prefix_byte_end - prefix_byte_start >= len("===== FILE: <fid> =====\n")`, and monotonic non-overlapping half-open `0 <= prev_end <= prefix_byte_start < prefix_byte_end <= prefix_bytes`. |
| Run Telemetry (`run-meta-v2.schema.json` · `R`) | Closed `22`-property root (`20` required), `schema_version == 2`, non-empty `model`, non-placeholder 64-hex digests (`not: "0"*64`), `^driftread-[0-9a-f]{24}$` cache key, `max_tokens >= 1`, `retries` in `0..4` (or `null`), nullable unknown legacy telemetry counters/booleans, `usage` requiring mathematical integer `prompt_tokens >= 0` (rejecting `{}`), and `usage` <-> `cost_usd` nullability parity with all 5 cost keys. | `validate_run_meta_v2_invariants(meta)` & `compute_savant_cost_usd(usage)`: strict Python `int` (`is_strict_int`, rejecting integral floats like `total_tokens=100.0` and booleans), finite non-negative floats, `str | None` checks on `error`/`finish_reason`/`diagnosis`, `prompt_cache_key == make_prompt_cache_key(prefix_sha256)`, and exact arithmetic equality `cost_usd == compute_savant_cost_usd(usage)`. |

---

## 2. Byte-Stable 2-Message Corpus Format, Breadcrumbs & Byte Offsets (`driftlib/corpus.py`)

### 2.1 Separation of Prefix vs. Task
`build` writes three UTF-8 files (`newline='\n'`) into `DIR/`:
1. **`DIR/corpus.prefix.md` (Immutable Message 1 Content):**
   - Contains static role declarations (`ROLES = ("authority", "reference", "target")`: `authority` = final word, `reference` = supporting evidence only where authority wins on conflict, `target` = under review) plus `##### <SECTION> #####` blocks, `===== FILE: <SECTION>/<relpath> =====` headers, 1-based numbered lines (`1: ...`), periodic `===== CONT: ... =====` breadcrumbs, and trailing `##### END #####`.
   - Never contains `intro`, `task`, `lens`, `max_findings`, or JSON schema instructions.
   - Its UTF-8 byte length is `prefix_bytes` and its SHA-256 hex digest is `prefix_sha256`.
2. **`DIR/corpus.task.md` (Dynamic Message 2 Content):**
   - Contains `intro`, `TASK` (plus optional `LensSpec.focus_prompt`), and `ANSWER FORMAT` (`max_findings`). Its SHA-256 hex digest is `task_sha256`.
3. **`DIR/corpus.md` (Combined Artifact):**
   - Exact byte concatenation `corpus.prefix.md + "\n" + corpus.task.md` (`corpus_bytes = prefix_bytes + 1 + len(task_bytes)`, hashed as `corpus_sha256`).

### 2.2 Periodic 250-Line SSA Breadcrumbs & Byte/Line Indexing
- For any file with `len(lines) > BREADCRUMB_MIN_FILE_LINES` (`300`, i.e., `301+` lines), `build` inserts a non-numbered continuation line immediately before lines `251, 501, 751, ...` (`BREADCRUMB_INTERVAL_LINES = 250`; disabled when `--no-breadcrumbs` sets `breadcrumb_interval = 0`):
  ```text
  ===== CONT: SPECIFICATION/meta/specs/DECISIONS.md (lines 251..500 of 25214) =====
  ```
- **Half-Open File Byte Spans (`[prefix_byte_start, prefix_byte_end)`):** Computed by `index_corpus_file_byte_spans(prefix_text)`: `prefix_byte_start` is the 0-based UTF-8 byte index of `===== FILE: <fid> =====\n` in `corpus.prefix.md`, and `prefix_byte_end` is the UTF-8 byte index immediately before the next `===== FILE: ... =====` or `##### ... #####` header (`0 <= prefix_byte_start < prefix_byte_end <= prefix_bytes`).
- **Per-Line UTF-8 Byte Offsets & Source Lines (`index_corpus_line_byte_offsets`, `index_corpus_file_lines`):** Record `offsets[fid][i - 1]` (exact 0-based UTF-8 byte start of numbered line `i`) and `lines[fid][i - 1]` (unnumbered line text, including empty numbered lines `2:` / `2: `), skipping `^===== CONT: .* =====$` lines and stopping at `##### END #####`.

---

## 3. SubQ Savant (`subq-savant-1.4`) Wire, Billing, Rolling-TPM Budget & Redaction Contracts

### 3.1 Request Payload (`build_savant_chat_request`)
`POST` to `SAVANT_CHAT_URL_DEFAULT` (`https://api.subq.ai/v1/chat/completions`). Calling `build_savant_chat_request(...)` on the exact `messages[0]["content"]` and `messages[1]["content"]` strings below — where `SHA-256(messages[0]["content"])[:24] == "f6fc559ceac473d55e62efc3"` and `SHA-256(messages[0]["content"] + "\n" + messages[1]["content"]) == "bcec13e8ae9930d0d4e40d7a44dd837b04e842032b50a40456796d732c693cf7"` — produces the exact JSON payload below (verified via `json.loads` and `hashlib.sha256`):

```json
{
  "model": "subq-savant-1.4",
  "messages": [
    {
      "role": "user",
      "content": "##### AUTHORITY #####\n\n===== FILE: SPEC/SPEC.md =====\n1: Max payload 1024.\n"
    },
    {
      "role": "user",
      "content": "TASK: find contradictions.\n\nANSWER FORMAT: JSON object with findings array.\n"
    }
  ],
  "stream": true,
  "stream_options": {
    "include_usage": true
  },
  "reasoning_effort": "low",
  "prompt_cache_key": "driftread-f6fc559ceac473d55e62efc3",
  "metadata": {
    "app": "driftread-v2",
    "corpus_sha256": "bcec13e8ae9930d0d4e40d7a44dd837b04e842032b50a40456796d732c693cf7",
    "effort": "low",
    "lens": "default"
  },
  "response_format": {
    "type": "json_schema",
    "json_schema": {
      "name": "driftread_findings_v2",
      "strict": true,
      "schema": {
        "type": "object",
        "additionalProperties": false,
        "required": [
          "findings"
        ],
        "properties": {
          "findings": {
            "type": "array",
            "items": {
              "type": "object",
              "additionalProperties": false,
              "required": [
                "target_file",
                "target_line",
                "target_quote",
                "authority_file",
                "authority_line",
                "authority_quote",
                "what",
                "confidence"
              ],
              "properties": {
                "target_file": {
                  "type": "string"
                },
                "target_line": {
                  "type": "integer"
                },
                "target_quote": {
                  "type": "string"
                },
                "authority_file": {
                  "type": "string"
                },
                "authority_line": {
                  "type": "integer"
                },
                "authority_quote": {
                  "type": "string"
                },
                "what": {
                  "type": "string"
                },
                "confidence": {
                  "type": "string",
                  "enum": [
                    "high",
                    "medium",
                    "low"
                  ]
                }
              }
            }
          }
        }
      }
    }
  }
}
```

- **Guardrails enforced by `build_savant_chat_request` & `make_prompt_cache_key`:**
  1. `temperature` is **never** included in the payload (Savant 1.4 rejects `temperature != 1`).
  2. Wire digests and tags (`prefix_sha256`, `corpus_sha256`, `prompt_cache_key`, Snap `tag`) are validated with **full-string `.fullmatch()`** and `is_valid_nonplaceholder_sha256` so trailing newlines (`"a"*64 + "\n"`, `"f001\n"`) and all-zero `'0'*64` hashes always raise `ValueError`.
  3. `--no-structured` sets `structured_output=False`, omitting `response_format`; `--max-tokens N` (`N >= 1`) sets `"max_tokens": N`.
  4. Socket per-read timeout applied by `client.py` is `SAVANT_SOCKET_READ_TIMEOUT_SEC = 1920` (`SAVANT_SERVER_WALL_CAP_SEC + 120`, giving a full 120-second margin above SubQ's provisional `1,800s` / 30-minute silent stream cap).

### 3.2 Zero-Content Retry & Backoff Contract (`should_retry_savant_http`, `compute_retry_delay_sec`)
- Retries are attempted **if and only if** `committed_content_chars == 0` (any non-zero integer, positive or negative, returns `False`), `0 <= attempt < SAVANT_MAX_RETRIES` (`4`), and `status_code in SAVANT_RETRYABLE_HTTP_CODES` (`(429, 502, 503, 504, 529)`).
- `SAVANT_FATAL_HTTP_CODES` (`(400, 401, 402, 403, 413, 422)`) and unlisted codes (such as `500`) never retry.
- Every retry start shares the caller's `SavantLaunchBudget` instance (`record_launch`), and `out/meta.json` records `retries` in `0..4` for that `run` invocation.
- Delay for 0-based `attempt` is `min(SAVANT_RETRY_CAP_SEC, (2 ** attempt) * SAVANT_RETRY_BASE_SEC + jitter)` (`8.0s` base, `90.0s` cap, default uniform `jitter` in `[0.5, 4.0]`).

### 3.3 List-Price Billing Accounting (`compute_savant_cost_usd`)
- Provisional list rates per `1,000,000` tokens: `SAVANT_PRICE_IN_UNCACHED = 0.10`, `SAVANT_PRICE_IN_CACHED = 0.01`, `SAVANT_PRICE_OUT = 0.50`.
- `compute_savant_cost_usd(usage)`:
  - Returns `None` when `usage` is `None`, empty `{}`, or lacks a non-null `"prompt_tokens"` entry.
  - Validates **all** present usage fields (`prompt_tokens`, `completion_tokens`, `total_tokens`, `prompt_tokens_details.cached_tokens`, `completion_tokens_details.reasoning_tokens`) as non-negative **strict Python `int`** values (`is_strict_int(v) and v >= 0`), raising `ValueError` on booleans, strings, floats (including integral floats like `100.0`, which JSON Schema's mathematical `"type": "integer"` accepts but Python rejects), negative integers, non-mapping `*_details`, or explicit `null` on optional integer subkeys.
  - Clamps `cached_tokens = min(prompt_tokens, cached_raw)` and `uncached_tokens = prompt_tokens - cached_tokens`.
  - Charges `completion_tokens` (default `0` when key is omitted) **once** at `SAVANT_PRICE_OUT` (`$0.50/M`), covering reasoning + visible output tokens without double-counting `reasoning_tokens`.
  - Returns `5` float fields rounded to 6 decimal places: `uncached_input`, `cached_input`, `output`, `total`, and `cache_savings`.

### 3.4 Independent Rolling-60s TPM Budget & Concurrent Pool (`max_safe_concurrent_runs`, `min_launch_spacing_seconds`, `SavantLaunchBudget`)
- **In-Flight Worker Count (`max_safe_concurrent_runs(est_prompt_tokens)`):**
  - Rejects `bool`, `<= 0`, `> window_tokens` (`SAVANT_WINDOW_TOKENS = 4,000,000`), or `> int(concurrent_input_limit * 0.94)` (`4,700,000`) with `ValueError`.
  - For valid estimates `1..4,000,000`, returns `min(max_concurrent_reqs, safe_pool // est_prompt_tokens)` (`1..10`).
  - Corpus size `> 3,800,000` (`SAVANT_WINDOW_TOKENS - SAVANT_SAFETY_OUTPUT_RESERVE`) triggers `build`'s low-output-headroom warning.
- **Steady-State Spacing (`min_launch_spacing_seconds(est_prompt_tokens)`):**
  - Rejects `bool`, `<= 0`, `> window_tokens`, and **any single request exceeding `safe_tpm = int(tpm_input_limit * 0.94)`** with `ValueError`.
  - Returns exact unrounded `(est_prompt_tokens / safe_tpm) * SAVANT_TPM_WINDOW_SEC` (`> 0.0` even for `1` token).
- **Independent Rolling 60-Second Launch Budget (`SavantLaunchBudget`, `SAVANT_TPM_WINDOW_SEC = 60.0`):**
  - **Read-Only Window & Limit Protection (`>= 60.0s` finite, `__slots__` + `@property`):** `__init__` requires `tpm_window_sec` to be a finite `int | float` (not `bool`, not `NaN`/`inf`) with exact `Fraction(tpm_window_sec) >= Fraction(SAVANT_TPM_WINDOW_SEC)` (`60.0`), and exposes `window_tokens`, `safe_tpm`, `safe_concurrent_pool`, `max_concurrent_reqs`, `tpm_window_sec`, and `enforce_spacing` as read-only `@property` attributes backed by `__slots__` so post-construction reassignment (`tpm_window_sec = 30` or `NaN`) raises `AttributeError`.
  - **Exact Rational Expiry Comparison & Zero-Wait Admission (Arbitrary-Precision Integer & Float Origins):** Active rolling-window membership and remaining wait are evaluated in exact rational arithmetic by constructing `fractions.Fraction(now)` and `fractions.Fraction(tpm_window_sec)` **directly from the supplied integer or float value** without intermediate `float(...)` conversion: a launch at `ts` remains active iff `(Fraction(now) - Fraction(ts)) < Fraction(tpm_window_sec)`, and any positive rational remaining wait is converted to a strictly positive `float >= rem_q` (closing both nonzero-origin float64 rounding such as `start = 2.09`, `now = math.nextafter(start + 60.0, 0.0)` and extreme integer clock origins above `2**53` such as `start = 2**53 + 1`, `now = 2**53 + 60` where 59 seconds have elapsed). `record_launch(est_prompt_tokens, now) -> ticket_id` rejects **every** positive wait (`if wait > 0.0: raise ValueError`, zero tolerance) and verifies `active_window_sum + est_prompt_tokens <= safe_tpm` at admission.
  - `record_completion(ticket_id)` (requiring `is_strict_int(ticket_id)`) frees only the active in-flight worker slot while retaining the launch in the rolling window until `Fraction(now) - Fraction(ts) >= Fraction(tpm_window_sec)`. Callers (`client.py` and `sweep`) share one `SavantLaunchBudget` across initial starts and retries.

### 3.5 Source-Coordinate Bearer & Interval-Union Secret Redaction (`redact_secrets`, `redact_key_fragments`, `find_key_intervals`)
`redact_secrets(raw_text, api_key=None, max_len=2000)` executes in source coordinates before character slicing so generated markers are never scanned while configured keys intersecting the retained `Bearer ` prefix are never missed:
1. **Stage 1 (Source-Coordinate Detection Before Any Marker Insertion):** On the original `raw_text`:
   - Finds all unquoted `BEARER_TOKEN_RE` (`(Bearer[ \t]+)[^\s"'<>]+`, case-insensitive) **token value** spans `[m.end(1), m.end())` (leaving the `"Bearer "` scheme prefix `[m.start(), m.end(1))` in source coordinates).
   - For `key = (api_key or "").strip()`, `find_key_intervals(raw_text, key, 8)` computes the merged interval union of all full-key matches and `>= 8`-char (`SECRET_MIN_FRAGMENT_LEN`) contiguous `key` substrings across the **entire** original `raw_text` (including across `"Bearer "` boundaries).
2. **Stage 2 (Unified Interval Merge & Atomic Substitution):**
   - Any key/fragment interval completely contained inside a Bearer `<token>` value span (`m.end(1) <= ks and ke <= m.end()`) is subsumed by that Bearer `<token>` span (`<redacted-token>`), preserving `"Bearer <redacted-token>"`.
   - Any key/fragment interval outside a Bearer `<token>` span — including configured keys or `>= 8`-char fragments that end inside or cross the retained `"Bearer "` prefix (e.g., `"test ABCDEBearer ok"` with `api_key="ABCDEBearer"` -> `"test <redacted-key> <redacted-token>"`, and with `api_key="ABCDEBearerZZZZ"` -> `"test <redacted-key-fragment> <redacted-token>"`) — is merged and replaced with `<redacted-key>` (when covering a full `key`) or `<redacted-key-fragment>`.
   - Because all intervals are computed on `raw_text` before any marker text exists, synthetic keys containing marker words (`"my-redacted-token-secret"`, `"Bearer <redacted-token>"`) never corrupt emitted markers.
3. **Stage 3 (Unicode Code-Point Slice Last):** Slices the fully scrubbed result to `result[:max_len]`.

---

## 4. SubQ Snap (`subq-snap-1.3`) Batch Triage, Window Trimming & Overflow Contract (`driftlib/ensemble.py` — Stretch #2)

- **Endpoint & Provisional Quotas:** `POST` to `SNAP_DECISIONS_URL_DEFAULT` (`https://api.subq.ai/v1/systemone`) with `SNAP_MODEL_DEFAULT` (`"subq-snap-1.3"`), `SNAP_WINDOW_TOKENS = 384_000`, `SNAP_ORG_RPM = 1_200`, `SNAP_ORG_TPM = 6_000_000`, `SNAP_PRICE_TEXT_IN = 0.04` USD/M input tokens, and `SNAP_PRICE_OUT = 0.00`.
- **Span- & Normalization-Preserving Window Trimming (`SnapFindingExcerpt`, `trim_snap_window`, `find_normalized_char_span`):**
  - Only findings with `verified_quote == True` (`verdict in ("cited", "relocated")`) are sent to Snap; `"failed"` rows must have `snap_triage: null`.
  - `SnapFindingExcerpt` carries optional `target_actual_end_line: int | None = None` and `authority_actual_end_line: int | None = None` (`>= actual_line` when present) and forwards **both** `actual_end_line` and `cited_line` (`target_cited_line` / `authority_cited_line`) to `trim_snap_window(..., actual_line=..., actual_end_line=..., cited_line=...)` in `to_state_entry()`.
  - When `actual_end_line` is `None`, `trim_snap_window` enumerates **all** normalized unnumbered `quote` occurrences (`strict` -> `loose` -> `markup`) starting at `actual_line` and resolves competing spans (e.g., `(36, 36)` vs `(36, 37)` on repeated text) by `line_offset(cited_line, start, end)` identically to `classify_quote_match`.
  - **Evidence Priority Over Truncation Markers:** If the raw resolved line span `core_raw` fits within `SNAP_EXCERPT_MAX_CHARS` (`len(core_raw) <= 8,000`, including an exact `8,000`-char core with surrounding neighbor lines), `trim_snap_window` preserves `100%` of `core_raw` intact and attaches compact `...` markers only if remaining characters permit — never clipping the tail of an exact-fit resolved span to make room for `...[truncated]`.
  - **Selected-Occurrence Unnumbered Span Mapping & Centering (`find_normalized_char_span`):** Only when `len(core_raw) > 8,000` (or the window is unnumbered) does `trim_snap_window` clip inside the span: `find_normalized_char_span(core_raw, quote, start_line=actual_line, end_line=inferred_end, cited_line=cited_line)` searches the **unnumbered source view first** across `strict` -> `loose` -> `markup` (never scanning synthetic `<lineno>: ` prefixes before stripping labels, so quotes echoing line labels like `"36: 36: alpha text"` match the source text at `[9016, 9030)` rather than synthetic `[0, 14)`), enumerates every normalized occurrence with its `(hit_start_line, hit_end_line)` line span (handling whole-string `NFKC` accents like `"cafe\u0301"` and nested `:role:` -> `[label](url)` -> `<tag>` markup like `"foo [<b>linked</b>](url) text"`), selects the occurrence spanning `(actual_line, inferred_end)` (preserving `(36, 37)` at `[9026, 9050)` over an earlier `(36, 36)` copy at `[4, 24)`), maps that chosen occurrence back to `core_raw` character coordinates, preserves the active `<line>: ` prefix, and centers the `<= 8,000`-character window around the verified occurrence in both `target_window` and `authority_window`.
  - **Unnumbered Windows Keep the Verified Occurrence (Rev 7, Astra Round 6 §5):** A window with no `<lineno>: ` label and no `CONT` anchor on any line has no absolute line coordinates, so `find_normalized_char_span` tags every normalized occurrence with the **physical** lines it covers and takes the physical line an occurrence starts on as `actual_line`. With an end line, only occurrences covering exactly `end - actual_line + 1` physical lines qualify; qualifying occurrences that start on one physical line are ranked exactly as in numbered text (exact span, else minimum `line_offset(cited_line, start, end)`, else a span at least as long as the quote, ties to the earliest position), and that verified interval is the one carried into the clip. If no occurrence covers exactly that many physical lines in any of `strict` -> `loose` -> `markup`, the line-count requirement is dropped and the occurrences of the first tier that found any are ranked without it: when they all start on one physical line, the minimum `line_offset(cited_line, actual_line, actual_line + covered_lines - 1)` wins (without `cited_line`, an occurrence covering at least as many lines as the quote), ties to the earliest position; when they start on different physical lines, the same `ValueError` is raised. A lone single-line occurrence is therefore returned for a requested two-line span: `("z"*9000) + " alpha text beta text\n" + ("y"*1000)` with actual `40..41` gives `[9001, 9021)`, and `trim_snap_window` keeps that quote in the clip. For `"alpha text beta text " + "x"*9000 + " alpha text\nbeta text " + "y"*1000` with actual `1..2` (or `36..37`) the result is `[9022, 9042)`, matching the numbered control `[9025, 9048)`, with an explicit or an inferred end line. When qualifying occurrences start on **different** physical lines (for example two identical single-line copies), the mapping is ambiguous and `find_normalized_char_span` / `trim_snap_window` / `SnapFindingExcerpt.to_state_entry()` raise `ValueError` instead of silently keeping the earliest copy; callers avoid this by passing numbered `<line>: ...` windows. Lookups with no `start_line`, `end_line`, or `cited_line`, windows of at most `8,000` characters, and unnumbered windows whose quote is absent or empty behave as before.
- **Policy Ceilings, Authorized Overrides & Overflow Recovery (`build_snap_triage_batches`, `bisect_snap_excerpts`):**
  - Tags must **full-match** `SNAP_TAG_RE` (`^f[0-9]{3,4}$`, no trailing newline) and be unique across the call.
  - **Empty input (`excerpts = []`):** Returns `[]` (`0` HTTP requests).
  - **Frozen Policy Bounds (`1..80` & `1,000..300,000`):** Every batch obeys `1 <= max_findings_per_batch <= SNAP_MAX_FINDINGS_PER_BATCH` (`80` -> `240 <= 256` questions) and `1_000 <= token_budget <= SNAP_BATCH_TOKEN_BUDGET` (`300,000` estimated tokens at `BYTES_PER_SNAP_TOKEN = 3.0`). Both lower bounds (`1` and `1,000`) and upper bounds (`80` and `300,000`) are strict; out-of-range or boolean values raise `ValueError`.
  - **Local Single-Item Overflow (`on_oversize: "error" | "skip"`):** Single items exceeding `token_budget` raise `ValueError` (`"error"`, default) or are skipped (`"skip"`).
  - **Live Provider Context-Overflow Recovery (`SNAP_OVERFLOW_HTTP_CODES = (400, 413)`, `bisect_snap_excerpts`):** If `/v1/systemone` rejects a batch of `N >= 2` findings with HTTP `400` or `413`, `triage` splits the batch via `bisect_snap_excerpts(batch_excerpts)` into **floor (`N // 2`) and remainder (`N - N // 2`)** sub-batches (e.g., `2 -> 1+1`, `3 -> 1+2`, `4 -> 2+2`, `5 -> 2+3`, preserving order without loss) and retries each half sequentially; if a singleton (`N == 1`) is rejected with `400`/`413`, `triage` leaves `snap_triage = None` on that row, logs a warning, and continues.
- **Parseable Wire Example (Generated Verbatim by `build_snap_triage_batches`, Verified via `json.loads`):**

```json
{
  "model": "subq-snap-1.3",
  "state": {
    "corpus_title": "NIKOS static analyzer: its documentation against its implementation",
    "findings": {
      "f001": {
        "finding_n": 2,
        "savant_claim": "The moved-from set is only ever inserted into; nothing erases it on reassignment.",
        "target_file": "DOCUMENTATION/doc/USAGE.md",
        "target_cited_line": 194,
        "target_actual_line": 193,
        "target_quote": "Reassigning the object clears the mark.",
        "target_window": "192:   reported as an error when null.\n193:   Reassigning the object clears\n194:   the mark.",
        "authority_file": "IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp",
        "authority_cited_line": 86,
        "authority_actual_line": 86,
        "authority_quote": "this->_moved_from.insert(addr);",
        "authority_window": "85:   if (is_move) {\n86:     this->_moved_from.insert(addr);\n87:   }"
      }
    }
  },
  "questions": {
    "f001_genuine": {
      "type": "noul",
      "instructions": "Evaluate item 'f001' in state.findings. Does the TARGET excerpt make a factual claim or implement behavior that genuinely contradicts the AUTHORITY excerpt (rather than merely omitting detail, using narrower tutorial scope, or pointing at ambiguity in the authority itself)?",
      "criteria": {
        "true": "Target states or implements something directly incompatible with Authority.",
        "false": "Target and Authority are compatible once scope, context, or defaults are read accurately."
      }
    },
    "f001_class": {
      "type": "choice",
      "instructions": "Classify item 'f001' in state.findings into the single best category.",
      "criteria": {
        "spec_contradiction": "Target prose directly contradicts an explicit rule in Authority.",
        "doc_overclaim": "Target documentation promises stronger guarantees or broader behavior than Authority implements.",
        "code_defect": "Target source code violates an explicit validation, boundary, or execution rule in Authority.",
        "authority_ambiguity": "Authority itself contains conflicting or un-narrowed wording rather than a Target fault.",
        "false_positive_scope": "No real contradiction; Target describes a narrower example or executable-only context.",
        "wording_nit": "Technically imprecise phrasing or boundary off-by-one in prose with negligible reader impact."
      }
    },
    "f001_severity": {
      "type": "score",
      "instructions": "Rate the practical engineering severity of item 'f001' if genuine.",
      "criteria": [
        "1: Non-issue / false positive",
        "2: Minor wording or cosmetic boundary nit",
        "3: Confusing documentation drift that misleads users",
        "4: Clear specification contradiction or broken CLI/API contract",
        "5: Critical soundness, memory-safety, or spec-compliance bug"
      ]
    }
  }
}
```

- **Response Normalization (`parse_snap_triage_response`):** Extracts `<tag>_genuine` (`[0.0, 1.0]`), `<tag>_class` (`SNAP_CLASSIFICATIONS` argmax + `classification_confidence` in `[0.0, 1.0]`), and `<tag>_severity` (expected value in `[1.0, 5.0]`), returning the closed 5-key `snap_triage` object.

---

## 5. Unified 3-Tier Quote Verification, Bidirectional Truth Table & Estimated Token Distance (`driftlib/verify.py`)

### 5.1 Normalization Modes & Governing Quote Length (`strip_echoed_line_prefix`, `normalize_quote`, `find_quote_spans_in_lines`)
1. **`strict`:** Unicode `NFKC`, unify dashes `‐‑‒–—―−` -> `-`, curly quotes -> `'`/`"`, `…` -> `...`, collapse whitespace runs to single `' '`, strip outer whitespace.
2. **`loose`:** `strict` plus stripping inline emphasis/code punctuation `` [`*_] `` before whitespace collapse/strip.
3. **`markup`:** Collapses reStructuredText roles `:role:\`label <target>\`` -> `label`, Markdown links `[label](url)` -> `label`, and inline HTML tags `<tag>label</tag>` -> `label`, then applies `loose` (adds `"loose:markup"` via `format_how_tags`).
- **Governing Length (`L`):** Strip any echoed line prefix via `q = strip_echoed_line_prefix(raw_quote)` (`^\s*\d+:\s+`). All length thresholds are evaluated on **`L = len(normalize_quote(q, "loose"))`** (so 12 spaces `"            "` has `L = 0 < 8` -> `"too short"`, while 6-char `"abcde…"` normalizes to `"abcde..."` with `L = 8` and is accepted by **both** `K` and Python when matched within `±1` line with `"short-exact"`).

### 5.2 Complete Locator & Short-Quote Decision Table (`resolve_corpus_file` + `classify_quote_match`)
1. **Resolve File First (`match_corpus_file_candidates` + `resolve_corpus_file`, Fixes `BUG-06`):**
   - `match_corpus_file_candidates(files, fname)` matches normalized `fname` by exact `SECTION/relpath` ID, then `/`-boundary suffix (`fid.endswith("/" + q)`), then case-insensitive exact / `/`-boundary suffix.
   - `1` candidate match -> `resolved_file = cands[0]`, `base_how = ()` (`"file by quote"` is forbidden when `len(cands) == 1`).
   - `0` or `2+` candidate matches -> attempt quote-based disambiguation across `pool = cands or list(files)` **only if `L >= MIN_QUOTE_NORM_CHARS` (`12`)**. A file is selected iff **exactly one** file in `pool` matches `raw_quote` across `QUOTE_NORM_MODES` (setting `base_how = ("file by quote",)`). If `L < 12` or `0` / `2+` files in `pool` match (e.g. identical hits in `T/a` and `T/sub/a` for `fname = "a"`), return `LocateResult("ambiguous file" if cands else "no such file", None, None, None, "")`.
2. **Parse & Bound Cited Line (`parse_cited_line`, Fixes `BUG-07`):** `cited = parse_cited_line(raw_line)` (`int >= 1` or `None`, parsed via the single closed full-string `CITED_LINE_PREFIX_RE` grammar: unsigned positive ASCII integers with optional `l.`/`line`/`lines` prefix and optional `-` or `..` ascending upper endpoint, returning `None` for signs like `"+1-500"`, en/em-dash suffixes like `"1–500"`, or reversed ranges like `"12-10"`). On a resolved file of `n_lines = len(files[resolved_file])`, any stored citation `cited > n_lines` (past EOF) is rejected with `ValueError` **before** tolerance or relocation rules run (`classify_quote_match(..., max_lines=n_lines)`, `verify_side_against_corpus_lines`, and `upgrade_v1_finding_row`); in live `verify.py`, an out-of-range raw model integer `> n_lines` fails as `"too short"` (`L < 8`), `"not found"` (`0` hits), or `"bad line"` (`cited = None`) and never certifies as `"exact"`, `"near"`, or `"relocated"`.
3. **Search Tiers (`find_quote_spans_in_lines`) & Apply `classify_quote_match(L, cited, hits, resolved_file, base_how, max_lines=n_lines)`:**
   - **Unique Occurrence Definition:** `find_quote_spans_in_lines` returns one `(start_line, end_line)` entry **per normalized substring occurrence** (including multiple occurrences on the same line), so `len(hits) == 1` requires a unique normalized substring occurrence in `resolved_file` rather than merely a unique line span.
   - **`L < 8` (`EXACT_SHORT_LINE_FLOOR`):** Return `status = "too short"`, `line = None`, `end_line = None`, `file = resolved_file`.
   - **`8 <= L <= 11` (Short-Quote Window):**
     - `0` hits in `resolved_file` -> `"not found"`.
     - `cited is None` -> `"bad line"` (short quotes never relocate).
     - Nearest hit has `line_offset(cited, start, end) <= SHORT_QUOTE_LINE_TOLERANCE` (`1`, i.e., offset `0` or `1`) -> `"exact"` with `how` including `"short-exact"`.
     - Nearest hit has `offset >= 2` -> `"too short"` (excluded from offsets `2..50` and relocation).
   - **`L >= 12` (`MIN_QUOTE_NORM_CHARS`):**
     - `0` hits -> `"not found"`.
     - `cited is None`: `"relocated"` iff `L >= RELOCATED_MIN_QUOTE_CHARS` (`20`) and `len(hits) == 1`; otherwise `"bad line"`.
     - `1 <= cited <= n_lines`: let `off = line_offset(cited, best_start, best_end)`:
       - `off <= 3` (`EXACT_LINE_TOLERANCE`) -> `"exact"`
       - `4 <= off <= 50` (`NEAR_LINE_TOLERANCE`) -> `"near"`
       - `off >= 51`: `"relocated"` iff `L >= 20` and `len(hits) == 1`; otherwise `"far_ambiguous"`.
   - **Writer & Corpus Provenance Guarantee (`verify_side_against_corpus_lines`):** Re-runs `resolve_corpus_file` from `raw_file`, enforces `1 <= cited <= n_lines` and `1 <= start <= end <= n_lines`, and verifies actual quote occurrence, unique-occurrence relocation (`len(hits) == 1`), and canonical minimal tier `how` tags against `corpus_lines`.

### 5.3 Bidirectional Verdict Truth Table & Role-Violation Diagnostics (`compute_expected_verdict`)
Given required `section_roles: Mapping[str, str]` (`section_roles_from_manifest(manifest)`), let `t_role = section_roles.get(t_sec)` and `a_role = section_roles.get(a_sec)`:
- **`verdict == "cited"`** **iff** `t.status in ("exact", "near")`, `a.status in ("exact", "near")`, `t_role == "target"`, and `a_role == "authority"` (`4` of `81` status pairs when roles match; requires `cited = True`, `verified_quote = True`, `problems = []`, `distance_bytes >= 1`, `distance_tokens >= 0`).
- **`verdict == "relocated"`** **iff** `t_role == "target"`, `a_role == "authority"`, both statuses in `("exact", "near", "relocated")`, and at least one status is `"relocated"` (`5` of `81` status pairs when roles match; requires `cited = False`, `verified_quote = True`, non-empty `problems`, `distance_bytes >= 1`, `distance_tokens >= 0`).
- **`verdict == "failed"`** **iff** neither `"cited"` nor `"relocated"` holds (`72` of `81` status pairs when roles match, or `81` of `81` when roles are swapped; requires `cited = False`, `verified_quote = False`, non-empty `problems`, `distance_bytes = None`, `distance_tokens = None`, `snap_triage = None`). Whenever **any** resolved side violates its required role (`t_role != "target"` or `a_role != "authority"`, even when the other side failed with e.g. `"not found"`), Python (`validate_checked_finding_v2_invariants`) requires `problems` to contain a diagnostic with a case-insensitive `"section"` or `"role"` substring — using the same case-insensitive substring spelling that `K` enforces statically when both quotes matched (only Python can require it across partial failures because dynamic section roles come from `section_roles`).

### 5.4 Cross-Corpus Byte Distance & Proportional Token-Distance Estimate (`estimate_token_distance`)
For every row with `verdict in ("cited", "relocated")`:
1. `distance_bytes = abs(target_byte_offset - authority_byte_offset) >= 1` (exact UTF-8 byte separation inside `corpus.prefix.md` across distinct target and authority files from `index_corpus_line_byte_offsets`).
2. `distance_tokens = estimate_token_distance(distance_bytes, corpus_bytes=man["corpus_bytes"], prompt_tokens=usage_prompt_tokens)`:
   - Uses `round(distance_bytes * (prompt_tokens / corpus_bytes))` whenever **both** `corpus_bytes > 0` and `prompt_tokens > 0`.
   - Falls back to `round(distance_bytes / BYTES_PER_SAVANT_TOKEN)` (`1 / 3.15`) whenever either `corpus_bytes` or `prompt_tokens` is **`None` or `0`**.
3. **Labelling Rule:** `distance_bytes` is exact; `distance_tokens` is a **whole-prompt density estimate** (never labelled as an exact local BPE token count).

---

## 6. Authority-Aware `merge` Clustering & SARIF 2.1.0 Mapping

### 6.1 Authority-Aware `merge` Clustering (`driftlib/ensemble.py`, Fixes `BUG-01`, `BUG-09`, `BUG-14`)
1. Canonicalize input run directories via `os.path.realpath(d)` (deduplicating `run1` vs `./run1`) and disambiguate colliding basenames (`a/run`, `b/run` -> `a/run`, `b/run`), ensuring every merged cluster's `runs` list contains unique run labels (`len(set(runs)) == len(runs) == len(members)`).
2. Verify all runs share one `corpus_sha256`; copy `manifest.json` (upcasted via `upgrade_v1_manifest` using the run's `corpus.prefix.md`/`corpus.task.md` or split `corpus.md` if v1) and `key.json` (if present) to `OUT/`.
3. Two findings `r` (from run `d`) and group `g` (`d not in g.runs`) join **if and only if**:
   - **Non-null resolved target on every multi-member cluster (`len(members) >= 2`):** Both `r` and `g` have non-null `target_file_resolved` (`r.target_file_resolved == g.target_file_resolved`) and non-null target lines (`tline = target_line_actual if target_line_actual is not None else target_line`) with `abs(r_tline - g_tline) <= MERGE_TARGET_LINE_TOLERANCE` (`3`). Failed findings with `target_file_resolved is None` or `tline is None` never merge with other findings and remain singleton clusters (`len(members) == 1`); **AND**
   - Either (`r.authority_file_resolved` is non-null and `r.authority_file_resolved == g.authority_file_resolved` and `abs(r_aline - g_aline) <= MERGE_AUTHORITY_LINE_TOLERANCE` \[`25`\]) **OR** normalized `difflib.SequenceMatcher` ratio on `what + " " + authority_quote` is `>= MERGE_TEXT_SIMILARITY_THRESHOLD` (`0.55`).
   - All distinct non-empty `m["what"].strip()` claims across `members` are preserved in first-seen order in `distinct_claims`, and **all 25 non-`n` single-run fields** on the merged row (including `what`, `confidence`, `distance_bytes`, `distance_tokens`, `problems`, and `snap_triage`) match a cluster-verdict member (when `triage` runs on a merged directory, it writes the representative's `snap_triage` to both the merged row and its matching representative member; enforced by `validate_checked_finding_v2_invariants`).
4. Merged `report.md` renders the **PLANTED faults** warning banner whenever `manifest.plants > 0`, plus corpus title, section commits, and aggregated per-run token/cost totals.

### 6.2 SARIF 2.1.0 Mapping (`driftlib/render.py`, `--sarif` — Stretch #3)
- Emits `DIR/findings.sarif.json` (`version: "2.1.0"`, `$schema: "https://json.schemastore.org/sarif-2.1.0.json"`).
- Maps each finding with `verified_quote == True` to a SARIF `result`:
  - `ruleId`: `snap_triage.classification` if present, else `"driftread/contradiction"`.
  - `level`: `"error"` when `confidence == "high"` (`Confidence`), `"warning"` when `"medium"`, `"note"` when `"low"`.
  - `locations[0].physicalLocation`: `artifactLocation.uri` = `manifest` `repo_relpath` of `target_file_resolved` (stripping `SECTION/`), `region.startLine = target_line_actual`, `region.endLine = target_line_end_actual`, `region.snippet.text = target_quote`.
  - `relatedLocations[0].physicalLocation`: `artifactLocation.uri` = `repo_relpath` of `authority_file_resolved`, `region.startLine = authority_line_actual`, `region.endLine = authority_line_end_actual`, `message.text = "Contradicted authority rule: " + authority_quote`.

---

## 7. Complete CLI Contract & Exit-Code Matrix (`driftread.py`)

| Subcommand | Tier | Arguments & Flags | Outputs Written | Exit Codes |
|---|---|---|---|---|
| `build` | **Floor** | `CONFIG [--plants P] [--out DIR] [--fetch] [--no-breadcrumbs]` | `corpus.prefix.md`, `corpus.task.md`, `corpus.md`, `manifest.json`, (`key.json` if `len(plants) > 0`) | `0` ok, `1` config/git/plant error |
| `run` | **Floor** | `DIR [--effort low\|high\|max] [--max-tokens N] [--lens NAME] [--no-structured] [--progress]` | `out/answer.md`, `out/meta.json` | `0` clean stop, `1` HTTP/cut/length/non-SSE error |
| `check` | **Floor** | `DIR [--fail-on-cited] [--sarif] [--github] [--no-html]` | `findings.json`, `report.md`, (`report.html`, `findings.sarif.json`) | `0` ok, `1` bad JSON/SHA, `2` when `--fail-on-cited` and `>=1` row has `verdict in ("cited", "relocated")` |
| `score` | **Floor** | `DIR` | stdout recall summary + `score.json` | `0` ok, `1` missing `key.json` / `findings.json` |
| `merge` | **Floor** | `OUT DIR... [--sarif] [--no-html]` | `manifest.json`, `findings.json`, `report.md`, (`key.json`, `report.html`, `findings.sarif.json`) | `0` ok, `1` corpus SHA mismatch / missing input |
| `all` | **Floor** | `CONFIG [--plants P] [--out DIR] [--effort E] [--max-tokens N] [--no-structured] [--fail-on-cited] [--snap] [--fetch]` | Full pipeline: (`fetch`) -> `build` -> `run` -> `check` -> (`triage`) -> (`score` iff `key.json` written) | `0` ok, `1` step error, `2` `--fail-on-cited` hit |
| `fetch` | Stretch | `CONFIG [--force]` | Shallow-fetches pinned `url` + `commit` repos named in `CONFIG` | `0` ok, `1` missing URL/git failure |
| `html` | Stretch | `DIR` | Standalone zero-CDN `DIR/report.html` | `0` ok, `1` missing `findings.json` |
| `sweep` | Stretch (#4) | `CONFIG [--out DIR] [--runs N] [--effort E] [--snap] [--fetch]` | `DIR/run1..N/`, `DIR/merged/{manifest.json,findings.json,report.md}` | `0` ok, `1` fatal run error |
| `triage` | Stretch (#2) | `DIR [--snap-model subq-snap-1.3]` | Updates `findings.json` (`snap_triage` via `SnapClassification`) and re-renders `report.md` / `report.html` | `0` ok, `1` HTTP/parse error |
| `ask` | Stretch (#1) | `DIR QUESTION [--effort low\|high\|max] [--max-tokens N]` | `DIR/asks/<timestamp>-findings.json` + verified terminal report | `0` ok, `1` API/check error |
