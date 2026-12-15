# NIKOS: its documentation against its own C++ source, three runs, every finding checked (2026-12-15)

**The corpus** (`examples/nikos/corpus.toml`, sha256 `07244cf2…`): 1,535,558 Savant tokens.
- **The authority:** NIKOS v2.5.2's source (tag `7014a1a`; analyzer, ar, frontend/llvm and core/include, no tests; 405 files).
- **Under review:** the README, doc/USAGE.md, doc/OVERVIEW.md, TROUBLESHOOTING.md and doc/LLVM20_AR_CHANGES.md.

**The answer key:** USAGE.md l.276–278 and l.452–457 say that calls to functions without a body make "the memory reachable from their pointer arguments" unknown. The code does less: it forgets one level, and it ignores a write through an unknown pointer. The project's own review confirmed this on 2026-12-15, and it was never in the corpus.

| run | effort | time | output tokens | findings |
|---|---|---:|---:|---:|
| low1 | low | 5.0 min | 20,566 | 3 |
| low2 | low | 16.7 min | 64,338 | 8 (one not cited, dropped) |
| low3 | low | 15.3 min | 74,395 | 9 |

**The checks:** 20 findings make 10 distinct claims. Each was checked by reading the v2.5.2 source at the cited line and around it; C5 was also run on the v2.5.2 build.

| # | claim (doc vs code) | runs | verdict |
|---|---|---|---|
| C1 | TROUBLESHOOTING l.103: the `__*_chk` fortified functions are "not modeled". `library_function.cpp` l.214–225 maps them to intrinsics that the checkers handle (`buffer_overflow.cpp` l.711, `null_dereference.cpp` l.404, …) | 3 of 3 | **TRUE** |
| C2 | USAGE l.193: "Reassigning the object clears the mark" (`uam`). `move_semantics.cpp` only ever inserts into `_moved_from` (l.86); nothing erases | 3 of 3 | **TRUE** |
| C3 | USAGE l.186: a program that never creates a thread "is not reported in `main`". `concurrency.cpp` l.1377–1379 still flags a write in a function that uses mutexes | 3 of 3 | **TRUE** |
| C4 | README l.36–40: only values without debug info get an opaque type. `type.cpp` l.752 also falls back when debug info exists but no candidate type matches | 2 of 3 | true, minor |
| C5 | USAGE l.133: `--inline-all` inlines "every function". The mark pass takes local-linkage functions only, and internalize runs later, in the second pass-manager phase | 2 of 3 | **TRUE, and a working bug**: on the v2.5.2 build, `-opt=aggressive -inline-all` inlines a `static` function but leaves a call to an ordinary one |
| C6 | USAGE l.256: "Without APRON, `dbm` and `var-pack-dbm` are the relational options". `var-pack-dbm-congruence` is relational too and needs no APRON (`machine_int_domain.cpp` l.63) | 1 of 3 | true, minor |
| C7 | LLVM20_AR_CHANGES l.25: a `dbg.value` on an alloca's address "is ignored". `function.cpp` falls through to the `dbg.value` lookup (l.2072–2075) when no `dbg.declare` matches, which its own comment (l.2026–2028) says it must not | 2 of 3 | **TRUE** |
| C8 | USAGE l.135: `auto` is text "when there are fewer than 15 entries". `report.py` l.1139 uses `> 15`, so exactly 15 is text | 2 of 3 | true, trivial |
| C9 | USAGE l.456: reachable memory "becomes unknown". `exec_unknown_extern_call` passes `ignore_unknown_write = true` (`numerical.hpp` l.2403) | 1 of 3 | **TRUE: THE ANSWER KEY** |
| C10 | USAGE l.294: "`-g` is required". `ikos_analyzer.cpp` l.950 warns and goes on | 1 of 3 | wording: not enforced, though the doc's reason holds |

**Net:**
- **No false claim** among the 10.
- **The answer key** was found in 1 run of 3 (low3).
- **Five more real contradictions** that the project's own reviews hadn't listed: C1, C2, C3, C5 and C7. One of them (C5) is a bug in the code, not just the doc.
- **Four minor or wording items:** C4, C6, C8 and C10.

The NIKOS project takes all ten into its v2.5.3 docs work, and C5 as a code fix.
