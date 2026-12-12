# driftread report: Nitpick tutorial vs. its specification

**This corpus has 4 PLANTED faults: it measures recall; it is not a real review.**

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort low: 3619049 prompt tokens, 98768 output tokens, 1530.9 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**4 findings: 3 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 1 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The two range spellings are reversed: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5 while `(6i32...10i32)` covers 6 through 9.

- under review, DOCUMENTATION/06_CONTROL.md l.119: "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10.": exact
  - corpus l.119: `- `(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10. The same two spellings make ranges everywhere in Nitpick. A range takes an arm of its own: `(1i32..3i32, 4i32)` is refused (`NITPICK-PARSE-005`).`
- authority, SPECIFICATION/meta/specs/OP_REFERENCE.md l.452: "Inclusive range `[a, b]`": exact
  - corpus l.452: `| `..` | Inclusive Range | Inclusive range `[a, b]`. Used in `for` and `pick`. | `0..10` |`

## 2. [cited] DOCUMENTATION/10_MODULES.md l.478 (high)

`_` is not a wildcard arm: only `(*)` is the wildcard, and D-179 says `(*)` counts for nothing in the reach check, so one `_` arm cannot cover the reachable identities.

- under review, DOCUMENTATION/10_MODULES.md l.478: "or cover them with one `_` arm": exact
  - corpus l.478: `- An error is named `module.Name`: in a `pick` arm by its own module's name, with no import; anywhere else through an import of its module, by the name the import gives it (`dg.NotADigit` after `use "./digits.npk" as dg;`, while the arm stays `(digits.NotADigit)`). The root's `failsafe` must name ev`
- authority, SPECIFICATION/meta/specs/MODULE_REFERENCE.md l.88: "arm is `(*)`, an identifier bound to an error constant, or a two-segment": exact (found at SPECIFICATION/meta/specs/MODULE_REFERENCE.md l.85)
  - corpus l.85: `    arm is `(*)`, an identifier bound to an error constant, or a two-segment`

## 3. [CHECK FAILED: authority quote far (it is at l.15245)] DOCUMENTATION/12_TERNARY_NONARY.md l.402 (high)

`&` is the minimum, so `−4 & −1` is `−4`, the firmer no, not `−1`.

- under review, DOCUMENTATION/12_TERNARY_NONARY.md l.402: "With two no's, AND keeps the firmer one: −4 & −1 is −1.": exact
  - corpus l.402: `- `a & b` is −2: AND keeps the value lower on the scale, here a lean toward no. `a | b` is 3: OR keeps the value higher, here a strong lean toward yes, one short of firm. With two no's, AND keeps the firmer one: −4 & −1 is −1.`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.24245: "`&` is three-valued AND (min), `|` is OR (max)": far (found at SPECIFICATION/meta/specs/DECISIONS.md l.15245)
  - corpus l.15245: ``trit`/`nit`, `&` is three-valued AND (min), `|` is OR (max) — True=1,`

## 4. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (high)

59049 balanced values require the range −29524 through 29524, as the page's own table says; −29523 through 29523 holds only 59047 values.

- under review, DOCUMENTATION/12_TERNARY_NONARY.md l.31: "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523.": exact
  - corpus l.31: `Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523. Five nonary digits hold 9^5 = 59049 too, the same values, since a nonary digit has as many values as two ternary digits (9 = 3 × 3).`
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915: "`tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5)": exact
  - corpus l.915: `> `tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5), which is why`
