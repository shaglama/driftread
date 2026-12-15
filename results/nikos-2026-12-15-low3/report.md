# driftread report: NIKOS static analyzer: its documentation against its implementation

Corpus: 410 files, 5,360,634 bytes; model subq-savant-1.4, effort low: 1535558 prompt tokens, 74395 output tokens, 918.6 s.

- IMPLEMENTATION (authority): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 405 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 5 files

**9 findings: 9 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] DOCUMENTATION/doc/USAGE.md l.456 (medium)

For an unknown pointer parameter, exec_unknown_call skips forgetting the memory because ignore_unknown_write is true for unknown extern calls, so that memory does not become unknown; the sound checker only warns about the ignored side effect.

- under review, DOCUMENTATION/doc/USAGE.md l.456: "the memory reachable from their pointer arguments becomes unknown": exact (found at DOCUMENTATION/doc/USAGE.md l.455)
  - corpus l.455: `  and the memory reachable from their pointer arguments becomes unknown; the`
- authority, IMPLEMENTATION/analyzer/include/ikos/analyzer/analysis/execution_engine/numerical.hpp l.2403: "/* ignore_unknown_write = */ true,": exact
  - corpus l.2403: `                            /* ignore_unknown_write = */ true,`

## 2. [cited] DOCUMENTATION/doc/USAGE.md l.193 (medium)

The moved-from set is only ever inserted into, never erased, so reassigning an object does not clear its mark; a later pointer loaded from it is still recorded as loaded from a moved-from object.

- under review, DOCUMENTATION/doc/USAGE.md l.193: "Reassigning the object clears": exact
  - corpus l.193: `  null, and as a warning when it may be null. Reassigning the object clears`
- authority, IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp l.86: "this->_moved_from.insert(addr);": exact
  - corpus l.86: `    this->_moved_from.insert(addr);`

## 3. [cited] DOCUMENTATION/doc/USAGE.md l.186 (medium)

In main with no thread created, a write in a function that uses mutexes is still considered suspicious, so an unprotected write can be reported even though no other thread runs.

- under review, DOCUMENTATION/doc/USAGE.md l.186: "a program that never creates a thread is not reported in `main`": exact
  - corpus l.186: `  as warnings; a program that never creates a thread is not reported in `main`.`
- authority, IMPLEMENTATION/analyzer/src/checker/concurrency.cpp l.1378: "bool suspicious = concurrent || (is_write && fun != nullptr &&": exact
  - corpus l.1378: `  bool suspicious = concurrent || (is_write && fun != nullptr &&`

## 4. [cited] DOCUMENTATION/doc/USAGE.md l.294 (medium)

Without debug information the analyzer only logs a warning and proceeds (the code comments 'We warn but allow analysis to proceed'), so -g is not required to run the analysis.

- under review, DOCUMENTATION/doc/USAGE.md l.294: "`-g` is required": exact
  - corpus l.294: `- `-g` is required: the translation to AR uses the debug information to`
- authority, IMPLEMENTATION/analyzer/src/ikos_analyzer.cpp l.950: "if (!llvm_to_ar::has_debug_info(*module)) {": exact
  - corpus l.950: `      if (!llvm_to_ar::has_debug_info(*module)) {`

## 5. [cited] DOCUMENTATION/doc/LLVM20_AR_CHANGES.md l.25 (medium)

The generic dbg.value handling applies to any non-constant value, including an alloca, so a dbg.value on an alloca is used when no usable dbg.declare exists instead of being ignored.

- under review, DOCUMENTATION/doc/LLVM20_AR_CHANGES.md l.25: "address of an alloca describes another variable and is ignored": exact
  - corpus l.25: `  address of an alloca describes another variable and is ignored. Variable`
- authority, IMPLEMENTATION/frontend/llvm/src/import/function.cpp l.2075: "llvm::findDbgValues(dbg_values, value);": exact
  - corpus l.2075: `    llvm::findDbgValues(dbg_values, value);`

## 6. [cited] DOCUMENTATION/README.md l.40 (medium)

The README presents this as the only case, but translate_pointee_di_type also returns an opaque type when debug information exists but no candidate LLVM type matches it.

- under review, DOCUMENTATION/README.md l.40: "tables, are typed as pointers to an opaque type.": exact (found at DOCUMENTATION/README.md l.38)
  - corpus l.38: `  tables, are typed as pointers to an opaque type.`
- authority, IMPLEMENTATION/frontend/llvm/src/import/type.cpp l.752: "return ar::OpaqueType::create(this->_context);": exact
  - corpus l.752: `  return ar::OpaqueType::create(this->_context);`

## 7. [cited] DOCUMENTATION/doc/USAGE.md l.133 (high)

--inline-all only marks functions with local linkage as alwaysinline before running the always inliner, so functions with external linkage are not inlined.

- under review, DOCUMENTATION/doc/USAGE.md l.133: "Inline every function in `ikos-pp`": exact
  - corpus l.133: `| `--inline-all` | | Inline every function in `ikos-pp` (`aggressive` level only). |`
- authority, IMPLEMENTATION/frontend/llvm/src/pass/mark_internal_inline.cpp l.66: "if (!f.isDeclaration() && f.hasLocalLinkage()) {": exact
  - corpus l.66: `      if (!f.isDeclaration() && f.hasLocalLinkage()) {`

## 8. [cited] DOCUMENTATION/TROUBLESHOOTING.md l.104 (high)

The importer explicitly maps __memcpy_chk (and __memset_chk, __strcpy_chk, __strcat_chk, ...) to modeled libc intrinsics, so the checked variants are modeled.

- under review, DOCUMENTATION/TROUBLESHOOTING.md l.104: "functions by checked variants that the analyzer does not model.": exact (found at DOCUMENTATION/TROUBLESHOOTING.md l.103)
  - corpus l.103: `functions by checked variants that the analyzer does not model. The `ikos``
- authority, IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp l.216: "} else if (name == "__memcpy_chk") {": exact
  - corpus l.216: `    } else if (name == "__memcpy_chk") {`

## 9. [cited] DOCUMENTATION/doc/USAGE.md l.135 (high)

The auto formatter only emits the 'report is too big' message when there are more than 15 entries; with exactly 15 entries it still prints the text report.

- under review, DOCUMENTATION/doc/USAGE.md l.135: "`auto` (text when there are fewer than 15 entries)": exact
  - corpus l.135: `| `-f`, `--format` | `auto` | Report format: `auto` (text when there are fewer than 15 entries), `text`, `json`, `sarif`, `junit`, `csv`, `web` (starts `ikos-view`) or `no`. `--report-file=<file>` writes it to a file. |`
- authority, IMPLEMENTATION/analyzer/python/ikos/report.py l.1139: "elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:": exact
  - corpus l.1139: `        elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:`
