# Run 4 (max effort): the three findings beyond the plants, checked by hand

Checked by Claude Opus 5.5 against the same corpus (the spec and the compiler source at 2db9ee08, the docs at a88547c).

**5. 05_ERRORS l.258, "six that every program can meet": not a docs fault.** Savant set it against D-179's sentence "PLUS the entire system family". The compiler adds exactly those six to every program (`reach_add_system` for Unreachable, HeapOom, HeapBadRequest, WildLeak, StackExhausted and MachineFault). The rest of the family is added only when the program uses the operation behind it ("the conditional system detectors", D-179's amendments from 1.1.7's build). The docs say the same. D-179's original sentence was never marked as narrowed, so the finding points at a wording gap in the spec. It doesn't point at the docs.

**6. 10_MODULES l.122, `gr.Grade:g` refused with NITPICK-PARSE-001: false.** We compiled this on 12-06. As a local declaration, the form the page uses, it is PARSE-001 ("expected `;`, found `:`"). The resolver's "a module is not a type" applies only in a parameter's type position, which the page doesn't use. Savant made the same claim at high effort on 12-06.

**7. 05_ERRORS l.256, "Every program has exactly one `failsafe`": false.** The spec says libraries don't define `failsafe`, which is required only for executables. A library is not a program in the page's sense: every program on these pages is an executable with a `main`. At most a wording taste.

**Score for run 4:** 4 of 4 plants, 0 real docs faults beyond them, 2 false claims and 1 that points at the spec's own wording.
