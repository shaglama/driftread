"""Offline Track A regressions. Exercise the handlers with the frozen CLI parser."""

from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import driftread
from driftlib import contracts as c, corpus


CONFIG = """title = "λ demo"
intro = "Private introduction"
task = "Review α"
max_findings = 7

[[section]]
name = "SPEC"
role = "authority"
dir = "spec"

[[section]]
name = "DOC"
role = "target"
dir = "."
"""


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
         "-c", "commit.gpgsign=false", *args], capture_output=True, check=True,
        text=True, encoding="utf-8"
    ).stdout.strip()


class CorpusTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root / "config.toml"
        self.config.write_text(CONFIG, encoding="utf-8")
        (self.root / "spec").mkdir()
        (self.root / "spec/rule").write_bytes("λ rule\r\n\r\nend\r".encode())
        (self.root / "guide").write_bytes(b"one\ntwo\nthree\n")
        self.parser = driftread.build_parser()

    def handle(self, cmd, *args, status=0):
        ns = self.parser.parse_args([cmd, str(self.config), *map(str, args)])
        stdout, stderr = io.StringIO(), io.StringIO()
        with redirect_stdout(stdout), redirect_stderr(stderr):
            code = getattr(corpus, cmd)(ns)
        self.assertEqual(code, status, stderr.getvalue() + stdout.getvalue())
        if status:
            self.assertNotIn("Traceback", stderr.getvalue())
            self.assertTrue(stderr.getvalue())
            return stderr.getvalue()
        return stdout.getvalue()

    def build(self, out="run", *args):
        folder = self.root / out
        self.handle("build", "--out", folder, *args)
        manifest = json.loads((folder / "manifest.json").read_bytes())
        prefix = (folder / "corpus.prefix.md").read_bytes()
        task = (folder / "corpus.task.md").read_bytes()
        combined = (folder / "corpus.md").read_bytes()
        self.assertEqual(combined, prefix + b"\n" + task)
        for name, data in (("prefix", prefix), ("task", task), ("corpus", combined)):
            self.assertEqual(manifest[name + "_sha256"], hashlib.sha256(data).hexdigest())
        c.validate_manifest_v2_invariants(manifest)
        c.upgrade_v1_manifest(manifest, prefix_text=prefix.decode(), task_text=task.decode())
        return manifest, prefix.decode(), task.decode()

    def test_prior_and_active_run_guard(self):
        (self.root / "run1").mkdir()
        (self.root / "run1/extra").write_text("active run")
        first = self.build("run1")
        (self.root / "run1/out").mkdir()
        (self.root / "run1/out/answer.md").write_text("old answer")
        (self.root / "run1/report.md").write_text("old report")
        (self.root / "key.json").write_text("old key")
        (self.root / "alias").symlink_to(self.root / "run1/report.md")
        self.assertEqual(first, self.build("nested/run2"))
        self.assertEqual(first, self.build("run1"))
        self.assertEqual(list(c.index_corpus_file_lines(first[1])), ["SPEC/rule", "DOC/guide", "DOC/spec/rule"])
        self.config.write_text(CONFIG + 'paths = ["run1/out/answer.md", "guide"]\n')
        self.assertNotIn("old answer", self.build()[1])

    def test_legacy_and_archived_runs_but_keep_unrelated_manifest(self):
        for name, marker in (("v1", "corpus.md"), ("archived", "findings.json"),
                             ("app", "app.txt")):
            folder = self.root / name
            folder.mkdir()
            (folder / "manifest.json").write_text("{}")
            (folder / marker).write_text("data")
            (folder / "report.md").write_text(name)
        lines = c.index_corpus_file_lines(self.build()[1])
        self.assertIn("DOC/app/manifest.json", lines)
        self.assertIn("DOC/app/report.md", lines)
        self.assertFalse(any(f.startswith(("DOC/v1/", "DOC/archived/")) for f in lines))

    def test_default_output_and_reserved_files(self):
        (self.root / "corpus.prefix.md").write_text("never include")
        self.handle("build")
        out = self.root / "config-run"
        first = (out / "corpus.md").read_bytes()
        self.assertIn(b"===== FILE: DOC/guide =====", first)
        self.assertNotIn(b"never include", first)
        self.handle("build")
        self.assertEqual((out / "corpus.md").read_bytes(), first)
        (out / "key.json").symlink_to(self.root / "guide")
        self.assertIn("symlink", self.handle("build", status=1))
        self.assertEqual((self.root / "guide").read_bytes(), b"one\ntwo\nthree\n")

    def test_task_edit_and_cache_boundary(self):
        first, prefix, task = self.build()
        self.assertTrue(prefix.endswith("##### END #####\n"))
        for prompt in ("Private introduction", "TASK: Review α", "ANSWER FORMAT", "at most 7", '"findings"'):
            self.assertNotIn(prompt, prefix)
            self.assertIn(prompt, task)
        self.config.write_text(CONFIG.replace("Review α", "Review β"))
        second, prefix2, task2 = self.build("run2")
        self.assertEqual(prefix, prefix2)
        self.assertEqual(task.replace("Review α", "Review β"), task2)
        self.assertEqual({k for k in first if first[k] != second[k]}, {"task_sha256", "corpus_sha256"})
        self.config.write_text(CONFIG.replace("Private introduction", "Changed").replace("= 7", "= 10"))
        self.assertEqual(prefix, self.build("run3")[1])
        focused = corpus._task(corpus._config(self.config), c.LensSpec("lens", "Focus on λ"))
        self.assertIn("Focus on λ", focused)

    def test_breadcrumb_threshold_offsets_and_spans(self):
        for n in (300, 301, 501, 25214):
            (self.root / str(n)).write_bytes("é\n".encode() * n)
        manifest, prefix, _ = self.build()
        self.assertEqual(manifest["breadcrumb_interval"], 250)
        self.assertNotIn("CONT: DOC/300 ", prefix)
        self.assertIn("===== CONT: DOC/301 (lines 251..301 of 301) =====\n251: é", prefix)
        self.assertIn("===== CONT: DOC/501 (lines 501..501 of 501) =====\n501: é", prefix)
        self.assertEqual(prefix.count("===== CONT: DOC/25214 "), 100)
        self.assertIn("===== CONT: DOC/25214 (lines 15001..15250 of 25214) =====\n15001: é", prefix)
        raw = prefix.encode()
        lines = c.index_corpus_file_lines(prefix)
        offsets = c.index_corpus_line_byte_offsets(prefix)
        self.assertEqual(lines["SPEC/rule"], ["λ rule", "", "end"])
        self.assertEqual(lines["DOC/25214"], ["é"] * 25214)
        self.assertTrue(raw[offsets["DOC/25214"][15244]:].startswith("15245: é\n".encode()))
        for sec in manifest["sections"]:
            for record in sec["files"]:
                start, end = record["prefix_byte_start"], record["prefix_byte_end"]
                self.assertTrue(raw[start:end].startswith(f"===== FILE: {record['file']} =====\n".encode()))
                self.assertTrue(raw[end:].startswith((b"===== FILE: ", b"##### ")))
        other, plain, _ = self.build("plain", "--no-breadcrumbs")
        self.assertEqual(other["breadcrumb_interval"], 0)
        self.assertNotIn("===== CONT:", plain)
        self.assertEqual(lines, c.index_corpus_file_lines(plain))

    def test_directory_filters_posix_dedupe_binary(self):
        docs = self.root / "docs"
        docs.mkdir()
        for path in ("a.md", "keep.md", "skip.md", "wrong.ext"):
            (docs / path).write_text(path)
        (docs / "empty.md").touch()
        (docs / "bad.md").write_bytes(b"\xff")
        (docs / "binary.md").write_bytes(b"a\0b")
        self.config.write_text(CONFIG + r'''
paths = ["docs", "docs/a.md", "docs", "docs\\keep.md"]
include = ["*.md"]
exclude = ["docs/sk*.md"]
''')
        manifest, prefix, _ = self.build()
        target = manifest["sections"][1]
        self.assertEqual(target["skipped_binary"], 2)
        self.assertEqual([f["file"] for f in target["files"]],
                         ["DOC/docs/a.md", "DOC/docs/empty.md", "DOC/docs/keep.md"])
        self.assertEqual(c.index_corpus_file_lines(prefix)["DOC/docs/empty.md"], [])
        self.config.write_text(CONFIG + 'paths = ["docs\\\\keep.md"]')
        self.assertIn("DOC/docs/keep.md", self.build()[1])

    def test_invalid_configs_fail_before_writing(self):
        for old, new in (("authority", "reference"), ("target", "reference"), ("target", "typo"),
                         ("DOC", "SPEC"), ("DOC", "X/Y"), ("DOC", "END"), ("DOC", "  "),
                         ("= 7", "= true"), ("= 7", "= 0"), ('dir = "."', 'git = "repo"'),
                         ('dir = "."', 'dir = "missing"'), ('dir = "."', 'paths = []')):
            with self.subTest(new=new):
                self.config.write_text(CONFIG.replace(old, new))
                self.handle("build", status=1)
        for bad in ('git = "also"', 'paths = ["../file"]', 'paths = ["/file"]',
                    'include = "*.md"', 'exclude = [1]', 'commit = "no"', 'describe = 1'):
            with self.subTest(bad=bad):
                self.config.write_text(CONFIG + bad)
                self.handle("build", status=1)
        self.assertFalse((self.root / "config-run").exists())

    def test_planted_lines_key_isolation_and_empty_rebuild(self):
        plants = self.root / "plants.toml"
        plants.write_text('''[[plant]]
file = "DOC/guide"
find = "three"
replace = "changed"
note = "private answer"
[[plant]]
file = "DOC/guide"
find = "one"
replace = "first\\nextra"
''')
        manifest, prefix, _ = self.build("run", "--plants", plants)
        self.assertEqual(manifest["plants"], 2)
        self.assertNotIn("private answer", prefix)
        self.assertIn("4: changed\n", prefix)
        key = self.root / "run/key.json"
        self.assertEqual([p["line"] for p in json.loads(key.read_bytes())], [1, 4])
        self.assertEqual((self.root / "guide").read_text(), "one\ntwo\nthree\n")
        plants.write_text("")
        self.assertEqual(self.build("run", "--plants", plants)[0]["plants"], 0)
        self.assertFalse(key.exists())

    def test_plant_errors(self):
        path = self.root / "plants.toml"
        for fid, find in (("DOC/guide", "absent"), ("DOC/guide", "e"), ("SPEC/rule", "end"),
                          ("DOC/missing", "one"), ("DOC/guide", "")):
            path.write_text(f'[[plant]]\nfile="{fid}"\nfind="{find}"\nreplace="x"\n')
            self.handle("build", "--plants", path, status=1)
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            corpus._apply_plants("123", "T/f", [{"file": "T/f", "find": f, "replace": "x"}
                                                for f in ("12", "23")], [])

    def make_repo(self):
        repo = self.root / "upstream"
        repo.mkdir()
        git(repo, "init", "-q")
        docs = repo / "docs"
        docs.mkdir()
        (docs / "λ-calculus & quotes.md").write_bytes("pinned λ\n".encode())
        (docs / 'a "quote"\t.md').write_bytes(b"tab")
        (docs / "skip.md").write_bytes(b"excluded")
        (docs / "large.md").write_bytes(b"z" * 200_000)
        for i in range(25):
            (docs / f"{i}.md").write_bytes(b"same\n")
        git(repo, "add", ".")
        git(repo, "commit", "-qm", "first")
        pin = git(repo, "rev-parse", "HEAD")
        (docs / "λ-calculus & quotes.md").write_text("new version")
        git(repo, "commit", "-qam", "second")
        return repo, pin

    def git_config(self, repo, pin, url=None):
        source = f'git = "{repo}"\ncommit = "{pin}"'
        if url:
            source += f'\nurl = "{url}"'
        self.config.write_text(CONFIG.replace('dir = "."', source) +
                               'paths = ["docs", "docs/0.md"]\ninclude = ["*.md"]\n'
                               'exclude = ["docs/skip*"]\n')

    def test_git_batch_utf8_and_constant_process_count(self):
        repo, pin = self.make_repo()
        self.git_config(repo, pin)
        with patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen:
            manifest, prefix, _ = self.build()
        commands = [call.args[0] for call in popen.call_args_list]
        self.assertEqual(len(commands), 3)
        self.assertEqual(sum("ls-tree" in cmd and "-z" in cmd for cmd in commands), 1)
        self.assertEqual(sum(cmd[-2:] == ["cat-file", "--batch"] for cmd in commands), 1)
        lines = c.index_corpus_file_lines(prefix)
        self.assertEqual(lines["DOC/docs/λ-calculus & quotes.md"], ["pinned λ"])
        self.assertEqual(lines['DOC/docs/a "quote"\t.md'], ["tab"])
        self.assertEqual(lines["DOC/docs/large.md"], ["z" * 200_000])
        self.assertNotIn("DOC/docs/skip.md", lines)
        self.assertEqual(len(manifest["sections"][1]["files"]), 28)
        self.assertEqual(manifest["sections"][1]["commit"], pin)

    def test_missing_repo_url_and_failed_pin(self):
        self.git_config("missing", "deadbeef")
        self.assertIn("--fetch", self.handle("build", status=1))
        self.assertIn("url", self.handle("fetch", status=1))
        self.assertIn("url", self.handle("build", "--fetch", status=1))
        repo, _ = self.make_repo()
        self.git_config("missing", "a" * 40, repo.as_uri())
        self.assertIn("git fetch", self.handle("fetch", status=1))
        self.git_config("spec", "a" * 40, repo.as_uri())
        self.assertIn("non-empty", self.handle("fetch", "--force", status=1))
        self.assertFalse((self.root / "spec/.git").exists())

    def test_fetch_depth_one_reuse_force_and_dirty_tree(self):
        repo, pin = self.make_repo()
        self.git_config("copy", pin, repo.as_uri())
        self.handle("fetch")
        copy = self.root / "copy"
        self.assertEqual(git(copy, "rev-parse", "--is-shallow-repository"), "true")
        self.assertEqual(git(copy, "rev-parse", "FETCH_HEAD"), pin)
        (copy / "user-data").write_text("keep")
        with patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen:
            self.handle("fetch")
            self.assertFalse(any("fetch" in call.args[0] for call in popen.call_args_list))
            self.handle("fetch", "--force")
            self.assertEqual(sum("fetch" in call.args[0] for call in popen.call_args_list), 1)
        self.assertEqual((copy / "user-data").read_text(), "keep")
        self.assertIn("pinned λ", self.build()[1])

    def test_shared_clone_and_distinct_pins(self):
        repo, pin = self.make_repo()
        head = git(repo, "rev-parse", "HEAD")
        self.git_config("copy", pin, repo.as_uri())
        base = self.config.read_text()
        self.config.write_text(base.replace('dir = "spec"', f'git = "copy"\ncommit = "{pin}"\n'
                                            f'url = "{repo.as_uri()}"'))
        with patch.object(subprocess, "Popen", wraps=subprocess.Popen) as popen:
            self.handle("fetch", "--force")
            self.assertEqual(sum("fetch" in call.args[0] for call in popen.call_args_list), 1)
        self.config.write_text(self.config.read_text().replace(pin, head, 1))
        manifest, _, _ = self.build("run", "--fetch")
        self.assertEqual([s["commit"] for s in manifest["sections"]], [head, pin])
        self.assertEqual(git(self.root / "copy", "rev-list", "--count", head), "1")

    def test_force_preserves_full_checkout_history_and_edits(self):
        repo, _ = self.make_repo()
        head = git(repo, "rev-parse", "HEAD")
        copy = self.root / "copy"
        git(self.root, "clone", "-q", repo.as_uri(), "copy")
        (copy / "docs/0.md").write_text("local edits")
        self.git_config("copy", head, repo.as_uri())
        self.handle("fetch", "--force")
        self.assertEqual(git(copy, "rev-list", "--count", "HEAD"), "2")
        self.assertEqual((copy / "docs/0.md").read_text(), "local edits")

    def test_build_fetch_tag_and_abbreviated_pins(self):
        repo, pin = self.make_repo()
        git(repo, "tag", "-a", "v2.5.2", "-m", "release", pin)
        head = git(repo, "rev-parse", "HEAD")
        for folder, ref, full in (("tag", "v2.5.2", pin), ("tip", head[:8], head),
                                  ("historical", pin[:7], pin)):
            with self.subTest(ref=ref):
                if folder == "historical":
                    git(repo, "tag", "-d", "v2.5.2")
                self.git_config(folder, ref, "upstream")
                result = self.build("run", "--fetch")[0]["sections"][1]
                self.assertEqual(result["commit"], full)
                self.assertEqual(git(self.root / folder, "rev-list", "--count", full), "1")


if __name__ == "__main__":
    unittest.main()
