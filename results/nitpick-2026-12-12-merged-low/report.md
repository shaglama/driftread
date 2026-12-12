# driftread: 3 runs merged

4 distinct findings; 4 cited correctly.

## 1. [cited] DOCUMENTATION/06_CONTROL.md l.119: in 3 of 3 runs

The two range spellings are reversed: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5 while `(6i32...10i32)` covers 6 through 9.

- under review: "`(3i32..5i32)` is an exclusive range: 3 and 4. `(6i32...10i32)` is inclusive: 6 to 10."
- authority, SPECIFICATION/meta/specs/OP_REFERENCE.md l.452: "Inclusive range `[a, b]`"

## 2. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.31: in 3 of 3 runs

59049 balanced values require the range −29524 through 29524, as the page's own table says; −29523 through 29523 holds only 59047 values.

- under review: "Ten ternary digits hold 3^10 = 59049 values, from −29523 to 29523."
- authority, SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915: "`tryte` and `nyte` hold the SAME 59049 states (3^10 = 9^5)"

## 3. [cited] DOCUMENTATION/10_MODULES.md l.478: in 1 of 3 runs

`_` is not a wildcard arm: only `(*)` is the wildcard, and D-179 says `(*)` counts for nothing in the reach check, so one `_` arm cannot cover the reachable identities.

- under review: "or cover them with one `_` arm"
- authority, SPECIFICATION/meta/specs/MODULE_REFERENCE.md l.85: "arm is `(*)`, an identifier bound to an error constant, or a two-segment"

## 4. [cited] DOCUMENTATION/12_TERNARY_NONARY.md l.402: in 1 of 3 runs

`&` is the minimum, so `−4 & −1` is `−4`, the firmer no, not `−1`.

- under review: "With two no's, AND keeps the firmer one: −4 & −1 is −1."
- authority, SPECIFICATION/meta/specs/DECISIONS.md l.15245: "`&` is three-valued AND (min), `|` is OR (max)"
