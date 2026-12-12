# driftread

**Read a project's whole specification, its source and its docs in one request, and list every place the docs contradict the spec.**

Docs drift. A rule changes in the spec, the tutorial still teaches the old rule, and nobody notices until a reader writes code that the compiler refuses. Finding that drift means holding the whole spec and the whole docs in mind at once. A reviewer with a short context window has to chunk, retrieve or summarise, so it misses a contradiction whenever the two halves of it land in different pieces.

driftread doesn't chunk. It builds one corpus with every line numbered: the spec (the final word), the implementation (supporting evidence) and the docs (under review). It sends that corpus to **SubQ Savant**, whose 4M-token window takes it in one request. Savant answers with a list of findings, each quoting the docs line and the spec line that contradicts it. driftread then **checks every quote mechanically** against the corpus, so a misquote or an invented line is flagged before anyone spends time on it.

## How it uses Savant

Each reading is one Savant request (`subq-savant-1.4`, streamed; low reasoning effort unless you ask for more). In the example below that request is **about 3.6M tokens: 22 spec files, 134 source files and 28 docs pages and programs.** Nothing is retrieved, summarised or split. A contradiction whose two halves sit 3 million tokens apart is in view all at once. The rest of driftread is plain Python (3.11+, standard library only) that builds the corpus and checks the answer.

## Use

```sh
export SUBQ_API_KEY=...            # or SUBQ_KEY_FILE=/path/to/a/file/holding/it
python3 driftread.py build examples/nitpick/corpus.toml --out run1
python3 driftread.py run   run1                 # one request; about 15 to 25 minutes at this size
python3 driftread.py check run1                 # writes run1/report.md and run1/findings.json
```

**Several runs, merged.** Runs vary, so two or three runs find more than one. Build the corpus once, copy `corpus.md` and `manifest.json` into a folder per run, then run and check each one, and finally:

```sh
python3 driftread.py merge merged run1 run2 run3      # findings seen in more runs come first
```

SubQ allows 5M input tokens a minute, so at this corpus size start one run per minute, not all at once.

A corpus config (TOML) lists sections. Each comes from a git commit (reproducible) or a folder, and has a role:

| role | meaning |
|---|---|
| `authority` | the final word: the spec, a standard, decision records |
| `reference` | evidence only: the implementation, tests. Where it and the authority differ, the authority wins |
| `target` | under review: the docs |

See `examples/nitpick/corpus.toml`.

**Measuring recall with planted faults.** `build --plants plants.toml` changes chosen lines in the docs copy the model reads, and writes the true text to `key.json`. The key is never sent. After `check`, `score` reports which planted faults were found. A run that finds all its plants and makes no false claims is evidence the reading reaches the whole corpus. A run without plants can only tell you what it found.

## Results on Nitpick

The corpus: the public Nitpick compiler at commit `2db9ee08`, which is its specification (22 files) and its source (134 files), and its tutorial at `a88547c` (28 pages and example programs). That's 11.4 MB in one request. Before the run, four mistakes were planted in the docs copy the model reads, and the key was sealed in `examples/nitpick/plants.toml`:

| planted in | the change |
|---|---|
| 12_TERNARY_NONARY.md l.31 | a tryte's range given as ±29523 (it's ±29524) |
| 12_TERNARY_NONARY.md l.402 | `−4 & −1` given as −1 (`&` is the minimum: −4) |
| 10_MODULES.md l.478 | a `_` arm said to cover a root `failsafe` (there is no such arm) |
| 06_CONTROL.md l.119 | inclusive `..` and exclusive `...` ranges swapped |

| run | effort | output tokens (reasoning) | time | plants found | other claims |
|---|---|---:|---:|---|---|
| 1 | low | 98,768 (98,176) | 25.5 min | **4 of 4** | none |
| 2 | low | 56,698 (56,334) | 14.5 min | 2 of 4 | none |
| 3 | low | 57,243 (56,932) | 14.1 min | 2 of 4 | none |
| 4 | max | 116,448 (115,292) | 27.3 min | **4 of 4** | 3: 2 false, 1 points at the spec's own wording ([checked](results/nitpick-2026-12-12-run4-max/CHECKED.md)) |
| **1 + 2 + 3, merged** | low | | | **4 of 4** | none |

