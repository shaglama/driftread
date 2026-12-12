[
  {
    "target_file": "DOCUMENTATION/06_CONTROL.md",
    "target_line": 119,
    "target_quote": "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10.",
    "authority_file": "SPECIFICATION/meta/specs/OP_REFERENCE.md",
    "authority_line": 452,
    "authority_quote": "Inclusive range `[a, b]`.",
    "what": "The page reverses the two range spellings: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/12_TERNARY_NONARY.md",
    "target_line": 402,
    "target_quote": "With two no's, AND keeps the firmer one: −4 & −1 is −1.",
    "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
    "authority_line": 23245,
    "authority_quote": "`&` is three-valued AND (min), `|` is OR (max)",
    "what": "Under the specified min rule for `&`, `−4 & −1` is `−4`, the firmer no, not `−1`.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/12_TERNARY_NONARY.md",
    "target_line": 31,
    "target_quote": "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523.",
    "authority_file": "SPECIFICATION/meta/specs/TYPE_REFERENCE.md",
    "authority_line": 952,
    "authority_quote": "value −29524..29524 in the carrier",
    "what": "The balanced ten-trit range is `−29524..29524` (59049 values), so `−29523..29523` is two values short and contradicts the page's own table.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/10_MODULES.md",
    "target_line": 478,
    "target_quote": "The root's `failsafe` must name every error that can reach it, or cover them with one `_` arm.",
    "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
    "authority_line": 13269,
    "authority_quote": "whose NAMED arms cover the computed set",
    "what": "A `_` arm names no error identity, so it cannot cover the reachable-error set that `failsafe` must acknowledge with named arms.",
    "confidence": "high"
  },
  {
    "target_file": "DOCUMENTATION/05_ERRORS.md",
    "target_line": 258,
    "target_quote": "and six that every program can meet: `Unreachable`, `HeapOom`, `HeapBadRequest`, `WildLeak`, `StackExhausted` and `MachineFault`.",
    "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
    "authority_line": 13265,
    "authority_quote": "PLUS the entire system family",
    "what": "D-179 puts the entire system error family in the reachable set every `failsafe` must face, not only six identities.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/10_MODULES.md",
    "target_line": 122,
    "target_quote": "A type can't be written that way: for a struct such as the later `Grade`, `gr.Grade:g` is refused (`NITPICK-PARSE-001`), so import a type by name or with a wildcard.",
    "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
    "authority_line": 12466,
    "authority_quote": "and a module is not a type",
    "what": "A module-qualified type parses as a projection and is refused during type resolution because a module is not a type, not with a parse error.",
    "confidence": "medium"
  },
  {
    "target_file": "DOCUMENTATION/05_ERRORS.md",
    "target_line": 256,
    "target_quote": "Every program has exactly one `failsafe` function, and every trap ends there, except one inside `failsafe` itself, as below.",
    "authority_file": "SPECIFICATION/meta/specs/DECISIONS.md",
    "authority_line": 1023,
    "authority_quote": "**Libraries do not define `failsafe`.** It is required only for executables",
    "what": "`failsafe` is required only for executables; a library checked alone may legally have none, so the claim about every program is too broad.",
    "confidence": "medium"
  }
]