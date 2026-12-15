# driftread report: A WebAssembly interpreter written in Nitpick, against the WebAssembly specification

Corpus: 89 files, 4,522,602 bytes; model subq-savant-1.4, effort high: 1370607 prompt tokens, 95984 output tokens, 1410.4 s.

- WASM_SPEC (authority): https://github.com/WebAssembly/spec @ c92c47aa986f, 47 files
- WASM_EH_LEGACY (authority): https://github.com/WebAssembly/exception-handling @ af287a73d8f3, 11 files
- NITPICK_SPEC (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- INTERPRETER (target): https://github.com/shaglama/nitwasm @ 38d7cc3acffd, 9 files

**2 findings: 2 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] INTERPRETER/decode.npk l.421 (medium)

Under --wasm1 only externref is refused, so a module declaring a funcref parameter, local or global (e.g. (func (param funcref))) is accepted, though Wasm 1.0 has only i32/i64/f32/f64 value types and funcref exists solely as the table element type there; the 2.0 reference-types proposal is what added it as a value type.

- under review, INTERPRETER/decode.npk l.421: "if (mvp != 0i64 && b == 111u8) { fail BadWasm; }": exact
  - corpus l.421: `        if (mvp != 0i64 && b == 111u8) { fail BadWasm; }`
- authority, WASM_SPEC/document/core/appendix/changes.rst l.92: "Added |FUNCREF| and |EXTERNREF| as new value types and respective instructions. [#proposal-reftype]_": exact
  - corpus l.92: `Added |FUNCREF| and |EXTERNREF| as new value types and respective instructions. [#proposal-reftype]_`

## 2. [cited] INTERPRETER/exec.npk l.6298 (low)

A global's initialiser expression is validated by check_const, which accepts a global.get of ANY immutable global index, so a module like (global i32 (global.get 1)) (global i32 (i32.const 5)) passes validation even though global 1 is not imported or previously defined; it is refused only later, when instantiation evaluates it.

- under review, INTERPRETER/exec.npk l.6298: "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }": exact (found at INTERPRETER/exec.npk l.6297)
  - corpus l.6297: `            if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }`
- authority, WASM_SPEC/document/core/valid/modules.rst l.292: "Globals, however, are not recursive but evaluated sequentially, such that each :ref:`constant expressions <valid-constant>` only has access to imported or previously defined globals.": exact
  - corpus l.292: `   Globals, however, are not recursive but evaluated sequentially, such that each :ref:`constant expressions <valid-constant>` only has access to imported or previously defined globals.`
