# driftread report: Nitpick tutorial vs. its specification

**This corpus has 4 PLANTED faults: it measures recall; it is not a real review.**

Corpus: 184 files, 11,386,000 bytes; model subq-savant-1.4, effort max: 3619049 prompt tokens, 116448 output tokens, 1638.0 s.

- SPECIFICATION (authority): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 22 files
- IMPLEMENTATION (reference): https://github.com/alternative-intelligence-cp/nitpick @ 2db9ee08c0f8, 134 files
- DOCUMENTATION (target): https://github.com/alternative-intelligence-cp/nitpick-docs @ a88547c539bc, 28 files

**7 findings: 6 cited (both quotes found within 50 lines of the cited lines, each in the right kind of section), 1 not.** Cited means the quotes are real and where the model said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119 (high)

The page reverses the two range spellings: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5.

- under review, DOCUMENTATION/06_CONTROL.md l.119: "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10.": exact
  - corpus l.119: `- `(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10. The same two spellings make ranges everywhere in Nitpick. A range takes an arm of its own: `(1i32..3i32, 4i32)` is refused (`NITPICK-PARSE-005`).`
- authority, SPECIFICATION/meta/specs/OP_REFERENCE.md l.452: "Inclusive range `[a, b]`.": exact
  - corpus l.452: `| `..` | Inclusive Range | Inclusive range `[a, b]`. Used in `for` and `pick`. | `0..10` |`

## 2. [CHECK FAILED: authority quote far (it is at l.15245)] DOCUMENTATION/12_TERNARY_NONARY.md l.402 (high)

Under the specified min rule for `&`, `−4 & −1` is `−4`, the firmer no, not `−1`.

- under review, DOCUMENTATION/12_TERNARY_NONARY.md l.402: "With two no's, AND keeps the firmer one: −4 & −1 is −1.": exact
  - corpus l.402: `- `a & b` is −2: AND keeps the value lower on the scale, here a lean toward no. `a | b` is 3: OR keeps the value higher, here a strong lean toward yes, one short of firm. With two no's, AND keeps the firmer one: −4 & −1 is −1.`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.23245: "`&` is three-valued AND (min), `|` is OR (max)": far (found at SPECIFICATION/meta/specs/DECISIONS.md l.15245)
  - corpus l.15245: ``trit`/`nit`, `&` is three-valued AND (min), `|` is OR (max) — True=1,`

## 3. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31 (high)

The balanced ten-trit range is `−29524..29524` (59049 values), so `−29523..29523` is two values short and contradicts the page's own table.

- under review, DOCUMENTATION/12_TERNARY_NONARY.md l.31: "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523.": exact
  - corpus l.31: `Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523. Five nonary digits hold 9^5 = 59049 too, the same values, since a nonary digit has as many values as two ternary digits (9 = 3 × 3).`
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.952: "value −29524..29524 in the carrier": exact
  - corpus l.952: `value −29524..29524 in the carrier, so balanced order IS numeric order and the`

## 4. [cited] DOCUMENTATION/10_MODULES.md l.478 (high)

A `_` arm names no error identity, so it cannot cover the reachable-error set that `failsafe` must acknowledge with named arms.

- under review, DOCUMENTATION/10_MODULES.md l.478: "The root's `failsafe` must name every error that can reach it, or cover them with one `_` arm.": exact
  - corpus l.478: `- An error is named `module.Name`: in a `pick` arm by its own module's name, with no import; anywhere else through an import of its module, by the name the import gives it (`dg.NotADigit` after `use "./digits.npk" as dg;`, while the arm stays `(digits.NotADigit)`). The root's `failsafe` must name ev`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.13269: "whose NAMED arms cover the computed set": exact
  - corpus l.13269: ``Error` parameter whose NAMED arms cover the computed set; **`(*)` is`

## 5. [cited] DOCUMENTATION/05_ERRORS.md l.258 (medium)

D-179 puts the entire system error family in the reachable set every `failsafe` must face, not only six identities.

- under review, DOCUMENTATION/05_ERRORS.md l.258: "and six that every program can meet: `Unreachable`, `HeapOom`, `HeapBadRequest`, `WildLeak`, `StackExhausted` and `MachineFault`.": exact
  - corpus l.258: `- **Every error that can reach it is named.** The compiler works out which errors this program can stop with: every error at a `fail`, `?!`, `??!` or `!!!`, the errors of the operations the program uses (overflow, division by zero, an index past the end, …), the errors the libraries it imports can r`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.13265: "PLUS the entire system family": exact
  - corpus l.13265: ``?!` site, PLUS the entire system family (heap integrity can fire anywhere,`

## 6. [cited] DOCUMENTATION/10_MODULES.md l.122 (medium)

A module-qualified type parses as a projection and is refused during type resolution because a module is not a type, not with a parse error.

- under review, DOCUMENTATION/10_MODULES.md l.122: "A type can't be written that way: for a struct such as the later `Grade`, `gr.Grade:g` is refused (`NITPICK-PARSE-001`), so import a type by name or with a wildcard.": exact
  - corpus l.122: `- `use "./shapes.npk" as sh;` is an **alias**. It imports none of the module's names, only `sh`, which stands for the module, and you reach its `pub` functions through it, qualified: `sh.area(5i32, 2i32)`. A type can't be written that way: for a struct such as the later `Grade`, `gr.Grade:g` is refu`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.12466: "and a module is not a type": exact
  - corpus l.12466: `  TYPE, and a module is not a type, so `dyn_a.S` reports "there is no type named`

## 7. [cited] DOCUMENTATION/05_ERRORS.md l.256 (medium)

`failsafe` is required only for executables; a library checked alone may legally have none, so the claim about every program is too broad.

- under review, DOCUMENTATION/05_ERRORS.md l.256: "Every program has exactly one `failsafe` function, and every trap ends there, except one inside `failsafe` itself, as below.": exact
  - corpus l.256: `Every program has exactly one `failsafe` function, and every trap ends there, except one inside `failsafe` itself, as below. It takes the error, `pick`s on it with a `pick` that always runs (one inside an `if` is `NITPICK-REACH-001`), and exits with a positive status. The compiler checks three thing`
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.1023: "**Libraries do not define `failsafe`.** It is required only for executables": exact
  - corpus l.1023: `**Libraries do not define `failsafe`.** It is required only for executables and`
