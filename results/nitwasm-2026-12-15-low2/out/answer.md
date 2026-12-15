[
  {
    "target_file": "INTERPRETER/exec.npk",
    "target_line": 6297,
    "target_quote": "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }",
    "authority_file": "WASM_SPEC/document/core/valid/instructions.rst",
    "authority_line": 1424,
    "authority_quote": "Constant expressions occurring in :ref:`tables <syntax-table>` may only have ${:GLOBAL.GET} instructions that refer to *imported* globals.",
    "what": "check_const admits a global.get of any immutable global by index, so under --post a table initialiser (or an element expression item) like `(table 1 funcref (global.get 0))` naming a DEFINED global passes validation and the module runs, where the spec allows only imported globals in a table's constant expression (and only imported or previously defined ones in a global's, which this also fails to order).",
    "confidence": "medium"
  }
]