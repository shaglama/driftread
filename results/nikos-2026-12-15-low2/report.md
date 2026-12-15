# driftread report: NIKOS static analyzer: its documentation against its implementation

Corpus: 410 files, 5,360,634 bytes; model subq-savant-1.4, effort low: 1535558 prompt tokens, 64338 output tokens, 1001.1 s.

- IMPLEMENTATION (authority): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 405 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 5 files

**8 findings: 7 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 1 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [CHECK FAILED: target quote too short] DOCUMENTATION/README.md l.36 (high)

With debug information present but no matching synthesized LLVM type, the importer still returns an opaque pointee, so opaque pointer types are not limited to values without debug information.

- under review, DOCUMENTATION/README.md l.36: "Only values": too short
- authority, IMPLEMENTATION/frontend/llvm/src/import/type.cpp l.752: "return ar::OpaqueType::create(this->_context);": exact
  - corpus l.752: `  return ar::OpaqueType::create(this->_context);`

## 2. [cited] DOCUMENTATION/doc/USAGE.md l.187 (medium)

A write in `main` is still treated as suspicious when `main` uses mutexes, even with zero created threads, because the checker tests `_uses_mutexes`.

- under review, DOCUMENTATION/doc/USAGE.md l.187: "a program that never creates a thread is not reported in `main`.": exact (found at DOCUMENTATION/doc/USAGE.md l.186)
  - corpus l.186: `  as warnings; a program that never creates a thread is not reported in `main`.`
- authority, IMPLEMENTATION/analyzer/src/checker/concurrency.cpp l.1379: "this->_uses_mutexes.count(fun) != 0);": exact
  - corpus l.1379: `                                   this->_uses_mutexes.count(fun) != 0);`

## 3. [cited] DOCUMENTATION/doc/USAGE.md l.133 (high)

Only functions with local linkage are marked always-inline and inlined; external functions are not inlined.

- under review, DOCUMENTATION/doc/USAGE.md l.133: "Inline every function in `ikos-pp` (`aggressive` level only).": exact
  - corpus l.133: `| `--inline-all` | | Inline every function in `ikos-pp` (`aggressive` level only). |`
- authority, IMPLEMENTATION/frontend/llvm/src/pass/mark_internal_inline.cpp l.66: "if (!f.isDeclaration() && f.hasLocalLinkage()) {": exact
  - corpus l.66: `      if (!f.isDeclaration() && f.hasLocalLinkage()) {`

## 4. [cited] DOCUMENTATION/doc/USAGE.md l.194 (medium)

The moved-from set is only ever inserted into; reassigning the object never erases it, so the mark is not cleared.

- under review, DOCUMENTATION/doc/USAGE.md l.194: "Reassigning the object clears the mark.": exact (found at DOCUMENTATION/doc/USAGE.md l.193)
  - corpus l.193: `  null, and as a warning when it may be null. Reassigning the object clears`
- authority, IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp l.86: "this->_moved_from.insert(addr);": exact
  - corpus l.86: `    this->_moved_from.insert(addr);`

## 5. [cited] DOCUMENTATION/doc/USAGE.md l.256 (high)

`var-pack-dbm-congruence` is also a relational domain implemented without APRON, so there are more than those two.

- under review, DOCUMENTATION/doc/USAGE.md l.256: "Without APRON, `dbm` and `var-pack-dbm` are the relational options.": exact
  - corpus l.256: `Without APRON, `dbm` and `var-pack-dbm` are the relational options. The APRON`
- authority, IMPLEMENTATION/analyzer/src/analysis/value/machine_int_domain.cpp l.63: "case MachineIntDomainOption::VarPackDBMCongruence:": exact
  - corpus l.63: `    case MachineIntDomainOption::VarPackDBMCongruence:`

## 6. [cited] DOCUMENTATION/doc/LLVM20_AR_CHANGES.md l.25 (medium)

When no `dbg.declare` is found, `infer_type_from_dbg` still looks up `llvm.dbg.value` on an alloca and uses its debug type, so it is not ignored.

- under review, DOCUMENTATION/doc/LLVM20_AR_CHANGES.md l.25: "address of an alloca describes another variable and is ignored.": exact
  - corpus l.25: `  address of an alloca describes another variable and is ignored. Variable`
- authority, IMPLEMENTATION/frontend/llvm/src/import/function.cpp l.2075: "llvm::findDbgValues(dbg_values, value);": exact
  - corpus l.2075: `    llvm::findDbgValues(dbg_values, value);`

## 7. [cited] DOCUMENTATION/TROUBLESHOOTING.md l.103 (high)

`__memcpy_chk` (and `__memset_chk`, `__strcpy_chk`, ...) are mapped to libc intrinsics and analyzed, so these checked variants are modeled.

- under review, DOCUMENTATION/TROUBLESHOOTING.md l.103: "functions by checked variants that the analyzer does not model.": exact
  - corpus l.103: `functions by checked variants that the analyzer does not model. The `ikos``
- authority, IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp l.216: "} else if (name == "__memcpy_chk") {": exact
  - corpus l.216: `    } else if (name == "__memcpy_chk") {`

## 8. [cited] DOCUMENTATION/doc/USAGE.md l.135 (high)

Exactly 15 entries still use the text formatter; the fallback triggers only above 15.

- under review, DOCUMENTATION/doc/USAGE.md l.135: "`auto` (text when there are fewer than 15 entries)": exact
  - corpus l.135: `| `-f`, `--format` | `auto` | Report format: `auto` (text when there are fewer than 15 entries), `text`, `json`, `sarif`, `junit`, `csv`, `web` (starts `ikos-view`) or `no`. `--report-file=<file>` writes it to a file. |`
- authority, IMPLEMENTATION/analyzer/python/ikos/report.py l.1139: "elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:": exact
  - corpus l.1139: `        elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:`
