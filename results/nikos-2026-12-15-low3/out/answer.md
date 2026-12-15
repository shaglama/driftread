[
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 456,
    "target_quote": "the memory reachable from their pointer arguments becomes unknown",
    "authority_file": "IMPLEMENTATION/analyzer/include/ikos/analyzer/analysis/execution_engine/numerical.hpp",
    "authority_line": 2403,
    "authority_quote": "/* ignore_unknown_write = */ true,",
    "what": "For an unknown pointer parameter, exec_unknown_call skips forgetting the memory because ignore_unknown_write is true for unknown extern calls, so that memory does not become unknown; the sound checker only warns about the ignored side effect.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 193,
    "target_quote": "Reassigning the object clears",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp",
    "authority_line": 86,
    "authority_quote": "this->_moved_from.insert(addr);",
    "what": "The moved-from set is only ever inserted into, never erased, so reassigning an object does not clear its mark; a later pointer loaded from it is still recorded as loaded from a moved-from object.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 186,
    "target_quote": "a program that never creates a thread is not reported in `main`",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/concurrency.cpp",
    "authority_line": 1378,
    "authority_quote": "bool suspicious = concurrent || (is_write && fun != nullptr &&",
    "what": "In main with no thread created, a write in a function that uses mutexes is still considered suspicious, so an unprotected write can be reported even though no other thread runs.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 294,
    "target_quote": "`-g` is required",
    "authority_file": "IMPLEMENTATION/analyzer/src/ikos_analyzer.cpp",
    "authority_line": 950,
    "authority_quote": "if (!llvm_to_ar::has_debug_info(*module)) {",
    "what": "Without debug information the analyzer only logs a warning and proceeds (the code comments 'We warn but allow analysis to proceed'), so -g is not required to run the analysis.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/LLVM20_AR_CHANGES.md",
    "target_line": 25,
    "target_quote": "address of an alloca describes another variable and is ignored",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/function.cpp",
    "authority_line": 2075,
    "authority_quote": "llvm::findDbgValues(dbg_values, value);",
    "what": "The generic dbg.value handling applies to any non-constant value, including an alloca, so a dbg.value on an alloca is used when no usable dbg.declare exists instead of being ignored.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/README.md",
    "target_line": 40,
    "target_quote": "tables, are typed as pointers to an opaque type.",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/type.cpp",
    "authority_line": 752,
    "authority_quote": "return ar::OpaqueType::create(this->_context);",
    "what": "The README presents this as the only case, but translate_pointee_di_type also returns an opaque type when debug information exists but no candidate LLVM type matches it.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 133,
    "target_quote": "Inline every function in `ikos-pp`",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/pass/mark_internal_inline.cpp",
    "authority_line": 66,
    "authority_quote": "if (!f.isDeclaration() && f.hasLocalLinkage()) {",
    "what": "--inline-all only marks functions with local linkage as alwaysinline before running the always inliner, so functions with external linkage are not inlined.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/TROUBLESHOOTING.md",
    "target_line": 104,
    "target_quote": "functions by checked variants that the analyzer does not model.",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp",
    "authority_line": 216,
    "authority_quote": "} else if (name == \"__memcpy_chk\") {",
    "what": "The importer explicitly maps __memcpy_chk (and __memset_chk, __strcpy_chk, __strcat_chk, ...) to modeled libc intrinsics, so the checked variants are modeled.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 135,
    "target_quote": "`auto` (text when there are fewer than 15 entries)",
    "authority_file": "IMPLEMENTATION/analyzer/python/ikos/report.py",
    "authority_line": 1139,
    "authority_quote": "elif len(report.statement_reports) > AutoFormatter.MAX_NUM_REPORT:",
    "what": "The auto formatter only emits the 'report is too big' message when there are more than 15 entries; with exactly 15 entries it still prints the text report.",
    "confidence": "high"
  }
]