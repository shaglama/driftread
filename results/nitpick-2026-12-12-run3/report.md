# driftread report: Nitpick tutorial vs. its specification

**This corpus has 4 PLANTED faults: it measures recall; it is not a real review.**

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort low: 3619049 prompt tokens, 57243 output tokens, 845.0 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**2 findings: 2 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 0 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The page swaps the two range spellings: `..` is the INCLUSIVE range and `...` the exclusive one (as the same page says later), so `(3i32..5i32)` covers 3, 4 and 5 and `(6i32...10i32)` covers 6 to 9.

- under review, DOCUMENTATION/06_CONTROL.md l.119: "`(3i32..5i32)` is an exclusive range: 3 and 4.": exact
  - corpus l.119: `- `(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10. The same two spellings make ranges everywhere in Nitpick. A range takes an arm of its own: `(1i32..3i32, 4i32)` is refused (`NITPICK-PARSE-005`).`
- authority, SPECIFICATION/meta/specs/LEXICAL_REFERENCE.md l.237: "| `..` | inclusive range `[a, b]` | expression |": exact
  - corpus l.237: `| `..` | inclusive range `[a, b]` | expression |`

## 2. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (medium)

59049 balanced states about zero span −29524 to 29524, not −29523 to 29523 (59047 values), which the same page's own table also states.

- under review, DOCUMENTATION/12_TERNARY_NONARY.md l.31: "from −29523 to 29523": exact
  - corpus l.31: `Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523. Five nonary digits hold 9^5 = 59049 too, the same values, since a nonary digit has as many values as two ternary digits (9 = 3 × 3).`
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915: "`tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5)": exact
  - corpus l.915: `> `tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5), which is why`
