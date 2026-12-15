[
  {
    "target_file": "DOCUMENTATION/TROUBLESHOOTING.md",
    "target_line": 103,
    "target_quote": "checked variants that the analyzer does not model",
    "authority_file": "IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp",
    "authority_line": 216,
    "authority_quote": "} else if (name == \"__memcpy_chk\") {",
    "what": "The fortified variants are in fact modeled: __memcpy_chk is mapped to ar.libc.memcpy.check (and __memset_chk, __strcpy_chk, __memmove_chk and __strcat_chk likewise), which the buffer overflow checker analyzes.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 193,
    "target_quote": "Reassigning the object clears",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp",
    "authority_line": 86,
    "authority_quote": "this->_moved_from.insert(addr);",
    "what": "The moved-from memory locations are only ever inserted into the set; nothing erases them when the object is reassigned, so the mark is never cleared.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/doc/USAGE.md",
    "target_line": 186,
    "target_quote": "a program that never creates a thread is not reported in `main`",
    "authority_file": "IMPLEMENTATION/analyzer/src/checker/concurrency.cpp",
    "authority_line": 1378,
    "authority_quote": "bool suspicious = concurrent || (is_write && fun != nullptr &&",
    "what": "Even in main with zero threads, a write to shared memory in a function that uses mutexes is reported when the lockset is empty, so a single-threaded program that uses mutexes can be reported in main.",
    "confidence": "medium"
  }
]