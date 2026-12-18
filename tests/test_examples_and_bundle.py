"""Checks for Track E's packaging pieces: examples/self, the nitwasm lens presets and the single-file bundler.

Standard library only. Everything is checked against the frozen `driftlib.contracts` as far as it reaches.

What this file does NOT do: it never runs `driftread build`. `driftlib/corpus.py` (Track A) is not part of this
delivery, so `SelfCorpusTests` assembles a stand-in prefix in the frozen corpus layout and passes it through the
frozen manifest upgrader and validator. That proves the example's files and section roles satisfy the frozen
manifest contract. It does not prove that Track A's builder accepts `corpus.toml`.

Run from the repository root:

    python3 -Werror -B -m unittest tests.test_examples_and_bundle
"""
from __future__ import annotations

import dataclasses
import fnmatch
import hashlib
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from driftlib import contracts as C  # noqa: E402  (the path line above has to come first)

SELF_DIR = os.path.join(ROOT, "examples", "self")
SELF_CONFIG = os.path.join(SELF_DIR, "corpus.toml")
LENS_FILE = os.path.join(ROOT, "examples", "nitwasm-lenses.toml")
NITWASM_CONFIG = os.path.join(ROOT, "examples", "nitwasm", "corpus.toml")
BUNDLER = os.path.join(ROOT, "scripts", "bundle_singlefile.py")
ENTRY = os.path.join(ROOT, "driftread.py")

CONFIG_KEYS = {"title", "intro", "task", "max_findings", "section"}
SECTION_KEYS = {"name", "role", "describe", "dir", "include"}
NOT_CORPUS_DATA = {"corpus.toml", "README.md", "SHA256SUMS"}


def _load_toml(path: str) -> dict[str, Any]:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def _read_bytes(path: str) -> bytes:
    with open(path, "rb") as fh:
        return fh.read()


def _files_under(base: str) -> list[str]:
    """Relative paths with forward slashes, sorted, skipping folders whose name starts with a dot."""
    out: list[str] = []
    for folder, dirs, files in os.walk(base):
        dirs[:] = sorted(d for d in dirs if not d.startswith(".") and d != "__pycache__")
        for name in files:
            out.append(os.path.relpath(os.path.join(folder, name), base).replace(os.sep, "/"))
    return sorted(out)


def _section_files(config_dir: str, section: dict[str, Any]) -> list[str]:
    base = os.path.join(config_dir, section["dir"])
    return [rel for rel in _files_under(base) if any(fnmatch.fnmatch(rel, pat) for pat in section["include"])]


def _stand_in_corpus(config_path: str) -> tuple[str, str, dict[str, Any]]:
    """Prefix text, task text and a v1-shaped manifest for a config. A stand-in for Track A's builder."""
    cfg = _load_toml(config_path)
    config_dir = os.path.dirname(config_path)
    parts = [cfg["title"] + "\n\n"]
    sections: list[dict[str, Any]] = []
    for section in cfg["section"]:
        parts.append(f"##### {section['name']} #####\n\n")
        entries: list[dict[str, Any]] = []
        for rel in _section_files(config_dir, section):
            raw = _read_bytes(os.path.join(config_dir, section["dir"], rel))
            text = raw.decode("utf-8").replace("\r\n", "\n").replace("\r", "\n")
            lines = text.split("\n")
            if lines and lines[-1] == "":
                lines.pop()
            fid = f"{section['name']}/{rel}"
            parts.append(f"===== FILE: {fid} =====\n" + "".join(f"{n}: {line}\n" for n, line in enumerate(lines, 1)) + "\n")
            entries.append({"file": fid, "lines": len(lines), "sha256": hashlib.sha256(text.encode("utf-8")).hexdigest()})
        sections.append({
            "name": section["name"],
            "role": section["role"],
            "source": section["dir"],
            "commit": None,
            "files": entries,
            "skipped_binary": 0,
        })
    parts.append("##### END #####\n")
    task = cfg["intro"].strip() + "\n\n" + cfg["task"].strip() + "\n"
    return "".join(parts), task, {"title": cfg["title"], "plants": 0, "sections": sections}


