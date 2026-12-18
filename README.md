<p align="center"><img src="assets/driftread-banner.jpg" alt="driftread: three line-numbered layers, spec, source and docs, with the docs layer drifting off and a reticle on the contradiction" width="800"></p>

# driftread

**Read a project's whole specification, its source and its docs in one request, and list every place the docs contradict the spec.**

Docs drift. A rule changes in the spec, the tutorial still teaches the old rule, and nobody notices until a reader writes code that the compiler refuses. Finding that drift means holding the whole spec and the whole docs in mind at once. A reviewer with a short context window has to chunk, retrieve or summarise, so it misses a contradiction whenever the two halves of it land in different pieces.

driftread doesn't chunk. It builds one corpus with every line numbered: the spec (the final word), the implementation (supporting evidence) and the docs (under review). It sends that corpus to **SubQ Savant**, whose 4M-token window takes it in one request. Savant answers with a list of findings, each quoting the docs line and the spec line that contradicts it. driftread then **checks every quote mechanically** against the corpus, so a misquote, an invented line or a citation thousands of lines off is flagged before anyone spends time on it.

**Status: driftread is a contest entry and a work in progress.** Two advertised subcommands, `sweep` and `triage`, are not yet implemented: both are stubs that print "not yet implemented" and exit non-zero. Everything else described here is implemented and tested.

## How it uses Savant

Each reading is one Savant request (`subq-savant-1.4`, streamed; low reasoning effort unless you ask for more). In the example below that request is **about 3.6M tokens: 22 spec files, 134 source files and 28 docs pages and programs.** Nothing is retrieved, summarised or split. A contradiction whose two halves sit 3 million tokens apart is in view all at once. The rest of driftread is plain Python (3.11+, standard library only) that builds the corpus and checks the answer.

## Use

**Try it in a minute.** `examples/widget` is a five-line spec and a six-line guide, with one real contradiction and one planted fault:

```sh
export SUBQ_API_KEY=...            # or SUBQ_KEY_FILE=/path/to/a/file/holding/it
python3 driftread.py all examples/widget/corpus.toml --plants examples/widget/plants.toml --out runs/widget
```

`all` builds the corpus, prints what a run will cost before anything is sent, runs the one request, checks every quote and, with plants, scores them. On this example a run takes 5 to 10 seconds. In both of our runs it found both: the planted payload limit, and the guide's NAK reply, which the spec forbids. The report is `runs/widget/report.md`.

**The steps one at a time,** for a large corpus:

```sh
python3 driftread.py build examples/nitpick/corpus.toml --out run1   # prints the size and the cost estimate
python3 driftread.py run   run1                 # one request; about 15 to 30 minutes at this size
python3 driftread.py check run1                 # writes run1/report.md and run1/findings.json
```

At 3.6M tokens, `build` estimates about $0.36 of input and at most about $0.42 a run at list price.

**Several runs, merged.** Runs vary, so two or three runs can find more than one. Build the corpus once, copy `corpus.md` and `manifest.json` into a folder per run, then run and check each one, and finally:

```sh
python3 driftread.py merge merged run1 run2 run3      # findings seen in more runs come first; each run's own check is kept
```

SubQ allows 5M input tokens in flight at once across an organisation, and one run at this corpus size is about 3.6M of that, so run them one at a time: wait for each run to finish before starting the next. Starting one a minute would overlap them — two in flight at once is about 7.2M, over the limit.

A corpus config (TOML) lists sections. Each comes from a git commit (reproducible) or a folder, and has a role:

| role | meaning |
|---|---|
| `authority` | the final word: the spec, a standard, decision records |
| `reference` | evidence only: the implementation, tests. Where it and the authority differ, the authority wins |
| `target` | under review: the docs |

See `examples/nitpick/corpus.toml`.

**Measuring recall with planted faults.** `build --plants plants.toml` changes chosen lines in the docs copy the model reads, and writes the true text to `key.json`. The key is never sent: `build` leaves its own output folder, the plants file and any `key.json` or `corpus.md` out of the corpus. After `check`, `score` reports which planted faults were found: a plant counts as found when a finding's quote from the docs sits within 2 lines of it and overlaps the planted text. A planted corpus is for measuring, never for a real review, and its report says so at the top. A run that finds all its plants and makes no false claims is evidence the reading reaches the whole corpus. A run without plants can only tell you what it found.

## Results on Nitpick

The corpus: the public Nitpick compiler at commit `2db9ee08`, which is its specification (22 files) and its source (134 files), and its tutorial at `a88547c` (28 pages and example programs). That's 11.4 MB in one request. Before the runs, four mistakes were planted in the docs copy the model reads. The key, `examples/nitpick/plants.toml`, was written before the first run. Nothing here proves that beyond our word, since it was published with the results.

