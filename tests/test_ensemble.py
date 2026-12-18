#!/usr/bin/env python3
"""test_ensemble.py: offline tests for driftlib/ensemble.py (`merge`, `score`), package T-0002 / WP-04.

Covers BUG-01 (merge keeps distinct findings on one target line), BUG-09 (merged directory and
report), BUG-14 (cited-first score, score.json, empty key, realpath dedupe, label collisions), and
runs the frozen acceptance tests REG-01 and REG-13 from `test_regressions_v1.py` against this module.
REG-18 is named in the task but defined nowhere in the frozen package; its test is skipped with
that reason (see QUESTIONS.md).

Python 3.11+ standard library only, no network. Run with zero warnings:

    python3 -Werror -B test_ensemble.py           # beside ensemble.py (outbox/T-0002 layout)
    python3 -Werror -B -m unittest tests.test_ensemble   # repo layout: driftlib/ensemble.py, tests/

Optional: DRIFTREAD_NITWASM_CORPUS=/path/to/corpus.md plus DRIFTREAD_NITWASM_RESULTS=/path/to/
driftread/results replays the three archived nitwasm runs (low1, high1, low2) on the real corpus.
"""
from __future__ import annotations

import contextlib
import hashlib
import importlib.util
import io
import itertools
import json
import os
import shutil
import sys
import tempfile
import types
import unittest
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else HERE
INBOX = os.path.normpath(os.path.join(HERE, "..", "..", "inbox", "T-0002"))
CONTRACTS_SHA256 = "df5ea8834877e4b4ffd838bc406e367578e7f2e200b0ecaf5b9d9766c3bda353"


def _first(paths: list[str]) -> str | None:
    for p in paths:
        if os.path.exists(p):
            return p
    return None


def _load(name: str, path: str | None):
    if path is None:
        return None
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


CONTRACTS_PATH = _first([os.path.join(ROOT, "driftlib", "contracts.py"), os.path.join(HERE, "contracts.py"),
                         os.path.join(HERE, "driftlib", "contracts.py"), os.path.join(INBOX, "contracts.py")])
ENSEMBLE_PATH = _first([os.path.join(ROOT, "driftlib", "ensemble.py"), os.path.join(HERE, "ensemble.py"),
                        os.path.join(HERE, "driftlib", "ensemble.py")])
SCHEMA_DIR = next((d for d in (HERE, ROOT, os.path.join(ROOT, "tests"), INBOX)
                   if os.path.exists(os.path.join(d, "checked-findings-v2.schema.json"))), None)
FROZEN_PATH = _first([os.path.join(HERE, "test_regressions_v1.py"), os.path.join(ROOT, "tests", "test_regressions_v1.py"),
                      os.path.join(INBOX, "test_regressions_v1.py")])

C = _load("contracts", CONTRACTS_PATH)          # ensemble.py falls back to `import contracts` when loaded by path
E = _load("driftlib_ensemble_under_test", ENSEMBLE_PATH)
with contextlib.redirect_stdout(io.StringIO()):
    FROZEN = _load("frozen_test_regressions_v1", FROZEN_PATH)


def _sha_file(path: str) -> str:
    with open(path, "rb") as fh:
        return hashlib.sha256(fh.read()).hexdigest()


def _quiet(fn, *a: Any) -> Any:
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
        return fn(*a)


def _read(path: str) -> str:
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _jload(path: str) -> Any:
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def _jdump(path: str, obj: Any) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(obj, fh, indent=1)


# ---------------------------------------------------------------- corpus fixtures

def build_corpus(sections: list[tuple[str, str, dict[str, dict[int, str]], dict[str, int]]], *,
                 title: str = "test corpus", plants: int = 0, commits: dict[str, str] | None = None,
                 task: str = "TASK: check the target against the authority.\n") -> dict[str, Any]:
    """sections: [(name, role, {file: {line: text}}, {file: total_lines})]; unnamed lines are filler.
    -> {"prefix", "task", "manifest"} in the v1 shape driftread v1 wrote."""
    out = []
    man_sections = []
    for name, role, files, sizes in sections:
        out.append(f"##### {name} #####\n\n")
        mfiles = []
        for f, lines in files.items():
            total = sizes.get(f, max(lines) if lines else 1)
            body = [f"{i}: {lines.get(i, f'filler line {i} of {f}')}" for i in range(1, total + 1)]
            out.append(f"===== FILE: {f} =====\n" + "\n".join(body) + "\n\n")
            mfiles.append({"file": f, "lines": total,
                           "sha256": hashlib.sha256("\n".join(body).encode("utf-8")).hexdigest()})
        man_sections.append({"name": name, "role": role, "source": f"https://example.invalid/{name.lower()}",
                             "commit": (commits or {}).get(name), "skipped_binary": 0, "files": mfiles})
    out.append("##### END #####\n")
    prefix = "".join(out)
    combined = prefix + "\n" + task
    man = {"title": title, "corpus_sha256": hashlib.sha256(combined.encode("utf-8")).hexdigest(),
           "corpus_bytes": len(combined.encode("utf-8")), "est_tokens": len(combined) // 4,
           "plants": plants, "sections": man_sections}
    return {"prefix": prefix, "task": task, "manifest": man}


