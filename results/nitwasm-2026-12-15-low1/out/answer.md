[
  {
    "target_file": "exec.npk",
    "target_line": 6297,
    "target_quote": "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }",
    "authority_file": "WASM_SPEC/document/core/valid/instructions.rst",
    "authority_line": 1424,
    "authority_quote": "Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals.",
    "what": "check_const validates a global/table initialiser's global.get against the whole module - it only bounds the index and refuses a mutable global - so a --post module like (global i32 (global.get 1)) (global i32 (i32.const 0)) passes validation although the reference is neither imported nor previously defined; it is refused only later, at instantiation, by eval_const's bounds test.",
    "confidence": "medium"
  },
  {
    "target_file": "exec.npk",
    "target_line": 3209,
    "target_quote": "if (field >= m.data_n.count) { fail BadWasm; }",
    "authority_file": "WASM_SPEC/document/core/binary/modules.rst",
    "authority_line": 400,
    "authority_quote": "Furthermore, it must be present if any :ref:`data index <syntax-dataidx>` occurs in the code section.",
    "what": "array.new_data and array.init_data (gc_step, sub 9/18) only check the data index against the data section; a module that uses one with no data count section is accepted, although a data index occurs in the code section and the data count section is then required - the memory.init and data.drop paths do refuse it (m.data_count < 0).",
    "confidence": "medium"
  }
]