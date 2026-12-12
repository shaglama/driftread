# driftread report: Nitpick tutorial vs. its specification

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort low: 3619049 prompt tokens, 98768 output tokens, 1530.9 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**4 findings; 4 with both quotes found in the corpus, 0 not.** A finding whose quotes check out is cited correctly, not proven: each still needs a person, or a test, to decide whether the docs or the spec is wrong.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The two range spellings are reversed: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5 while `(6i32...10i32)` covers 6 through 9.

- under review: "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10.": exact
- authority, SPECIFICATION/meta/specs/OP_REFERENCE.md l.452: "Inclusive range `[a, b]`": exact

## 2. [cited] DOCUMENTATION/10_MODULES.md l.478 (high)

`_` is not a wildcard arm: only `(*)` is the wildcard, and D-179 says `(*)` counts for nothing in the reach check, so one `_` arm cannot cover the reachable identities.

- under review: "or cover them with one `_` arm": exact
- authority, SPECIFICATION/meta/specs/MODULE_REFERENCE.md l.88: "arm is `(*)`, an identifier bound to an error constant, or a two-segment": exact

## 3. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.402 (high)

`&` is the minimum, so `−4 & −1` is `−4`, the firmer no, not `−1`.

- under review: "With two no's, AND keeps the firmer one: −4 & −1 is −1.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.24245: "`&` is three-valued AND (min), `|` is OR (max)": moved (at l.15245)

## 4. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (high)

59049 balanced values require the range −29524 through 29524, as the page's own table says; −29523 through 29523 holds only 59047 values.

- under review: "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523.": exact
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915: "`tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5)": exact