def write_run(d: str, corpus: dict[str, Any], findings: list[dict[str, Any]], *, v1_corpus_only: bool = False,
              key: list[dict[str, Any]] | None = None, meta: dict[str, Any] | None = None) -> str:
    os.makedirs(d, exist_ok=True)
    if v1_corpus_only:
        with open(os.path.join(d, "corpus.md"), "w", encoding="utf-8") as fh:
            fh.write(corpus["prefix"] + "\n" + corpus["task"])
    else:
        with open(os.path.join(d, "corpus.prefix.md"), "w", encoding="utf-8") as fh:
            fh.write(corpus["prefix"])
        with open(os.path.join(d, "corpus.task.md"), "w", encoding="utf-8") as fh:
            fh.write(corpus["task"])
    _jdump(os.path.join(d, "manifest.json"), corpus["manifest"])
    _jdump(os.path.join(d, "findings.json"), findings)
    if key is not None:
        _jdump(os.path.join(d, "key.json"), key)
    if meta is not None:
        os.makedirs(os.path.join(d, "out"), exist_ok=True)
        _jdump(os.path.join(d, "out", "meta.json"), meta)
    return d


def v1_row(n: int, tfile: str, tline: int, tquote: str, afile: str, aline: int, aquote: str, what: str, *,
           cited: bool = True, tcheck: str = "exact", acheck: str = "exact") -> dict[str, Any]:
    """A checked finding in the shape driftread v1 wrote (no verdict, no distances)."""
    return {"n": n, "target_file": tfile, "target_line": tline, "target_quote": tquote,
            "authority_file": afile, "authority_line": aline, "authority_quote": aquote,
            "what": what, "confidence": "medium",
            "target_check": tcheck, "target_line_actual": tline if tcheck != "not found" else None,
            "target_file_resolved": tfile, "target_how": "",
            "authority_check": acheck, "authority_line_actual": aline if acheck != "not found" else None,
            "authority_file_resolved": afile, "authority_how": "",
            "cited": cited, "problems": [] if cited else ["target quote not found"]}


def merge(out: str, dirs: list[str]) -> dict[str, Any]:
    return _quiet(E.merge, types.SimpleNamespace(out=out, dirs=dirs))


def score(d: str) -> dict[str, Any]:
    return _quiet(E.score, types.SimpleNamespace(dir=d))


def grouping(out: str) -> list[list[tuple[str, int]]]:
    """Merged rows as sorted lists of (run, member n), order-free."""
    rows = _jload(os.path.join(out, "findings.json"))
    return sorted(sorted(zip(r["runs"], [m["n"] for m in r["members"]])) for r in rows)


# A small corpus where one target line carries two distinct spec violations (the nitwasm A23 shape).
SPEC_A = "SPEC/valid/modules.rst"
SPEC_B = "SPEC/valid/instructions.rst"
TGT = "IMPL/exec.npk"
T_LINE = 40
T_QUOTE = "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }"
A_GLOBALS = "Globals are evaluated sequentially, so each constant expression sees only imported or previously defined globals."
A_TABLES = "Constant expressions occurring in tables may only have global.get instructions that refer to imported globals."
A_GLOBALS_2 = "A global.get inside a global initialiser must name an earlier global."


def small_corpus(**kw: Any) -> dict[str, Any]:
    return build_corpus([
        ("SPEC", "authority", {SPEC_A: {10: A_GLOBALS, 30: A_GLOBALS_2}, SPEC_B: {20: A_TABLES}}, {SPEC_A: 40, SPEC_B: 30}),
        ("IMPL", "target", {TGT: {T_LINE: T_QUOTE, 42: "drop list_push(@kinds, m.global_ty[gi]);",
                                  60: "if (field >= m.data_n.count) { fail BadWasm; }"}}, {TGT: 80}),
    ], **kw)


