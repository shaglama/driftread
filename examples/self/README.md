# examples/self: driftread reading its own contract package

This is the dogfood corpus. It points driftread at the frozen v7 contract package of driftread itself and
asks one question: where do the wire schemas and the planning documents contradict the normative
specification?

```
python3 driftread.py build examples/self/corpus.toml
```

No git checkout, no network and no plants file are needed. Every section is a folder next to `corpus.toml`.

## Sections and roles

| Section | Role | Folder | Files |
| --- | --- | --- | --- |
| `CONTRACT_SPEC` | authority | `spec/` | `01-CONTRACTS-AND-WIRE-PROTOCOLS.md` |
| `WIRE_SCHEMAS` | target | `schemas/` | the four `*.schema.json` files |
| `PLAN_DOCS` | target | `plans/` | docs 00, 02, 03, the package `README.md`, `REVISION-NOTES-v7.md` |

Why these roles: doc 01 calls itself the normative specification, so it is the final word. The JSON Schemas
put the file formats it describes into machine-readable form, and the planning documents make claims about
the same contracts, so both are under review.

If you would rather treat the schemas as a second final word and read only the planning documents against
them, change the role of `WIRE_SCHEMAS` to `authority` in `corpus.toml` and adjust the task text. Nothing
else changes.

## The contract module is not in this folder

`driftlib/contracts.py` is frozen and has one home. No copy of it is kept here. `corpus.toml` ends with a
commented-out `CONTRACT_CODE` section that reads the module in place (`dir = "../../driftlib"`). It is off by
default because a `dir` outside the config's folder has not been tried with the v2 builder.

## The files are copies

The files under `spec/`, `schemas/` and `plans/` are byte-identical copies of documents and schemas from the
frozen v7 package (Rev 7, frozen 2026-12-17). `SHA256SUMS` lists their SHA-256 digests; check them with:

```
cd examples/self && sha256sum -c SHA256SUMS
```

If the package is ever revised, replace the copies and regenerate `SHA256SUMS`, or the corpus will be reading
a stale package.

## Size

10 files, 233,865 bytes of source. With line numbers and headers the corpus is about 263,000 bytes, roughly
84,000 tokens by driftread's estimate, which is about 2% of the 4,000,000-token window. One low-effort
reading costs about a cent of input at list price.
