# nitwasm against the WebAssembly specification: three runs, every finding checked (2026-12-15)

**The corpus** (`examples/nitwasm/corpus.toml`, sha256 `44d167f7…`): 1,370,607 Savant tokens.
- the WebAssembly core spec (`c92c47aa`, 47 files) and the legacy exception proposal (`af287a73`, 11), as the authority;
- Nitpick's spec (`2db9ee08`, 22), as reference;
- nitwasm at `38d7cc3` (9 files), under review.

**The answer key:** 22 faults that a final review by five Claude reads found on 2026-12-14, each confirmed against V8 (nitwasm README, "Found in the final review", A1–A22). The key was never in the corpus. `38d7cc3` is the last commit before nitwasm's README listed them.

| run | effort | time | output tokens | findings |
|---|---|---:|---:|---:|
| low1 | low | 11.7 min | 48,111 | 2 |
| high1 | high | 23.5 min | 95,984 | 2 |
| low2 | low | 11.7 min | 42,776 | 1 |

Every quote checks (`exact`).

**Each finding**, tested on a build of the same code (sha256 `cfa0a7f1…`) and on V8 (Node 24.24.0):

1. **A global's initialiser may read a global defined after it** (low1 #1, high1 #2; low2 #1 names it too). **TRUE, and in the review's extra list (decode-exec 7).**
   - V8 refuses the module ("Invalid global index").
   - nitwasm refuses it too, but only at instantiation. In a plain run the outcome is the same. Under `--store` it lost the whole script's output, which is decode-exec 7, fixed 2026-12-15 (663778a).
2. **`array.new_data` with no DataCount section** (low1 #2). **TRUE: A4's second half.**
   - With the DataCount section removed, V8 refuses ("invalid data segment index"), and nitwasm runs the module and returns 1.
   - A4's fix note asks for exactly this check. Still open at the time of writing.
3. **`funcref` as a value type under `--wasm1`** (high1 #1). **TRUE CLASS, WRONG EXAMPLE: A18.**
   - The example given, a `funcref` parameter, was already refused.
   - A `funcref` local or global ran (returning 3), which is A18. Fixed 2026-12-15.
4. **A table's initialiser may read a defined global** (low2 #1). **TRUE, and NEW: in none of the review's lists.**
   - `(global funcref (ref.null func)) (table 1 funcref (global.get 0))` is refused by V8 ("Invalid global index: 0"), as the spec allows only imported globals there.
   - nitwasm runs it, before and after the fixes of 2026-12-15. It is listed in nitwasm's README as A23, found by Savant.

**Net:** 5 findings, 4 distinct claims, none false (one example of a true class was the wrong form).
- Of the answer key's 22, the runs found **2 (A18 and A4's second half)**, plus one item from the review's own longer list.
- They also found **one real fault that five full Claude reads missed.**

Recall against this key is low. The precision was complete, and the new find is real.

The inputs and both builds' outputs are kept by the project's management.