FWD = "check_const accepts a global.get of any immutable global, so a global initialiser may refer forward to a later global."
TABLE = "A table initialiser naming a DEFINED global passes validation, but the spec allows only imported globals there."


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestSetup(unittest.TestCase):
    def test_frozen_contracts_unchanged(self):
        self.assertEqual(_sha_file(CONTRACTS_PATH), CONTRACTS_SHA256)

    def test_module_does_not_redefine_contract_constants(self):
        for name in ("MERGE_TARGET_LINE_TOLERANCE", "MERGE_AUTHORITY_LINE_TOLERANCE", "MERGE_TEXT_SIMILARITY_THRESHOLD"):
            self.assertFalse(hasattr(E, name), name)


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestBug01Merge(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t0002-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.c = small_corpus()

    def run_dir(self, name: str, rows: list[dict[str, Any]], **kw: Any) -> str:
        return write_run(os.path.join(self.tmp, name), self.c, rows, **kw)

    def test_same_target_line_different_claims_stay_apart(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        r2 = self.run_dir("r2", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_B, 20, A_TABLES, TABLE)])
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        self.assertEqual(grouping(out), [[("r1", 1)], [("r2", 1)]])
        rep = _read(os.path.join(out, "report.md"))
        self.assertIn(FWD, rep)
        self.assertIn(TABLE, rep)

    def test_same_claim_joins_on_same_authority_within_25_lines(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        other = "Forward global references in initialisers are accepted by the validator."
        r2 = self.run_dir("r2", [v1_row(1, TGT, 42, "drop list_push(@kinds, m.global_ty[gi]);", SPEC_A, 30, A_GLOBALS_2, other)])
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        rows = _jload(os.path.join(out, "findings.json"))
        self.assertEqual(len(rows), 1)
        g = rows[0]
        self.assertEqual(g["runs"], ["r1", "r2"])
        self.assertEqual((g["cited_in"], g["relocated_in"], g["verified_in"]), (2, 0, 2))
        self.assertEqual(g["distinct_claims"], [FWD, other])   # both wordings kept, first-seen order
        rep = _read(os.path.join(out, "report.md"))
        self.assertIn(FWD, rep)
        self.assertIn(other, rep)

    def test_same_claim_joins_on_text_similarity_across_authority_files(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        r2 = self.run_dir("r2", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_B, 20, A_TABLES, FWD)])
        sim = E._similarity(E._claim_text(_jload(os.path.join(r1, "findings.json"))[0]),
                            E._claim_text(_jload(os.path.join(r2, "findings.json"))[0]))
        self.assertGreaterEqual(sim, C.MERGE_TEXT_SIMILARITY_THRESHOLD)
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        self.assertEqual(grouping(out), [[("r1", 1), ("r2", 1)]])

    def test_target_lines_more_than_3_apart_never_join(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        r2 = self.run_dir("r2", [v1_row(1, TGT, 60, "if (field >= m.data_n.count) { fail BadWasm; }", SPEC_A, 10, A_GLOBALS, FWD)])
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        self.assertEqual(len(grouping(out)), 2)

    def test_one_vote_per_run(self):
        rows = [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD),
                v1_row(2, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)]
        r1 = self.run_dir("r1", rows)
        out = os.path.join(self.tmp, "m")
        merge(out, [r1])
        self.assertEqual(grouping(out), [[("r1", 1)], [("r1", 2)]])

    def test_complete_linkage_and_order_independence(self):
        # x~y (similar text, different authority files), x~z (same authority file and line),
        # y and z do not join: z must stay its own finding whatever the run order (the A23 trap).
        x = v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)
        y = v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_B, 20, A_TABLES, FWD + " It is refused only at instantiation.")
        z = v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, TABLE)
        dirs = {"x": self.run_dir("x", [x]), "y": self.run_dir("y", [y]), "z": self.run_dir("z", [z])}
        for k, order in enumerate(itertools.permutations("xyz")):
            out = os.path.join(self.tmp, f"m{k}")
            merge(out, [dirs[o] for o in order])
            self.assertEqual(grouping(out), [[("x", 1), ("y", 1)], [("z", 1)]], order)

    def test_merged_rows_satisfy_contract_and_schema(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD),
                                 v1_row(2, TGT, 60, "if (field >= m.data_n.count) { fail BadWasm; }",
                                        SPEC_B, 20, A_TABLES, "Data index check misses the data count section.")])
        r2 = self.run_dir("r2", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 12, "No such sentence is in the spec.", FWD,
                                        cited=False, acheck="not found"),
                                 v1_row(2, TGT, T_LINE, T_QUOTE, SPEC_B, 20, A_TABLES, TABLE)])
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        rows = _jload(os.path.join(out, "findings.json"))
        man = _jload(os.path.join(out, "manifest.json"))
        roles = C.section_roles_from_manifest(man)
        lines = C.index_corpus_file_lines(self.c["prefix"])
        for r in rows:
            C.validate_checked_finding_v2_invariants(r, section_roles=roles, corpus_lines=lines)
            self.assertEqual(len(r), 33)
        rep_verdicts = {tuple(sorted(g["runs"])): g["verdict"] for g in rows}
        self.assertEqual(rep_verdicts[("r1", "r2")], "cited")   # cited member wins the representative
        if SCHEMA_DIR and FROZEN is not None:
            fsc = _jload(os.path.join(SCHEMA_DIR, "checked-findings-v2.schema.json"))
            msc = _jload(os.path.join(SCHEMA_DIR, "manifest-v2.schema.json"))
            self.assertTrue(FROZEN._stdlib_schema_valid(fsc, rows, strict_python_int=True))
            self.assertTrue(FROZEN._stdlib_schema_valid(msc, man, strict_python_int=True))

    def test_merge_refuses_mixed_corpora_and_missing_corpus(self):
        r1 = self.run_dir("r1", [])
        other = write_run(os.path.join(self.tmp, "r2"), small_corpus(title="other", task="TASK: other\n"), [])
        with self.assertRaises(SystemExit) as cm:
            merge(os.path.join(self.tmp, "m"), [r1, other])
        self.assertIn("same corpus", str(cm.exception.code))
        bare = os.path.join(self.tmp, "bare")
        os.makedirs(bare)
        _jdump(os.path.join(bare, "manifest.json"), self.c["manifest"])
        _jdump(os.path.join(bare, "findings.json"), [])
        with self.assertRaises(SystemExit):
            merge(os.path.join(self.tmp, "m2"), [bare])

    def test_v1_corpus_md_is_split_honestly(self):
        r1 = self.run_dir("r1", [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)], v1_corpus_only=True)
        out = os.path.join(self.tmp, "m")
        merge(out, [r1])
        g = _jload(os.path.join(out, "findings.json"))[0]
        self.assertEqual(g["verdict"], "cited")
        self.assertTrue(C.is_strict_int(g["distance_bytes"]) and g["distance_bytes"] > 0)


