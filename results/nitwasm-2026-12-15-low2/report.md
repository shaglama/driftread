# driftread report: A WebAssembly interpreter written in Nitpick, against the WebAssembly specification

Corpus: 89 files, 4,522,602 bytes; model subq-savant-1.4, effort low: 1370607 prompt tokens, 42776 output tokens, 703.2 s.

- WASM_SPEC (authority): https://github.com/WebAssembly/spec @ c92c47aa986f, 47 files
- WASM_EH_LEGACY (authority): https://github.com/WebAssembly/exception-handling @ af287a73d8f3, 11 files
- NITPICK_SPEC (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- INTERPRETER (target): https://github.com/shaglama/nitwasm @ 38d7cc3acffd, 9 files

**1 findings: 1 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] INTERPRETER/exec.npk l.6297 (medium)

check_const admits a global.get of any immutable global by index, so under --post a table initialiser (or an element expression item) like `(table 1 funcref (global.get 0))` naming a DEFINED global passes validation and the module runs, where the spec allows only imported globals in a table's constant expression (and only imported or previously defined ones in a global's, which this also fails to order).

- under review, INTERPRETER/exec.npk l.6297: "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }": exact
  - corpus l.6297: `            if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }`
- authority, WASM_SPEC/document/core/valid/instructions.rst l.1424: "Constant expressions occurring in :ref:`tables <syntax-table>` may only have ${:GLOBAL.GET} instructions that refer to *imported* globals.": exact
  - corpus l.1424: `   Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals. Constant expressions occurring in :ref:`tables <syntax-table>` may only have $`