def _run(args: list[str], *, cwd: str, isolated: bool = True) -> subprocess.CompletedProcess[str]:
    """Run Python with warnings as errors and no bytecode files.

    Isolated mode (-I) keeps the script's own folder and the environment off sys.path, so a bundle that still
    needed the source tree would fail. The unbundled CLI needs its folder on sys.path, so it runs with isolated=False.
    """
    flags = ["-I", "-B", "-Werror"] if isolated else ["-B", "-Werror"]
    return subprocess.run([sys.executable, *flags, *args], cwd=cwd, capture_output=True, text=True, timeout=120, check=False)


def _write(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as fh:
        fh.write(text)


class SelfCorpusTests(unittest.TestCase):
    """examples/self: the frozen v7 package arranged as a corpus."""

    def setUp(self) -> None:
        self.cfg = _load_toml(SELF_CONFIG)

    def test_config_uses_only_known_keys(self) -> None:
        self.assertLessEqual(set(self.cfg), CONFIG_KEYS)
        self.assertTrue(self.cfg["title"].strip())
        self.assertTrue(self.cfg["intro"].strip())
        self.assertTrue(self.cfg["task"].strip().startswith("TASK:"))
        self.assertTrue(C.is_strict_int(self.cfg["max_findings"]))
        self.assertGreaterEqual(self.cfg["max_findings"], 1)
        for section in self.cfg["section"]:
            self.assertEqual(set(section), SECTION_KEYS, section.get("name"))
            self.assertRegex(section["name"], r"^[A-Z][A-Z0-9_]*$")
            self.assertTrue(section["describe"].strip())

    def test_section_roles_satisfy_the_frozen_role_contract(self) -> None:
        names = [section["name"] for section in self.cfg["section"]]
        self.assertEqual(len(names), len(set(names)))
        roles = {section["name"]: section["role"] for section in self.cfg["section"]}
        C.validate_section_roles_map(roles)
        self.assertLessEqual(set(roles.values()), set(C.ROLES))
        self.assertIn("authority", roles.values())
        self.assertIn("target", roles.values())

    def test_every_section_matches_files_and_no_file_is_left_out_or_used_twice(self) -> None:
        seen: dict[str, str] = {}
        for section in self.cfg["section"]:
            self.assertFalse(os.path.isabs(section["dir"]))
            self.assertNotIn("..", section["dir"].replace("\\", "/").split("/"))
            base = os.path.join(SELF_DIR, section["dir"])
            self.assertTrue(os.path.isdir(base), base)
            matched = _section_files(SELF_DIR, section)
            self.assertTrue(matched, f"{section['name']} matches no file")
            for rel in matched:
                path = f"{section['dir']}/{rel}"
                self.assertNotIn(path, seen, f"{path} is in {seen.get(path)} and {section['name']}")
                seen[path] = section["name"]
        on_disk = {rel for rel in _files_under(SELF_DIR) if rel not in NOT_CORPUS_DATA}
        self.assertEqual(set(seen), on_disk)

    def test_checksum_list_covers_every_corpus_file_and_matches(self) -> None:
        listed: dict[str, str] = {}
        with open(os.path.join(SELF_DIR, "SHA256SUMS"), encoding="ascii") as fh:
            for line in fh:
                digest, _, rel = line.rstrip("\n").partition("  ")
                self.assertTrue(C.is_valid_nonplaceholder_sha256(digest), line)
                listed[rel] = digest
        on_disk = {rel for rel in _files_under(SELF_DIR) if rel not in NOT_CORPUS_DATA}
        self.assertEqual(set(listed), on_disk)
        for rel, digest in listed.items():
            self.assertEqual(hashlib.sha256(_read_bytes(os.path.join(SELF_DIR, *rel.split("/")))).hexdigest(), digest, rel)

    def test_no_copy_of_the_frozen_contracts_module_is_kept_here(self) -> None:
        live = hashlib.sha256(_read_bytes(os.path.join(ROOT, "driftlib", "contracts.py"))).hexdigest()
        for rel in _files_under(SELF_DIR):
            self.assertNotEqual(os.path.basename(rel), "contracts.py", rel)
            self.assertNotEqual(hashlib.sha256(_read_bytes(os.path.join(SELF_DIR, *rel.split("/")))).hexdigest(), live, rel)
        for section in self.cfg["section"]:
            self.assertFalse(any(fnmatch.fnmatch("contracts.py", pat) for pat in section["include"]), section["name"])

    def test_stand_in_corpus_passes_the_frozen_manifest_contract(self) -> None:
        prefix, task, legacy = _stand_in_corpus(SELF_CONFIG)
        manifest = C.upgrade_v1_manifest(legacy, prefix_text=prefix, task_text=task)
        C.validate_manifest_v2_invariants(manifest)
        self.assertEqual(manifest["schema_version"], 2)
        self.assertEqual(
            C.section_roles_from_manifest(manifest), {section["name"]: section["role"] for section in self.cfg["section"]}
        )
        indexed = C.index_corpus_file_lines(prefix)
        listed = [entry["file"] for section in manifest["sections"] for entry in section["files"]]
        self.assertEqual(sorted(indexed), sorted(listed))
        for section in manifest["sections"]:
            for entry in section["files"]:
                self.assertEqual(entry["lines"], len(indexed[entry["file"]]), entry["file"])
        self.assertLess(manifest["est_tokens"], C.SAVANT_WINDOW_TOKENS)
        self.assertGreaterEqual(manifest["max_concurrent_runs_5m_pool"], 1)


class LensPresetTests(unittest.TestCase):
    """examples/nitwasm-lenses.toml: every [[lens]] table is one frozen LensSpec."""

    def setUp(self) -> None:
        self.doc = _load_toml(LENS_FILE)

    def test_file_holds_only_lens_tables(self) -> None:
        self.assertEqual(list(self.doc), ["lens"])
        self.assertGreaterEqual(len(self.doc["lens"]), 4)

    def test_every_lens_builds_a_frozen_lens_spec(self) -> None:
        fields = {field.name for field in dataclasses.fields(C.LensSpec)}
        names: list[str] = []
        for entry in self.doc["lens"]:
            self.assertEqual(set(entry), fields, entry.get("name"))
            spec = C.LensSpec(**entry)
            self.assertRegex(spec.name, r"^[a-z][a-z0-9]*(-[a-z0-9]+)*$")
            self.assertIn(spec.effort, C.EFFORTS)
            self.assertTrue(C.is_strict_int(spec.max_findings))
            self.assertTrue(1 <= spec.max_findings <= 50, spec.name)
            self.assertTrue(spec.focus_prompt.startswith("LENS: "), spec.name)
            self.assertNotIn("\n", spec.focus_prompt.strip())
            self.assertTrue(spec.focus_prompt.isascii(), spec.name)
            names.append(spec.name)
        self.assertEqual(len(names), len(set(names)))

    def test_prompts_name_only_sections_and_files_of_the_nitwasm_corpus(self) -> None:
        if not os.path.isfile(NITWASM_CONFIG):
            self.skipTest("examples/nitwasm/corpus.toml is not in this tree")
        cfg = _load_toml(NITWASM_CONFIG)
        sections = {section["name"]: section for section in cfg["section"]}
        for entry in self.doc["lens"]:
            for word in re.findall(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b|\bINTERPRETER\b", entry["focus_prompt"]):
                self.assertIn(word, sections, f"{entry['name']} names {word}")
            for name, rel in re.findall(r"\b([A-Z][A-Z0-9_]+)/([A-Za-z0-9_./-]+[A-Za-z0-9_])", entry["focus_prompt"]):
                self.assertIn(name, sections, f"{entry['name']} names {name}/{rel}")
                listed = sections[name].get("paths") or sections[name].get("include") or []
                self.assertTrue(any(fnmatch.fnmatch(rel, pat) for pat in listed), f"{entry['name']} names {name}/{rel}")


@unittest.skipUnless(os.path.isfile(ENTRY), "driftread.py is not in this tree")
class BundleRealTreeTests(unittest.TestCase):
    """scripts/bundle_singlefile.py run on this checkout."""

    def test_bundle_builds_runs_and_is_reproducible(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            first = os.path.join(tmp, "a", "driftread_singlefile.py")
            second = os.path.join(tmp, "b", "driftread_singlefile.py")
            for out in (first, second):
                built = _run([BUNDLER, "--root", ROOT, "--out", out], cwd=tmp)
                self.assertEqual(built.returncode, 0, built.stderr)
            self.assertEqual(_read_bytes(first), _read_bytes(second))
            compile(_read_bytes(first), first, "exec")
            checked = _run([BUNDLER, "--root", ROOT, "--out", first, "--check"], cwd=tmp)
            self.assertEqual(checked.returncode, 0, checked.stderr)
            empty = os.path.join(tmp, "empty")
            os.makedirs(empty)
            bundled = _run([first, "--help"], cwd=empty)
            plain = _run([ENTRY, "--help"], cwd=empty, isolated=False)
            self.assertEqual(plain.returncode, 0, plain.stderr)
            self.assertEqual((bundled.returncode, bundled.stdout, bundled.stderr), (0, plain.stdout, ""))
            self.assertEqual(os.listdir(empty), [])

    def test_list_names_every_python_file_of_the_package(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            listed = _run([BUNDLER, "--root", ROOT, "--list"], cwd=tmp)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        expected = ["driftread.py"] + [
            "driftlib/" + rel for rel in _files_under(os.path.join(ROOT, "driftlib")) if rel.endswith(".py")
        ]
        self.assertEqual(sorted(listed.stdout.split()), sorted(expected))


class BundleSyntheticTreeTests(unittest.TestCase):
    """The bundler on small made-up trees, so the import machinery is exercised whatever the real CLI imports."""

    ENTRY_SOURCE = (
        "import sys\n"
        "from driftlib import alpha\n"
        "from driftlib.sub import beta\n"
        "\n"
        "def main(argv=None):\n"
        "    args = sys.argv[1:] if argv is None else argv\n"
        "    if args == ['boom']:\n"
        "        return alpha.boom()\n"
        "    print(alpha.describe(), beta.__name__, beta.__spec__.origin)\n"
        "    return 0\n"
        "\n"
        "if __name__ == '__main__':\n"
        "    sys.exit(main())\n"
    )
    FILES = {
        "driftlib/__init__.py": "__version__ = 'synthetic'\n",
        "driftlib/alpha.py": (
            "from . import __version__\n"
            "from .sub import beta\n"
            "from .sub.beta import GREETING\n"
            "\n"
            "def describe():\n"
            "    return f'{GREETING} {__version__} {beta.double(21)}'\n"
            "\n"
            "def boom():\n"
            "    raise RuntimeError('raised inside alpha')\n"
        ),
        "driftlib/sub/__init__.py": "",
        "driftlib/sub/beta.py": "GREETING = 'caf\\u00e9 \u00e9'\n\ndef double(n):\n    return n * 2\n",
    }

    def _tree(self, tmp: str, *, entry: str | None = None, extra: dict[str, str] | None = None) -> str:
        root = os.path.join(tmp, "tree")
        _write(os.path.join(root, "driftread.py"), self.ENTRY_SOURCE if entry is None else entry)
        for rel, text in {**self.FILES, **(extra or {})}.items():
            _write(os.path.join(root, *rel.split("/")), text)
        return root

    def test_bundled_modules_import_and_run_without_the_source_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            out = os.path.join(tmp, "out", "single.py")
            built = _run([BUNDLER, "--root", root, "--out", out], cwd=tmp)
            self.assertEqual(built.returncode, 0, built.stderr)
            empty = os.path.join(tmp, "empty")
            os.makedirs(empty)
            plain = _run([os.path.join(root, "driftread.py")], cwd=empty, isolated=False)
            self.assertEqual(plain.returncode, 0, plain.stderr)
            bundled = _run([out], cwd=empty)
            self.assertEqual(bundled.returncode, 0, bundled.stderr)
            self.assertEqual(bundled.stdout.split()[:4], plain.stdout.split()[:4])
            self.assertIn("caf\u00e9 \u00e9 synthetic 42 driftlib.sub.beta", bundled.stdout)
            self.assertIn("<driftread-bundle>/driftlib/sub/beta.py", bundled.stdout)
            self.assertTrue(_read_bytes(out).isascii())

    def test_traceback_from_a_bundled_module_shows_its_file_and_line(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            out = os.path.join(tmp, "single.py")
            self.assertEqual(_run([BUNDLER, "--root", root, "--out", out], cwd=tmp).returncode, 0)
            failed = _run([out, "boom"], cwd=tmp)
        self.assertNotEqual(failed.returncode, 0)
        self.assertIn("RuntimeError: raised inside alpha", failed.stderr)
        self.assertIn('File "<driftread-bundle>/driftlib/alpha.py", line 9, in boom', failed.stderr)
        # The source text under the frame is printed only when linecache can fetch the
        # bundled module's source through its loader: true on 3.13+, not on 3.11. The
        # frame's file and line (asserted above) are shown on every supported version.
        if sys.version_info >= (3, 13):
            self.assertIn("raise RuntimeError('raised inside alpha')", failed.stderr)

    def test_bundle_can_be_imported_and_called(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            out = os.path.join(tmp, "single_bundle.py")
            self.assertEqual(_run([BUNDLER, "--root", root, "--out", out], cwd=tmp).returncode, 0)
            code = "import sys; sys.path.insert(0, sys.argv[1]); import single_bundle; sys.exit(single_bundle.main([]))"
            called = _run(["-c", code, tmp], cwd=tmp)
        self.assertEqual(called.returncode, 0, called.stderr)
        self.assertIn("synthetic 42", called.stdout)

    def test_check_reports_a_stale_or_missing_bundle(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp)
            out = os.path.join(tmp, "single.py")
            missing = _run([BUNDLER, "--root", root, "--out", out, "--check"], cwd=tmp)
            self.assertEqual(missing.returncode, 1)
            self.assertFalse(os.path.exists(out))
            self.assertEqual(_run([BUNDLER, "--root", root, "--out", out], cwd=tmp).returncode, 0)
            self.assertEqual(_run([BUNDLER, "--root", root, "--out", out, "--check"], cwd=tmp).returncode, 0)
            _write(os.path.join(root, "driftlib", "sub", "beta.py"), "GREETING = 'changed'\n\ndef double(n):\n    return n + n\n")
            stale = _run([BUNDLER, "--root", root, "--out", out, "--check"], cwd=tmp)
            self.assertEqual(stale.returncode, 1)
            self.assertIn("stale", stale.stderr)

    def test_refuses_an_import_from_outside_the_standard_library(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, extra={"driftlib/gamma.py": "import requests\n"})
            out = os.path.join(tmp, "single.py")
            refused = _run([BUNDLER, "--root", root, "--out", out], cwd=tmp)
            self.assertEqual(refused.returncode, 1)
            self.assertIn("requests", refused.stderr)
            self.assertIn("driftlib/gamma.py", refused.stderr)
            self.assertFalse(os.path.exists(out))

    def test_refuses_an_import_of_a_package_module_that_does_not_exist(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, extra={"driftlib/gamma.py": "from driftlib import missing_module\nimport driftlib.nowhere\n"})
            out = os.path.join(tmp, "single.py")
            refused = _run([BUNDLER, "--root", root, "--out", out], cwd=tmp)
            self.assertEqual(refused.returncode, 1)
            self.assertIn("driftlib.nowhere", refused.stderr)
            self.assertFalse(os.path.exists(out))

    def test_refuses_a_source_file_that_does_not_compile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = self._tree(tmp, extra={"driftlib/gamma.py": "def broken(:\n"})
            out = os.path.join(tmp, "single.py")
            refused = _run([BUNDLER, "--root", root, "--out", out], cwd=tmp)
            self.assertEqual(refused.returncode, 1)
            self.assertIn("driftlib/gamma.py", refused.stderr)
            self.assertFalse(os.path.exists(out))


if __name__ == "__main__":
    unittest.main()