# The three archived nitwasm runs (results/nitwasm-2026-12-15-{low1,high1,low2}), quotes and claims
# copied from their findings.json, on a synthetic corpus that puts each quote at its real line.
NW_INSTR = "WASM_SPEC/document/core/valid/instructions.rst"
NW_MODS = "WASM_SPEC/document/core/valid/modules.rst"
NW_BMODS = "WASM_SPEC/document/core/binary/modules.rst"
NW_CHANGES = "WASM_SPEC/document/core/appendix/changes.rst"
NW_EXEC = "INTERPRETER/exec.npk"
NW_DECODE = "INTERPRETER/decode.npk"
NW_CHECK = "if (gi >= m.global_ty.count || m.global_mut[gi] != 0i64) { fail BadWasm; }"
NW_1424 = ("   Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that "
           "contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals. "
           "Constant expressions occurring in :ref:`tables <syntax-table>` may only have ${:GLOBAL.GET} instructions "
           "that refer to *imported* globals.")
NW_Q1424A = ("Currently, constant expressions occurring in :ref:`globals <syntax-global>` are further constrained in that "
             "contained ${:GLOBAL.GET} instructions are only allowed to refer to *imported* or *previously defined* globals.")
NW_Q1424B = ("Constant expressions occurring in :ref:`tables <syntax-table>` may only have ${:GLOBAL.GET} instructions "
             "that refer to *imported* globals.")
NW_Q292 = ("Globals, however, are not recursive but evaluated sequentially, such that each :ref:`constant expressions "
           "<valid-constant>` only has access to imported or previously defined globals.")
NW_Q400 = "Furthermore, it must be present if any :ref:`data index <syntax-dataidx>` occurs in the code section."
NW_Q92 = "Added |FUNCREF| and |EXTERNREF| as new value types and respective instructions. [#proposal-reftype]_"
NW_WHAT_L1_1 = ("check_const validates a global/table initialiser's global.get against the whole module - it only bounds the "
                "index and refuses a mutable global - so a --post module like (global i32 (global.get 1)) (global i32 "
                "(i32.const 0)) passes validation although the reference is neither imported nor previously defined; it is "
                "refused only later, at instantiation, by eval_const's bounds test.")
