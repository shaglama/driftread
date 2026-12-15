[
  {
    "target_file": "DOCUMENTATION/README.md",
    "target_line": 36,
    "target_quote": "Only values",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/type.cpp",
    "authority_line": 752,
    "authority_quote": "return ar::OpaqueType::create(this->_context);",
    "what": "With debug information present but no matching synthesized LLVM type, the importer still returns an opaque pointee, so opaque pointer types are not limited to values without debug information.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 187,
    "target_quote": "a program that never creates a thread is not reported in `main`.",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/concurrency.cpp",
    "authority_line": 1379,
    "authority_quote": "this->_uses_mutexes.count(fun) != 0);",
    "what": "A write in `main` is still treated as suspicious when `main` uses mutexes, even with zero created threads, because the checker tests `_uses_mutexes`.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 133,
    "target_quote": "Inline every function in `ikos-pp` (`aggressive` level only).",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/pass/mark_internal_inline.cpp",
    "authority_line": 66,
    "authority_quote": "if (!f.isDeclaration() && f.hasLocalLinkage()) {",
    "what": "Only functions with local linkage are marked always-inline and inlined; external functions are not inlined.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 194,
    "target_quote": "Reassigning the object clears the mark.",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp",
    "authority_line": 86,
    "authority_quote": "this->_moved_from.insert(addr);",
    "what": "The moved-from set is only ever inserted into; reassigning the object never erases it, so the mark is not cleared.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 256,
    "target_quote": "Without APRON, `dbm` and `var-pack-dbm` are the relational options.",
    "authority_file": "IMPLEMENTATION/analyzer/src/analysis/value/machine_int_domain.cpp",
    "authority_line": 63,
    "authority_quote": "case MachineIntDomainOption::VarPackDBMCongruence:",
    "what": "`var-pack-dbm-congruence` is also a relational domain implemented without APRON, so there are more than those two.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/LLVM20_AR_CHANGES.md",
    "target_line": 25,
    "target_quote": "address of an alloca describes another variable and is ignored.",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/function.cpp",
    "authority_line": 2075,
    "authority_quote": "llvm::findDbgValues(dbg_values, value);",
    "what": "When no `dbg.declare` is found, `infer_type_from_dbg` still looks up `llvm.dbg.value` on an alloca and uses its debug type, so it is not ignored.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/TROUBLESHOOTING.md",
    "target_line": 103,
    "target_quote": "functions by checked variants that the analyzer does not model.",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp",
    "authority_line": 216,
    "authority_quote": "} else if (name == \"__memcpy_chk\") {",
    "what": "`__memcpy_chk` (and `__memset_chk`, `__strcpy_chk`, ...) are mapped to libc intrinsics and analyzed, so these checked variants are modeled.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 135,
    "target_quote": "`auto` (text when there are fewer than 15 entries)",
    "authority_file": "IMPLEMENTATION/analyzer/python/ikos/report.py",
    "authority_line": 1139,
    "authority_quote": "elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:",
    "what": "Exactly 15 entries still use the text formatter; the fallback triggers only above 15.",
    "confidence": "high"
  }
]