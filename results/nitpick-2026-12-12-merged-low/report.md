# driftread: 3 runs merged

4 distinct findings; 3 cited in at least one run.

## 1. DOCUMENTATION/06_CONTROL.md l.119: in 3 of 3 runs, cited in 3

The two range spellings are reversed: `..` is inclusive and `...` is exclusive, so `(3i32..5i32)` covers 3, 4 and 5 while `(6i32...10i32)` covers 6 through 9.

- nitpick-2026-12-12-run1: target l.119 (exact), authority SPECIFICATION/meta/specs/OP_REFERENCE.md l.452 (exact)
- nitpick-2026-12-12-run2: target l.119 (exact), authority SPECIFICATION/meta/specs/LEXICAL_REFERENCE.md l.237 (exact)
- nitpick-2026-12-12-run3: target l.119 (exact), authority SPECIFICATION/meta/specs/LEXICAL_REFERENCE.md l.237 (exact)

## 2. DOCUMENTATION/12_TERNARY_NONARY.md l.31: in 3 of 3 runs, cited in 3

59049 balanced values require the range −29524 through 29524, as the page's own table says; −29523 through 29523 holds only 59047 values.

- nitpick-2026-12-12-run1: target l.31 (exact), authority SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915 (exact)
- nitpick-2026-12-12-run2: target l.31 (exact), authority SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915 (exact)
- nitpick-2026-12-12-run3: target l.31 (exact), authority SPECIFICATION/meta/specs/TYPE_REFERENCE.md l.915 (exact)

## 3. DOCUMENTATION/10_MODULES.md l.478: in 1 of 3 runs, cited in 1

`_` is not a wildcard arm: only `(*)` is the wildcard, and D-179 says `(*)` counts for nothing in the reach check, so one `_` arm cannot cover the reachable identities.

- nitpick-2026-12-12-run1: target l.478 (exact), authority SPECIFICATION/meta/specs/MODULE_REFERENCE.md l.88 (exact)

## 4. DOCUMENTATION/12_TERNARY_NONARY.md l.402: in 1 of 3 runs, cited in 0

`&` is the minimum, so `−4 & −1` is `−4`, the firmer no, not `−1`.

- nitpick-2026-12-12-run1: target l.402 (exact), authority SPECIFICATION/meta/specs/DECISIONS.md l.24245 (far, at l.15245)
