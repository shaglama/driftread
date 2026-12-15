# driftread report: NIKOS static analyzer: its documentation against its implementation

Corpus: 410 files, 5,360,634 bytes; model subq-savant-1.4, effort low: 1535558 prompt tokens, 20566 output tokens, 302.3 s.

- IMPLEMENTATION (authority): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 405 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nikos @ 2f8e3c1685c0, 5 files

**3 findings: 3 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] DOCUMENTATION/TROUBLESHOOTING.md l.103 (high)

The fortified variants are in fact modeled: __memcpy_chk is mapped to ar.libc.memcpy.check (and __memset_chk, __strcpy_chk, __memmove_chk and __strcat_chk likewise), which the buffer overflow checker analyzes.

- under review, DOCUMENTATION/TROUBLESHOOTING.md l.103: "checked variants that the analyzer does not model": exact
  - corpus l.103: `functions by checked variants that the analyzer does not model. The `ikos``
- authority, IMPLEMENTATION/frontend/llvm/src/import/library_function.cpp l.216: "} else if (name == "__memcpy_chk") {": exact
  - corpus l.216: `    } else if (name == "__memcpy_chk") {`

## 2. [cited] DOCUMENTATION/doc/USAGE.md l.193 (medium)

The moved-from memory locations are only ever inserted into the set; nothing erases them when the object is reassigned, so the mark is never cleared.

- under review, DOCUMENTATION/doc/USAGE.md l.193: "Reassigning the object clears": exact
  - corpus l.193: `  null, and as a warning when it may be null. Reassigning the object clears`
- authority, IMPLEMENTATION/analyzer/src/checker/move_semantics.cpp l.86: "this->_moved_from.insert(addr);": exact
  - corpus l.86: `    this->_moved_from.insert(addr);`

## 3. [cited] DOCUMENTATION/doc/USAGE.md l.186 (medium)

Even in main with zero threads, a write to shared memory in a function that uses mutexes is reported when the lockset is empty, so a single-threaded program that uses mutexes can be reported in main.

- under review, DOCUMENTATION/doc/USAGE.md l.186: "a program that never creates a thread is not reported in `main`": exact
  - corpus l.186: `  as warnings; a program that never creates a thread is not reported in `main`.`
- authority, IMPLEMENTATION/analyzer/src/checker/concurrency.cpp l.1378: "bool suspicious = concurrent || (is_write && fun != nullptr &&": exact
  - corpus l.1378: `  bool suspicious = concurrent || (is_write && fun != nullptr &&`