NW_WHAT_L1_2 = ("array.new_data and array.init_data (gc_step, sub 9/18) only check the data index against the data section; "
                "a module that uses one with no data count section is accepted, although a data index occurs in the code "
                "section and the data count section is then required - the memory.init and data.drop paths do refuse it "
                "(m.data_count < 0).")
NW_WHAT_H1_1 = ("Under --wasm1 only externref is refused, so a module declaring a funcref parameter, local or global (e.g. "
                "(func (param funcref))) is accepted, though Wasm 1.0 has only i32/i64/f32/f64 value types and funcref "
                "exists solely as the table element type there; the 2.0 reference-types proposal is what added it as a value type.")
NW_WHAT_H1_2 = ("A global's initialiser expression is validated by check_const, which accepts a global.get of ANY immutable "
                "global index, so a module like (global i32 (global.get 1)) (global i32 (i32.const 5)) passes validation even "
                "though global 1 is not imported or previously defined; it is refused only later, when instantiation evaluates it.")
NW_WHAT_A23 = ("check_const admits a global.get of any immutable global by index, so under --post a table initialiser (or an "
               "element expression item) like `(table 1 funcref (global.get 0))` naming a DEFINED global passes validation "
               "and the module runs, where the spec allows only imported globals in a table's constant expression (and only "
               "imported or previously defined ones in a global's, which this also fails to order).")


def nitwasm_fixture() -> tuple[dict[str, Any], dict[str, list[dict[str, Any]]]]:
    corpus = build_corpus([
        ("WASM_SPEC", "authority", {NW_INSTR: {1424: NW_1424}, NW_MODS: {292: "   " + NW_Q292},
                                    NW_BMODS: {400: NW_Q400}, NW_CHANGES: {92: "* " + NW_Q92}},
         {NW_INSTR: 1500, NW_MODS: 400, NW_BMODS: 420, NW_CHANGES: 120}),
        ("INTERPRETER", "target", {NW_EXEC: {6297: "            " + NW_CHECK,
                                             3209: "        if (field >= m.data_n.count) { fail BadWasm; }"},
                                   NW_DECODE: {421: "    if (mvp != 0i64 && b == 111u8) { fail BadWasm; }"}},
         {NW_EXEC: 6400, NW_DECODE: 500}),
    ], title="nitwasm A23 replay (synthetic corpus, real quotes and lines)")
    runs = {
        "low1": [v1_row(1, NW_EXEC, 6297, NW_CHECK, NW_INSTR, 1424, NW_Q1424A, NW_WHAT_L1_1),
                 v1_row(2, NW_EXEC, 3209, "if (field >= m.data_n.count) { fail BadWasm; }", NW_BMODS, 400, NW_Q400, NW_WHAT_L1_2)],
        "high1": [v1_row(1, NW_DECODE, 421, "if (mvp != 0i64 && b == 111u8) { fail BadWasm; }", NW_CHANGES, 92, NW_Q92, NW_WHAT_H1_1),
                  v1_row(2, NW_EXEC, 6297, NW_CHECK, NW_MODS, 292, NW_Q292, NW_WHAT_H1_2)],
        "low2": [v1_row(1, NW_EXEC, 6297, NW_CHECK, NW_INSTR, 1424, NW_Q1424B, NW_WHAT_A23)],
    }
    return corpus, runs


