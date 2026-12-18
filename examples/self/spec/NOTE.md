# Note on this copy of doc 01

The `01-CONTRACTS-AND-WIRE-PROTOCOLS.md` in this folder is an archived copy,
kept byte-for-byte as it stood when the example corpus in `examples/self/` was
built. It predates management's Ruling 2 (2026-12-17, on the Track C
contradiction), and it differs from the frozen doc 01 in exactly two places:

1. **Section 5.2 item 2 — the past-EOF outcome.** This copy says an
   out-of-range raw cited line fails as "too short", "not found" or "bad line"
   and never certifies as "exact", "near" or "relocated". Under Ruling 2, the
   frozen text erases the citation to `cited = None` and certifies "relocated"
   when the quote is at least 20 normalized characters long and occurs exactly
   once (`L >= 20` and `len(hits) == 1`). The code follows the ruling.
2. **The range-endpoint sentence.** The frozen text states, in section 1.6 and
   again in section 5.2 item 2, that on the live path only the start of a
   cited range is used and the upper endpoint is bounded only by
   `upgrade_v1_finding_row`. This copy does not have that sentence.

The copy itself is deliberately not edited: it is the text the archived
example corpus was actually built from. Where the two disagree, the frozen
doc 01 (the v7 package) governs.