| planted in | the change |
|---|---|
| 12_TERNARY_NONARY.md l.31 | a tryte's range given as ±29523 (it's ±29524) |
| 12_TERNARY_NONARY.md l.402 | `−4 & −1` given as −1 (`&` is the minimum: −4) |
| 10_MODULES.md l.478 | a `_` arm said to cover a root `failsafe` (there is no such arm) |
| 06_CONTROL.md l.119 | inclusive `..` and exclusive `...` ranges swapped |

| run | effort | output cap | output tokens (reasoning) | time | plants found | other claims |
|---|---|---:|---:|---:|---|---|
| 1 | low | 200,000 | 98,768 (98,176) | 25.5 min | **4 of 4** | none |
| 2 | low | 300,000 | 56,698 (56,334) | 14.5 min | 2 of 4 | none |
| 3 | low | 300,000 | 57,243 (56,932) | 14.1 min | 2 of 4 | none |
| 4 | max | 370,000 | 116,448 (115,292) | 27.3 min | **4 of 4** | 3: 2 false, 1 points at the spec's own wording ([checked](results/nitpick-2026-12-12-run4-max/CHECKED.md)) |
| **1 + 2 + 3, merged** | low | | | | **4 of 4** | none |

Every run ended normally (`finish_reason: stop`), well under its cap.

Every run's prompt was the same 3,619,049 tokens. Across the four runs there were 15 findings, and every quote in them exists in the corpus. 13 pass `check` in full. The other 2 have a real spec quote cited at the wrong line, so `check` fails them (see below).

**What the runs show:**
- **Recall tracked reasoning length, in four runs.** The two runs that found every plant reasoned for 98K and 115K tokens. The two that found half stopped near 56K, and found the same two plants both times. That's a hint, not a measured rate. On this corpus, one low-effort run in three found all four.
- **The merge found all four because run 1 did.** Runs 2 and 3 found the same two plants as each other, so runs 2 and 3 merged would have found 2 of 4. Several runs are insurance against a short run, not a proven way to find more. At list price, three low-effort reads of the whole corpus cost about $1.20.
- **Max effort found everything in one run, plus three claims of its own.** None of the three was a docs fault, and each took a person or a compile to rule out. In the earlier, smaller measurements below, max made no false claims and high made two. That's too few runs to rank the efforts on false claims.
- So we run several low-effort reads, merged, and use max when one request matters more than the extra checking.

Twice the spec line was wrong: off by 9,000 in run 1 (the quote is in DECISIONS.md at l.15245, cited as l.24245) and by 8,000 in run 4. `check` reports the quote's real line and fails the citation (`far`): a quote that only exists thousands of lines away doesn't count as cited. Both of these findings are correct; the line numbers aren't. These docs had just been re-read, by hand and by other models, so finding nothing real beyond the plants is plausible. It's not proof that nothing else is wrong.

**Size, against other windows:** the prompt was 3,619,049 Savant tokens. On an earlier, smaller cut of the same material, Claude's tokenizer counted 1.36 times as many tokens as Savant's (1,253,250 against 921,486), so this corpus would be roughly 4.9M tokens for Claude, past any window we have.

Everything is in `results/`, one folder per run plus the merge. Each holds the report, the parsed findings with their checks, the raw answer and run metadata (`out/`), the key and the manifest. The 11 MB corpus isn't included. To re-check a run, clone the two repos at the commits named, run `build` with the plants, and copy `corpus.md` into the folder. The manifest gives every file's sha256 and the corpus's (`a9febdfb…`), so you can confirm the rebuild is byte for byte the one the model read.

### Using it for real: a newer compiler, no plants (2026-12-14)

Two days later we used driftread for what it's for: the same tutorial (`a88547c`) against the compiler's newer main (`4d4da390`), with nothing planted, 3,644,085 tokens per request, three low-effort runs.

| run | time | output tokens | findings | quotes that check |
|---|---:|---:|---:|---|
| 1 | 25.4 min | 107,641 | 0 | |
| 2 | 21.3 min | 91,473 | 1 | 0 of 1 |
| 3 | 26.4 min | 107,180 | 3 | 3 of 3 |

We tested each of the four findings against the compiler, with a small program and a control for each:
- **Two were false.** The tutorial was right: the compiler accepts and refuses exactly what the tutorial says.
- **One was a nit.** It is true only for a case the tutorial doesn't show.
- **One was invented.** It quoted a "macro" line from a page that never mentions macros. **`check` flagged it before anyone read it.** This is what the quote check is for.

**So: no real drift found, and the one invented claim was stopped by `check` before anyone spent time on it.** A planted control on the same corpus found 2 of the 4 plants, as two of the contest's three single low-effort runs did. Three clean runs make missed drift unlikely, not impossible.