Every run's prompt was the same 3,619,049 tokens. All 15 findings across the four runs cited correctly: every quote was found in the corpus.

**What the runs show:**
- **Recall follows reasoning length.** The two runs that found every plant reasoned for 98K and 115K tokens; the two that found half stopped near 56K and found the same two plants both times. On this corpus, one low-effort run in three found all four.
- **Merging fixes that cheaply.** Three low-effort runs merged found all four, with nothing false. At list price that's about $1.20 for three reads of the whole corpus.
- **Max effort finds everything in one run but says more than it should.** It found all four plants in one request and added three claims of its own. None was a docs fault. Each takes a person or a compile to rule out.
- So the default is several low-effort runs, merged. Use max when one request matters more than the extra checking.

One spec line number was off by 9,000 in run 1 (the quote is in DECISIONS.md at l.15245, cited as l.24245), and by 8,000 in run 4. `check` found the quote at its real line both times, which is exactly the kind of slip the mechanical check is for. These docs had just been re-read, by hand and by other models, so finding nothing real beyond the plants is plausible. It's not proof that nothing else is wrong.

**Size, against other windows:** the prompt was 3,619,049 Savant tokens. On an earlier, smaller cut of the same material, Claude's tokenizer counted 1.36 times as many tokens as Savant's (1,253,250 against 921,486), so this corpus would be roughly 4.9M tokens for Claude, past any window we have.

Everything is in `results/`, one folder per run plus the merge: the report, the parsed findings with their checks, the raw answer, the sealed key, and the manifest (every file's sha256, so the corpus can be rebuilt byte for byte).

### Earlier measurements (December 2026, smaller cuts, same three original plants)

| corpus | model | plants found | false claims | cost |
|---|---|---|---|---|
| 669K tokens (spec + docs, trimmed to fit 1M) | Savant, low effort | 3 of 3 | 0 | ≈ $0.10 |
| same | Savant, high | 3 of 3 | 2 | ≈ $0.13 |
| same | Savant, max | 3 of 3 | 0 | ≈ $0.16 |
| same (906K Claude tokens) | Claude Sonnet 5.5, high | 2 of 3 | 0 | $1.94 |
| same | Claude Opus 5.5, high | 2 of 3 | 0 | $3.84 |
| 921K (spec + docs, whole) | Savant, low | 3 of 3 | 1 arguable | ≈ $0.14 |
| 3.35M (spec + source + docs) | Savant, low | 3 of 3 | 0 | ≈ $0.36 |

One run each, so read them as signs, not rates. Costs are list prices: Savant at $0.10 per M input and $0.50 per M output, Claude at its API list prices with uncached input.

## What it doesn't do

- **A finding that cites correctly isn't proven.** `check` confirms that both quotes exist at (or near) the lines given. Whether the docs or the spec is wrong still takes a person or a test. For Nitpick we compile a small program for each finding.
- **Runs vary.** The reasoning length varies run to run. If you cap `--max-tokens` too low, a run can end with all of its output spent on reasoning and no answer (`finish_reason: "length"`). Leave the cap off, as SubQ advises, or set it high.
- **The whole corpus must fit:** prompt plus output, within 4M tokens. `build` prints an estimate (bytes ÷ 3.16, measured on this corpus). Savant's own count is the real one.
- **It reports contradictions, not omissions or style.** That's by design: those need a different reviewer.
- **It's one reader.** For anything important we still use a second reader from a different model family, and the checks above.

## Credits

- **SubQ Savant 1.4** does the reading.
- **Claude Opus 5.5** (Anthropic) wrote driftread and checked the results.
- The example corpus is the public [Nitpick](https://github.com/alternative-intelligence-cp/nitpick) compiler and its [tutorial](https://github.com/alternative-intelligence-cp/nitpick-docs).

Built for SubQ's Contextmaxxing contest (#BuiltWithSavant). MIT licence.
