[
  {
    "target_file": "INTERPRETER/decode.npk",
    "target_line": 421,
    "target_quote": "if (mvp != 0i64 && b == 111u8) { fail BadWasm; }",
    "authority_file": "WASM_SPEC/document/core/appendix/changes.rst",
    "authority_line": 92,
    "authority_quote": "Added |FUNCREF| and |EXTERNREF| as new value types and respective instructions. [#proposal-reftype]_",
    "what": "Under --wasm1 only externref is refused, so a module declaring a funcref parameter, local or global (e.g. (func (param funcref))) is accepted, though Wasm 1.0 has only i32/i64/f32/f64 value types and funcref exists solely as the table element type there; the 2.0 reference-types proposal is what added it as a value type.",
    "confidence": "medium"
  },
  {
    "target_file": "INTERPRETER/exec.npk",
    "target_line": 6298,
    "target_quote": "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }",
    "authority_file": "WASM_SPEC/document/core/valid/modules.rst",
    "authority_line": 292,
    "authority_quote": "Globals, however, are not recursive but evaluated sequentially, such that each :ref:`constant expressions <valid-constant>` only has access to imported or previously defined globals.",
    "what": "A global's initialiser expression is validated by check_const, which accepts a global.get of ANY immutable global index, so a module like (global i32 (global.get 1)) (global i32 (i32.const 5)) passes validation even though global 1 is not imported or previously defined; it is refused only later, when instantiation evaluates it.",
    "confidence": "low"
  }
]