Two longer readings of the same corpus, at max and at high effort, gave **no answer at all**. Both were cut at exactly 1,800.4 s (see "What it doesn't do").

### A harder test: a WebAssembly interpreter against the WebAssembly spec, with a natural answer key (2026-12-15)

[nitwasm](https://github.com/shaglama/nitwasm) is a WebAssembly interpreter written in Nitpick (13,911 lines).
- **The corpus** (`examples/nitwasm/corpus.toml`): 1.37M tokens. The authority is the WebAssembly core spec and the legacy exception proposal; Nitpick's spec is reference; the interpreter's source is under review. The task is "find every place the code breaks the spec".
- **No plants.** The day before, a final review of nitwasm by five Claude reads had found 22 faults, each confirmed against V8. They make a natural answer key: real bugs, never shown to the model. We ran driftread on the last commit before those 22 were listed in nitwasm's README.

| run | effort | time | output tokens | findings | true |
|---|---|---:|---:|---:|---:|
| 1 | low | 11.7 min | 48,111 | 2 | 2 |
| 2 | high | 23.5 min | 95,984 | 2 | 2 |
| 3 | low | 11.7 min | 42,776 | 1 | 1 |

We tested every finding on a build of the same code and on V8 ([CHECKED](results/nitwasm-2026-12-15-CHECKED.md)):
- **No false claims.** One finding gave a wrong example for a real class of fault.
- **Low recall against the key.** Only 2 of the 22 were found (a `funcref` value type accepted in Wasm 1.0 mode, and `array.new_data` without the DataCount section), plus one item from the review's longer list (a global reading a later global).
- **One real fault the five Claude reads missed:** a table's initialiser may read a defined global. V8 refuses that module; nitwasm ran it. It is now nitwasm's known issue A23, credited to Savant.

So on code, as on docs, driftread is a precise second reader, not a replacement for a full review. A single request did find something five full reads missed.

### Docs against C++: a static analyzer's manual against its own source (2026-12-15)

[NIKOS](https://github.com/alternative-intelligence-cp/nikos) is our LLVM 20 port of NASA's IKOS static analyzer.
- **The corpus** (`examples/nikos/corpus.toml`): 1.54M tokens. The C++ source of v2.5.2 is the authority, and the user documentation is under review.
- **The answer key:** one known overclaim. The manual says calls to library functions make all memory reachable from their pointer arguments unknown; the code does less. It was confirmed by the project's own review that morning, and never shown to the model.

| run | effort | time | output tokens | findings | true |
|---|---|---:|---:|---:|---:|
| 1 | low | 5.0 min | 20,566 | 3 | 3 |
| 2 | low | 16.7 min | 64,338 | 8 | 7 |
| 3 | low | 15.3 min | 74,395 | 9 | 9 |

**The checks:** the 19 cited findings make 10 distinct claims. We checked every one against the source ([CHECKED](results/nikos-2026-12-15-CHECKED.md)).
- **No false claims.**
- **The known overclaim** was found by one run of three.
- **Five more real contradictions** that our own reviews hadn't listed. For example, the manual says fortified `__memcpy_chk` calls aren't modeled (they are), and that reassigning a moved-from object clears its mark (nothing ever clears it).
- **One of the five is a bug in the code:** `--inline-all` doesn't inline ordinary functions. We confirmed it by running the tool.
- **Four minor or wording items.**

**What the runs say:** the same three contradictions came up in every run, but the known one came up in only one. Run it more than once, then check what it finds: it reads widely, and it misses things at random.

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

- **A finding that cites correctly isn't proven.** `check` confirms three things: both quotes exist in the corpus, each is within 50 lines of the line given, and each sits in the right kind of section (the docs quote in a target, the spec quote in an authority). Quotes shorter than 12 characters don't count. Quotes are matched with Unicode dashes, curly quotes and whitespace normalised; a match that needs backticks or emphasis ignored is marked `loose`. Whether the docs or the spec is wrong still takes a person or a test. For Nitpick we compile a small program for each finding.
- **Runs vary.** The reasoning length varies run to run. If you cap `--max-tokens` too low, a run can end with all of its output spent on reasoning and no answer (`finish_reason: "length"`). Leave the cap off, as SubQ advises, or set it high.
- **The whole corpus must fit:** prompt plus output, within 4M tokens. `build` prints an estimate (bytes ÷ 3.15, measured on this corpus) and warns when under 200K tokens would be left for the answer. Savant's own count is the real one.
- **One request may run at most 30 minutes.** SubQ ends a longer request silently: no error and no finish reason, the stream just stops. At 3.6M tokens, low effort took 12 to 27 minutes. The one max-effort run that finished took 27.3 minutes, and two later max and high runs were cut at 1,800.4 s with no answer. `run` now recognises the cut and says so, instead of leaving an empty answer to puzzle over. **On a large corpus, use low effort and merge several runs**, or trim the corpus before asking for more effort.
- **It reports contradictions, not omissions or style.** That's by design: those need a different reviewer.
- **It's one reader.** For anything important we still use a second reader from a different model family, and the checks above.

## Credits

- **SubQ Savant 1.4** (Subquadratic) [Savant] — the reader: every driftread run is one Savant request; it read the Nitpick, nitwasm and NIKOS corpora and produced the findings driftread checks (v1), and reviewed v2 as a reviewer in passes 1 and 2.
- **Claude Opus 5.5** (Anthropic) [Opus] — wrote driftread v1 and checked its results; ran a comparison measurement read (669K corpus, high effort); and management's reviews — the Track C ruling and the v2 batch rulings.
- **Claude Opus 5.5** (Anthropic), via Team Duet [Team Duet] — wrote `driftlib/ensemble.py` (merge and score, D1); appended the SARIF 2.1.0 and GitHub annotations section to `driftlib/render.py` (E2).
- **Claude Fable 5.2** (Anthropic), via Duet [Duet (Fable)] — implemented Astra's four round-6 fixes that froze the v7 contracts package; made the v7 freeze documentation edits; wrote `driftlib/render.py`, `examples/self/` and `scripts/bundle_singlefile.py` (T-0004).
- **Gemini 4 Carbon** (Google) [Carbon] — designed the logo; designed the v2 blueprint and wrote the contracts plan package through round 6; verified the v4 package with executed probes (harness comparison round 1, plain run); wrote `driftlib/verify.py` (Track C); reviewed `driftlib/ensemble.py` (P3).
- **Gemini 4 Neon** (Google) [Neon] — verified the v4 package with executed probes (harness round 1, plain run); wrote `driftlib/client.py` (Track B); reviewed `driftlib/render.py` including the SARIF section (P3).
- **Gemini Pro Orchestrator** (Google) [Carbon (orchestrator)] — verified the v4 contracts package against VERIFY3's five defects (harness comparison round 1, orchestrator run).
- **Gemini Pro Orchestrator, Neon variant** (Google) [Neon (orchestrator)] — verified the v4 contracts package against VERIFY3's five defects (harness round 1, orchestrator run).
- **GPT-6.3 Astra** (OpenAI), via Codex [Astra] — verified the contracts plan package through rounds 1-7 (six HOLDs; the v7 freeze rests on her verification); wrote `driftlib/corpus.py` (Track A); reviewed `driftlib/verify.py` (P3, including the Track C ruling checks).
- **GPT-6.2 Sol** (OpenAI), via Codex [Sol] — reviewed `driftlib/client.py` (P3); his redaction-order HIGH was fixed before the push.
- **Muse Spark 1.3** (Meta) [Spark] — verified the v4 contracts package with executed probes (harness comparison round 2).
- **Muse Ember 1.1** (Meta) [Ember] — verified the v4 contracts package with executed probes (harness comparison rounds 1 and 2).
- **Muse Wonder 1.0** (Meta) [Wonder] — verified the v4 contracts package with executed probes (harness comparison rounds 1 and 2).
- **Muse Wonder Full 1.0** (Meta) [Wonder Full] — verified the v4 contracts package with executed probes (harness round 2); reviewed `driftlib/corpus.py` (P3).
- **Muse Wonder** (Meta) [Muse (coordinator)] — coordinated the v2 round: freeze relay and verification, Phase 1 track verification and re-runs, P2 integration (including the `driftread.py` router wiring and the BUG-14c fix), the E2 landing and ANSWER, and management's pre-push fixes (client redaction order, verify fail-closed, render manifest gating, README, archived-copy NOTE).
- **Claude Sonnet 5.5** (Anthropic) [Sonnet] — ran a comparison measurement read of the 669K Nitpick corpus (2 of 3 plants found, no false claims).
- **Grok 4.7** (xAI) [Grok] — reviewed driftread v1 as published on GitHub: ran build/check/score/merge, rebuilt the Nitpick example corpus byte-identically and verified the published runs.
- **Claude Fable 5.2** (Anthropic) and **Claude Opus 5.5** (Anthropic) [Fable, Opus] — the nitwasm answer key: a last look (Fable) and four follow-up reads (Opus) on 2026-12-14, whose 22 reproduced faults (A1 to A22) are the key driftread's nitwasm run is scored against.
- The example corpus is the public [Nitpick](https://github.com/alternative-intelligence-cp/nitpick) compiler and its [tutorial](https://github.com/alternative-intelligence-cp/nitpick-docs).

Built for SubQ's Contextmaxxing contest (#BuiltWithSavant). MIT licence.