NW_TRUTH = [[("high1", 1)], [("high1", 2), ("low1", 1)], [("low1", 2)], [("low2", 1)]]


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestBug01NitwasmA23(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t0002-nw-")
        self.addCleanup(shutil.rmtree, self.tmp)
        corpus, runs = nitwasm_fixture()
        self.dirs = {k: write_run(os.path.join(self.tmp, k), corpus, v) for k, v in runs.items()}

    def test_the_trap_exists(self):
        """A23 (low2 #1) joins low1 #1 on its own (same authority line 1424), and low1 #1 joins high1 #2
        on text similarity, but high1 #2 and A23 do not join: any linkage short of complete loses A23."""
        def up(run, i):
            return _jload(os.path.join(self.dirs[run], "findings.json"))[i]
        l1, h2, a23 = up("low1", 0), up("high1", 1), up("low2", 0)
        t = {k: E._claim_text(v) for k, v in (("l1", l1), ("h2", h2), ("a23", a23))}
        self.assertTrue(E._pair_joins(l1, a23, t["l1"], t["a23"])[0])
        self.assertTrue(E._pair_joins(l1, h2, t["l1"], t["h2"])[0])
        self.assertFalse(E._pair_joins(h2, a23, t["h2"], t["a23"])[0])

    def test_a23_survives_in_every_run_order(self):
        for k, order in enumerate(itertools.permutations(("low1", "high1", "low2"))):
            out = os.path.join(self.tmp, f"m{k}")
            merge(out, [self.dirs[o] for o in order])
            self.assertEqual(grouping(out), NW_TRUTH, order)
            rep = _read(os.path.join(out, "report.md"))
            self.assertIn("table initialiser (or an element expression item)", rep)
            self.assertIn("4 distinct findings", rep)


@unittest.skipUnless(os.environ.get("DRIFTREAD_NITWASM_CORPUS") and os.environ.get("DRIFTREAD_NITWASM_RESULTS"),
                     "set DRIFTREAD_NITWASM_CORPUS and DRIFTREAD_NITWASM_RESULTS to replay the real nitwasm runs")
class TestNitwasmRealCorpus(unittest.TestCase):
    def test_real_corpus_replay(self):
        res = os.environ["DRIFTREAD_NITWASM_RESULTS"]
        with tempfile.TemporaryDirectory(prefix="t0002-real-") as tmp:
            dirs = {}
            for k in ("low1", "high1", "low2"):
                d = os.path.join(tmp, k)
                os.makedirs(d)
                src = os.path.join(res, f"nitwasm-2026-12-15-{k}")
                for f in ("manifest.json", "findings.json"):
                    shutil.copy(os.path.join(src, f), d)
                shutil.copytree(os.path.join(src, "out"), os.path.join(d, "out"))
                shutil.copy(os.environ["DRIFTREAD_NITWASM_CORPUS"], os.path.join(d, "corpus.md"))
                dirs[k] = d
            for k, order in enumerate(itertools.permutations(("low1", "high1", "low2"))):
                out = os.path.join(tmp, f"m{k}")
                merge(out, [dirs[o] for o in order])
                self.assertEqual(grouping(out), NW_TRUTH, order)


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestBug09MergedDirectory(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t0002-09-")
        self.addCleanup(shutil.rmtree, self.tmp)

    META = {"model": "subq-savant-1.4", "effort": "low", "max_tokens": None,
            "usage": {"prompt_tokens": 1000, "completion_tokens": 200, "total_tokens": 1200,
                      "prompt_tokens_details": {"cached_tokens": 0}},
            "seconds": 12.5, "finish_reason": "stop", "done_seen": True, "events": 10, "error": None}

    def test_report_banner_title_commits_telemetry_and_copies(self):
        c = small_corpus(plants=2, title="Planted corpus title", commits={"SPEC": "a" * 40, "IMPL": "b" * 40})
        key = [{"file": TGT, "line": T_LINE, "planted": "global_mut", "true": "x", "note": ""}]
        meta = dict(self.META, corpus_sha256=c["manifest"]["corpus_sha256"])
        r1 = write_run(os.path.join(self.tmp, "r1"), c, [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)],
                       key=key, meta=meta)
        r2 = write_run(os.path.join(self.tmp, "r2"), c, [], key=key)     # no telemetry recorded
        out = os.path.join(self.tmp, "m")
        summary = merge(out, [r1, r2])
        rep = _read(os.path.join(out, "report.md"))
        self.assertTrue(rep.startswith("> **WARNING: this corpus contains 2 PLANTED faults.**"), rep[:200])
        self.assertIn("Planted corpus title", rep)
        self.assertIn("a" * 40, rep)
        self.assertIn("b" * 40, rep)
        self.assertIn("| r1 | subq-savant-1.4 | low | 1,000 | 0 | 200 | 12.5 |", rep)
        self.assertIn("| r2 | unrecorded |", rep)
        self.assertIn("1,000 (1 of 2 runs)", rep)
        self.assertEqual(summary["telemetry"]["prompt_tokens"], 1000)
        man = _jload(os.path.join(out, "manifest.json"))
        self.assertEqual(man["corpus_sha256"], c["manifest"]["corpus_sha256"])
        self.assertEqual(man.get("schema_version"), 2)
        self.assertEqual(_jload(os.path.join(out, "key.json")), key)

    def test_no_banner_without_plants(self):
        c = small_corpus()
        r1 = write_run(os.path.join(self.tmp, "r1"), c, [])
        out = os.path.join(self.tmp, "m")
        merge(out, [r1])
        rep = _read(os.path.join(out, "report.md"))
        self.assertNotIn("PLANTED", rep)
        self.assertTrue(rep.startswith("# driftread: 1 run merged"))
        self.assertFalse(os.path.exists(os.path.join(out, "key.json")))

    def test_meta_from_another_corpus_is_refused(self):
        c = small_corpus()
        r1 = write_run(os.path.join(self.tmp, "r1"), c, [], meta=dict(self.META, corpus_sha256="f" * 64))
        with self.assertRaises(SystemExit):
            merge(os.path.join(self.tmp, "m"), [r1])

    def test_differing_keys_are_refused(self):
        c = small_corpus(plants=1)
        r1 = write_run(os.path.join(self.tmp, "r1"), c, [], key=[{"file": TGT, "line": 1, "planted": "a", "true": "b", "note": ""}])
        r2 = write_run(os.path.join(self.tmp, "r2"), c, [], key=[{"file": TGT, "line": 2, "planted": "a", "true": "b", "note": ""}])
        with self.assertRaises(SystemExit):
            merge(os.path.join(self.tmp, "m"), [r1, r2])


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestBug14ScoreAndDirs(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t0002-14-")
        self.addCleanup(shutil.rmtree, self.tmp)
        self.key = [{"file": TGT, "line": T_LINE, "planted": "m.global_mut[gi] != 0i64", "true": "x", "note": "plant 1"}]

    def scored(self, rows: list[dict[str, Any]], key: Any = None) -> tuple[dict[str, Any], str]:
        d = os.path.join(self.tmp, "s")
        os.makedirs(d, exist_ok=True)
        _jdump(os.path.join(d, "findings.json"), rows)
        _jdump(os.path.join(d, "key.json"), self.key if key is None else key)
        return score(d), d

    def test_cited_finding_wins_over_uncited(self):
        rows = [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD, cited=False, acheck="not found"),
                v1_row(2, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)]
        res, d = self.scored(rows)
        self.assertEqual(res["detail"][0]["finding"], 2)
        self.assertEqual((res["found"], res["found_cited"], res["found_failed"]), (1, 1, 0))
        self.assertEqual(res["other_findings"], [1])
        self.assertEqual(_jload(os.path.join(d, "score.json")), res)
        self.assertEqual(res["recall"], 1.0)

    def test_relocated_wins_over_failed_and_cited_over_nearer_line(self):
        rel = dict(v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD), verdict="relocated")
        fail = v1_row(2, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD, cited=False, acheck="not found")
        res, _ = self.scored([fail, rel])
        self.assertEqual((res["detail"][0]["finding"], res["detail"][0]["verdict"]), (1, "relocated"))
        far_cited = v1_row(3, TGT, T_LINE + 2, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)
        near_failed = v1_row(4, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD, cited=False, acheck="not found")
        res, _ = self.scored([near_failed, far_cited])
        self.assertEqual(res["detail"][0]["finding"], 3)

    def test_one_finding_counts_for_one_plant(self):
        key = self.key + [dict(self.key[0], note="plant 2")]
        res, _ = self.scored([v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)], key=key)
        self.assertEqual((res["plants"], res["found"]), (2, 1))

    def test_empty_key_scores_zero_of_zero(self):
        res, d = self.scored([v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)], key=[])
        self.assertEqual((res["plants"], res["found"], res["recall"]), (0, 0, None))
        self.assertTrue(os.path.exists(os.path.join(d, "score.json")))

    def test_missing_inputs_exit_1(self):
        d = os.path.join(self.tmp, "empty")
        os.makedirs(d)
        with self.assertRaises(SystemExit) as cm:
            score(d)
        self.assertTrue(str(cm.exception.code).startswith("driftread:"))
        _jdump(os.path.join(d, "key.json"), [])
        with self.assertRaises(SystemExit):
            score(d)

    def test_score_on_merged_directory(self):
        c = small_corpus(plants=1)
        r1 = write_run(os.path.join(self.tmp, "r1"), c, [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)], key=self.key)
        r2 = write_run(os.path.join(self.tmp, "r2"), c, [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)], key=self.key)
        out = os.path.join(self.tmp, "m")
        merge(out, [r1, r2])
        res = score(out)
        self.assertEqual((res["found"], res["detail"][0]["runs"]), (1, ["r1", "r2"]))

    def test_overlaps_is_none_safe(self):
        self.assertFalse(E._overlaps(None, "abc"))
        self.assertFalse(E._overlaps("abc", None))
        self.assertTrue(E._overlaps("xx global_mut[gi] yy", "global_mut[gi]"))

    def test_same_directory_given_twice_counts_once(self):
        c = small_corpus()
        r1 = write_run(os.path.join(self.tmp, "run1"), c, [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        link = os.path.join(self.tmp, "alias")
        os.symlink(r1, link)
        out = os.path.join(self.tmp, "m")
        summary = merge(out, [r1, os.path.join(self.tmp, ".", "run1") + os.sep, link])
        self.assertEqual(summary["runs"], ["run1"])
        g = _jload(os.path.join(out, "findings.json"))[0]
        self.assertEqual((g["runs"], len(g["members"])), (["run1"], 1))

    def test_basename_collisions_get_distinct_labels(self):
        c = small_corpus()
        row = [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)]
        a = write_run(os.path.join(self.tmp, "a", "run"), c, row)
        b = write_run(os.path.join(self.tmp, "b", "run"), c, row)
        out = os.path.join(self.tmp, "m")
        summary = merge(out, [a, b])
        self.assertEqual(summary["runs"], ["a/run", "b/run"])
        g = _jload(os.path.join(out, "findings.json"))[0]
        self.assertEqual(g["runs"], ["a/run", "b/run"])


@unittest.skipIf(E is None or FROZEN is None, "ensemble.py or the frozen test_regressions_v1.py not found")
class TestFrozenAcceptance(unittest.TestCase):
    """The frozen REG tests from inbox/T-0002/test_regressions_v1.py, pointed at this module."""

    def setUp(self):
        self._saved = FROZEN.DRIFTREAD
        FROZEN.DRIFTREAD = types.SimpleNamespace(merge=E.merge, score=E.score)
        self.addCleanup(setattr, FROZEN, "DRIFTREAD", self._saved)

    def _run_frozen(self, name: str) -> None:
        # Called directly: the frozen class is skipped at import time when no driftread.py sits beside
        # it (`DRIFTREAD is None`), which would hide the test instead of running it.
        case = FROZEN.TestDriftreadV2Regressions(name)
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            case.setUp()
            try:
                getattr(case, name)()
            finally:
                case.tearDown()
                case.doCleanups()

    def test_REG01(self):
        self._run_frozen("test_reg01_merge_preserves_distinct_bugs_on_same_target_line")

    def test_REG13(self):
        self._run_frozen("test_reg13_merged_report_preserves_planted_fault_warning_banner")

    def test_REG18(self):
        names = [n for n in dir(FROZEN.TestDriftreadV2Regressions) if n.startswith("test_reg18")]
        if not names:
            self.skipTest("REG-18 is named in the task but defined nowhere in the frozen package (QUESTIONS.md Q1)")
        for n in names:
            self._run_frozen(n)


@unittest.skipIf(E is None or C is None, "ensemble.py or contracts.py not found")
class TestMergeHtmlReport(unittest.TestCase):
    """merge writes OUT/report.html by default and honours no_html (01 section 7).

    Regression for Carbon's P3 HIGH: merge never called the HTML renderer and
    never read the --no-html flag the merge parser defines, so report.html
    was missing from every merged directory. These tests load ensemble by
    path, like the rest of this file, so they also cover the by-path render
    loading merge uses in this layout.
    """

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="t-merge-html-")
        self.addCleanup(shutil.rmtree, self.tmp)

    def _two_runs(self) -> list[str]:
        c = small_corpus()
        r1 = write_run(os.path.join(self.tmp, "r1"), c,
                       [v1_row(1, TGT, T_LINE, T_QUOTE, SPEC_A, 10, A_GLOBALS, FWD)])
        r2 = write_run(os.path.join(self.tmp, "r2"), c, [])
        return [r1, r2]

    def test_merge_writes_report_html_by_default(self):
        out = os.path.join(self.tmp, "m")
        merge(out, self._two_runs())
        html_path = os.path.join(out, "report.html")
        self.assertTrue(os.path.exists(html_path))
        self.assertIn("<!DOCTYPE html>", _read(html_path))

    def test_merge_no_html_writes_no_report_html(self):
        out = os.path.join(self.tmp, "m")
        _quiet(E.merge, types.SimpleNamespace(out=out, dirs=self._two_runs(), no_html=True))
        self.assertTrue(os.path.exists(os.path.join(out, "report.md")))
        self.assertFalse(os.path.exists(os.path.join(out, "report.html")))


if __name__ == "__main__":
    unittest.main()
