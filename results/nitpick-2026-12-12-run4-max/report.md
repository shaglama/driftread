# driftread report: Nitpick tutorial vs. its specification

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort low: 3619049 prompt tokens, 116448 output tokens, 1638.0 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**7 findings; 7 with both quotes found in the corpus, 0 not.** A finding whose quotes check out is cited correctly, not proven: each still needs a person, or a test, to decide whether the docs or the spec is wrong.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The page reverses the two range spellings: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5.

- under review: "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10.": exact
- authority, SPECIFICATION/meta/specs/OP_REFERENCE.md l.452: "Inclusive range `[a, b]`.": exact

## 2. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.402 (high)

Under the specified min rule for `&`, `−4 & −1` is `−4`, the firmer no, not `−1`.

- under review: "With two no's, AND keeps the firmer one: −4 & −1 is −1.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.23245: "`&` is three-valued AND (min), `|` is OR (max)": moved (at l.15245)

## 3. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (high)

The balanced ten-trit range is `−29524..29524` (59049 values), so `−29523..29523` is two values short and contradicts the page's own table.

- under review: "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523.": exact
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.952: "value −29524..29524 in the carrier": exact

## 4. [cited] DOCUMENTATION/10_MODULES.md l.478 (high)

A `_` arm names no error identity, so it cannot cover the reachable-error set that `failsafe` must acknowledge with named arms.

- under review: "The root's `failsafe` must name every error that can reach it, or cover them with one `_` arm.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.13269: "whose NAMED arms cover the computed set": exact

## 5. [cited] DOCUMENTATION/05_ERRORS.md l.258 (medium)

D-179 puts the entire system error family in the reachable set every `failsafe` must face, not only six identities.

- under review: "and six that every program can meet: `Unreachable`, `HeapOom`, `HeapBadRequest`, `WildLeak`, `StackExhausted` and `MachineFault`.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.13265: "PLUS the entire system family": exact

## 6. [cited] DOCUMENTATION/10_MODULES.md l.122 (medium)

A module-qualified type parses as a projection and is refused during type resolution because a module is not a type, not with a parse error.

- under review: "A type can't be written that way: for a struct such as the later `Grade`, `gr.Grade:g` is refused (`NITPICK-PARSE-001`), so import a type by name or with a wildcard.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.12466: "and a module is not a type": exact

## 7. [cited] DOCUMENTATION/05_ERRORS.md l.256 (medium)

`failsafe` is required only for executables; a library checked alone may legally have none, so the claim about every program is too broad.

- under review: "Every program has exactly one `failsafe` function, and every trap ends there, except one inside `failsafe` itself, as below.": exact
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.1023: "**Libraries do not define `failsafe`.** It is required only for executables": exact
