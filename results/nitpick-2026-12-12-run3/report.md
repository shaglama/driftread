# driftread report: Nitpick tutorial vs. its specification

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort low: 3619049 prompt tokens, 57243 output tokens, 845.0 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**2 findings; 2 with both quotes found in the corpus, 0 not.** A finding whose quotes check out is cited correctly, not proven: each still needs a person, or a test, to decide whether the docs or the spec is wrong.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The page swaps the two range spellings: `..` is the INCLUSIVE range and `...` the exclusive one (as the same page says later), so `(3i32..5i32)` covers 3, 4 and 5 and `(6i32...10i32)` covers 6 to 9.

- under review: "`(3i32..5i32)` is an exclusive range: 3 and 4.": exact
- authority, SPECIFICATION/meta/specs/LEXICAL_REFERENCE.md l.237: "| `..` | inclusive range `[a, b]` | expression |": exact

## 2. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (medium)

59049 balanced states about zero span −29524 to 29524, not −29523 to 29523 (59047 values), which the same page's own table also states.

- under review: "from −29523 to 29523": exact
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915: "`tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5)": exact
