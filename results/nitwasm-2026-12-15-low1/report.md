# driftread report: A WebAssembly interpreter written in Nitpick, against the WebAssembly specification

Corpus: 89 files, 4,522,602 bytes; model subq-savant-1.4, effort low: 1370607 prompt tokens, 48111 output tokens, 701.6 s.

- WASM_SPEC (authority): https://github.com/WebAssembly/spec @ c92c47aa986f, 47 files
- WASM_EH_LEGACY (authority): https://github.com/WebAssembly/exception-handling @ af287a73d8f3, 11 files
- NITPICK_SPEC (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- INTERPRETER (target): https://github.com/shaglama/nitwasm @ 38d7cc3acffd, 9 files

**2 findings: 2 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] exec.npk l.6297 (medium)

check_const validates a global/table initialiser's global.get against the whole module - it only bounds the index and refuses a mutable global - so a --post module like (global i32 (global.get 1)) (global i32 (i32.const 0)) passes validation although the reference is neither imported nor previously defined; it is refused only later, at instantiation, by eval_const's bounds test.

- under review, exec.npk l.6297: "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }": exact (found at INTERPRETER/exec.npk l.6297)
  - corpus l.6297: `            if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }`
- authority, WASM_SPEC/document/core/valid/instructions.rst l.1424: "Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals.": exact
  - corpus l.1424: `   Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals. Constant expressions occurring in :ref:`tables <syntax-table>` may only have $`

## 2. [cited] exec.npk l.3209 (medium)

array.new_data and array.init_data (gc_step, sub 9/18) only check the data index against the data section; a module that uses one with no data count section is accepted, although a data index occurs in the code section and the data count section is then required - the memory.init and data.drop paths do refuse it (m.data_count < 0).

- under review, exec.npk l.3209: "if (field >= m.data_n.count) { fail BadWasm; }": exact (found at INTERPRETER/exec.npk l.3209)
  - corpus l.3209: `        if (field >= m.data_n.count) { fail BadWasm; }`
- authority, WASM_SPEC/document/core/binary/modules.rst l.400: "Furthermore, it must be present if any :ref:`data index <syntax-dataidx>` occurs in the code section.": exact
  - corpus l.400: `Furthermore, it must be present if any :ref:`data index <syntax-dataidx>` occurs in the code section.`
