#!/usr/bin/env python3
"""bundle_singlefile.py - pack driftread.py and the driftlib package into one Python file.

    python3 scripts/bundle_singlefile.py                  # writes dist/driftread_singlefile.py
    python3 scripts/bundle_singlefile.py --smoke          # ... and runs its --help in isolation
    python3 scripts/bundle_singlefile.py --check          # exit 1 if the bundle on disk is missing or stale
    python3 scripts/bundle_singlefile.py --list           # show what would be bundled, write nothing

The output is one self-contained file that needs only a Python 3.11+ interpreter:

    python3 dist/driftread_singlefile.py --help

How the bundle is put together
    1. Every `*.py` file under `<root>/driftlib/` is read as text and stored in the bundle as a string
       literal, keyed by its dotted module name (`driftlib`, `driftlib.contracts`, ...).
    2. The bundle installs one import finder at the front of `sys.meta_path`. It answers imports of exactly
       those names from the stored sources, so `import driftlib.render` and `from .contracts import X` work
       as they do from a checkout, and a `driftlib` folder that happens to sit next to the bundle is ignored.
    3. The source of `<root>/driftread.py` is then executed in the bundle's own namespace. Run as a script,
       its `if __name__ == "__main__"` block fires; imported as a module, the bundle exposes `main()` and
       `build_parser()` exactly as `driftread.py` does.

What the bundler refuses to write
    - a bundle whose modules import (with an `import` statement) anything that is neither in the standard
      library nor in the bundle;
    - a module file that sits in a folder without `__init__.py`;
    - a source file that does not compile.

The output is deterministic: no timestamps, modules in sorted order. The same sources always give the same
bytes, and the header lists the SHA-256 of every source file, so `--check` can tell a stale bundle from a
current one.

Limits: only `*.py` files are bundled. A module that opens data files next to itself through `__file__`
will not find them inside a bundle (bundled modules have no `__file__`); the bundler prints a note when a
module mentions `__file__` or when it skips a non-Python file under the package.

Stdlib only.
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import os
import subprocess
import sys
import tempfile
import tokenize

ENTRY_NAME = "driftread.py"
PACKAGE_NAME = "driftlib"
DEFAULT_OUT = os.path.join("dist", "driftread_singlefile.py")
ORIGIN_PREFIX = "<driftread-bundle>"

# The import machinery of the bundle. It is written into the output file verbatim, between the stored
# sources and the entry script. Names start with `_bundle` so they cannot collide with the entry script.
RUNTIME = '''\
import importlib.abc as _bundle_abc
import importlib.machinery as _bundle_machinery
import linecache as _bundle_linecache
import sys as _bundle_sys


class _BundleImporter(_bundle_abc.MetaPathFinder, _bundle_abc.InspectLoader):
    """Serves the modules stored in _BUNDLE_MODULES; every other import falls through to the next finder."""

    def find_spec(self, fullname, path=None, target=None):
        entry = _BUNDLE_MODULES.get(fullname)
        if entry is None:
            return None
        return _bundle_machinery.ModuleSpec(fullname, self, origin=_BUNDLE_ORIGIN + "/" + entry[1], is_package=entry[0])

    def is_package(self, fullname):
        return self._entry(fullname)[0]

    def get_source(self, fullname):
        return self._entry(fullname)[2]

    def get_code(self, fullname):
        entry = self._entry(fullname)
        return compile(entry[2], _BUNDLE_ORIGIN + "/" + entry[1], "exec", dont_inherit=True)

    def create_module(self, spec):
        return None

    def exec_module(self, module):
        exec(self.get_code(module.__spec__.name), module.__dict__)

    @staticmethod
    def _entry(fullname):
        try:
            return _BUNDLE_MODULES[fullname]
        except KeyError:
            raise ImportError("not a bundled module: " + fullname, name=fullname) from None


if not any(type(finder).__name__ == "_BundleImporter" and getattr(finder, "bundle_id", None) == _BUNDLE_ID
           for finder in _bundle_sys.meta_path):
    _bundle_importer = _BundleImporter()
    _bundle_importer.bundle_id = _BUNDLE_ID
    _bundle_sys.meta_path.insert(0, _bundle_importer)

# Tracebacks through the entry script should show its own lines, not lines of this file.
_bundle_linecache.cache[_BUNDLE_ORIGIN + "/" + _BUNDLE_ENTRY[0]] = (
    len(_BUNDLE_ENTRY[1]), None, _BUNDLE_ENTRY[1].splitlines(True), _BUNDLE_ORIGIN + "/" + _BUNDLE_ENTRY[0])
exec(compile(_BUNDLE_ENTRY[1], _BUNDLE_ORIGIN + "/" + _BUNDLE_ENTRY[0], "exec", dont_inherit=True), globals())
'''


class BundleError(Exception):
    """The tree cannot be bundled; the message says which file and why."""


def read_source(path: str) -> str:
    """Read a Python source file the way the interpreter would (BOM and coding cookie honoured)."""
    try:
        with tokenize.open(path) as handle:
            return handle.read()
    except (OSError, SyntaxError, UnicodeDecodeError) as exc:
        raise BundleError(f"cannot read {path}: {exc}") from exc


def discover(root: str) -> tuple[tuple[str, str], list[tuple[str, bool, str, str]], list[str]]:
    """Return the entry (relpath, source), the package modules (name, is_package, relpath, source), and notes."""
    entry_path = os.path.join(root, ENTRY_NAME)
    package_dir = os.path.join(root, PACKAGE_NAME)
    if not os.path.isfile(entry_path):
        raise BundleError(f"no {ENTRY_NAME} in {root}")
    if not os.path.isfile(os.path.join(package_dir, "__init__.py")):
        raise BundleError(f"no {PACKAGE_NAME}/__init__.py in {root}")

    modules: list[tuple[str, bool, str, str]] = []
    notes: list[str] = []
    for current, dirs, files in os.walk(package_dir):
        dirs[:] = sorted(d for d in dirs if d != "__pycache__" and not d.startswith("."))
        rel_dir = os.path.relpath(current, root).replace(os.sep, "/")
        python_files = sorted(f for f in files if f.endswith(".py"))
        for name in sorted(f for f in files if not f.endswith((".py", ".pyc")) and not f.startswith(".")):
            notes.append(f"note: {rel_dir}/{name} is not a Python file and is not in the bundle")
        if python_files and "__init__.py" not in python_files:
            raise BundleError(f"{rel_dir}/ holds Python files but no __init__.py, so it is not an importable package")
        for name in python_files:
            relpath = f"{rel_dir}/{name}"
            dotted = rel_dir.replace("/", ".")
            is_package = name == "__init__.py"
            module_name = dotted if is_package else f"{dotted}.{name[:-3]}"
            if not all(part.isidentifier() for part in module_name.split(".")):
                raise BundleError(f"{relpath} cannot be imported: {module_name!r} is not a valid module name")
            modules.append((module_name, is_package, relpath, read_source(os.path.join(root, relpath))))
    modules.sort()
    return (ENTRY_NAME, read_source(entry_path)), modules, notes


def imported_names(source: str, relpath: str, module_name: str | None, is_package: bool) -> list[tuple[str, int]]:
    """Absolute dotted names a source file imports, with line numbers. Relative imports are resolved."""
    try:
        tree = ast.parse(source, filename=relpath)
    except SyntaxError as exc:
        raise BundleError(f"{relpath} does not compile: {exc}") from exc
    found: list[tuple[str, int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend((alias.name, node.lineno) for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                found.append((node.module or "", node.lineno))
                continue
            if module_name is None:
                raise BundleError(f"{relpath}:{node.lineno}: the entry script cannot use a relative import")
            parts = module_name.split(".") if is_package else module_name.split(".")[:-1]
            if node.level - 1 > len(parts) - 1:
                raise BundleError(f"{relpath}:{node.lineno}: relative import reaches above the package")
            base = parts[: len(parts) - (node.level - 1)]
            found.append((".".join(base + ([node.module] if node.module else [])), node.lineno))
    return found


def check_imports(entry: tuple[str, str], modules: list[tuple[str, bool, str, str]]) -> list[str]:
    """Refuse imports that are neither standard library nor bundled; return notes about `__file__` use."""
    bundled = {name for name, _is_package, _relpath, _source in modules}
    notes: list[str] = []
    units = [(entry[0], entry[1], None, False)] + [(relpath, source, name, is_package) for name, is_package, relpath, source in modules]
    for relpath, source, module_name, is_package in units:
        for dotted, lineno in imported_names(source, relpath, module_name, is_package):
            top = dotted.split(".")[0]
            if top == "__future__" or top in sys.stdlib_module_names:
                continue
            if top == PACKAGE_NAME:
                if dotted in bundled:
                    continue
                raise BundleError(f"{relpath}:{lineno}: imports {dotted}, which is not a module under {PACKAGE_NAME}/")
            raise BundleError(
                f"{relpath}:{lineno}: imports {dotted}, which is neither in the standard library nor in {PACKAGE_NAME}/; "
                "the bundle must stay stdlib-only"
            )
        if "__file__" in source:
            notes.append(f"note: {relpath} mentions __file__; bundled modules have no __file__")
    return notes


def literal(source: str) -> str:
    """A parenthesised ASCII string literal, one source line per output line, that evaluates back to `source`."""
    lines = source.splitlines(keepends=True) or [""]
    return "(\n" + "".join(f"    {ascii(line)}\n" for line in lines) + ")"


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def render_bundle(entry: tuple[str, str], modules: list[tuple[str, bool, str, str]]) -> str:
    """The full text of the bundle file."""
    sources = [(entry[0], entry[1])] + [(relpath, source) for _name, _is_package, relpath, source in modules]
    width = max(len(relpath) for relpath, _source in sources)
    digest = hashlib.sha256()
    listing = []
    for relpath, source in sources:
        file_hash = sha256_text(source)
        digest.update(f"{relpath}\0{file_hash}\n".encode("utf-8"))
        listing.append(f"  {relpath.ljust(width)}  {file_hash}")
    bundle_id = digest.hexdigest()

    out = [
        "#!/usr/bin/env python3",
        '"""driftread - single-file bundle. GENERATED by scripts/bundle_singlefile.py; do not edit by hand.',
        "",
        "Run it like driftread.py:  python3 driftread_singlefile.py --help",
        "Needs only a Python 3.11+ interpreter. Regenerate it from a checkout when any source below changes.",
        "",
        "Sources (SHA-256 of each file's text, as read by the bundler):",
        *listing,
        "",
        f"Bundle id: {bundle_id}",
        '"""',
        "",
        f"_BUNDLE_ID = {bundle_id!r}",
        f"_BUNDLE_ORIGIN = {ORIGIN_PREFIX!r}",
        "",
        "# dotted module name -> (is_package, path in the checkout, source text)",
        "_BUNDLE_MODULES = {",
    ]
    for name, is_package, relpath, source in modules:
        out.append(f"    {name!r}: ({is_package!r}, {relpath!r}, {literal(source)}),")
    out.append("}")
    out.append("")
    out.append(f"_BUNDLE_ENTRY = ({entry[0]!r}, {literal(entry[1])})")
    out.append("")
    out.append(RUNTIME.rstrip("\n"))
    return "\n".join(out) + "\n"


def build(root: str) -> tuple[str, list[tuple[str, bool, str, str]], list[str]]:
    entry, modules, notes = discover(root)
    notes += check_imports(entry, modules)
    text = render_bundle(entry, modules)
    try:
        compile(text, "<bundle>", "exec", dont_inherit=True)
    except SyntaxError as exc:  # pragma: no cover - would be a bug in this script
        raise BundleError(f"internal error: the generated bundle does not compile: {exc}") from exc
    return text, modules, notes


def write_bundle(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)
    os.chmod(tmp, 0o755)
    os.replace(tmp, path)


def smoke(path: str) -> tuple[int, str]:
    """Run `<bundle> --help` with an isolated interpreter in an empty directory; return (exit code, output)."""
    with tempfile.TemporaryDirectory(prefix="driftread-bundle-smoke-") as cwd:
        done = subprocess.run(
            [sys.executable, "-I", "-B", "-Werror", os.path.abspath(path), "--help"],
            cwd=cwd, capture_output=True, text=True, timeout=120, check=False,
        )
    return done.returncode, done.stdout + done.stderr


def main(argv: list[str] | None = None) -> int:
    default_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    parser = argparse.ArgumentParser(
        prog="bundle_singlefile.py",
        description="Bundle driftread.py and the driftlib package into one stdlib-only Python file.",
    )
    parser.add_argument("--root", default=default_root, help="checkout that holds driftread.py and driftlib/ (default: the parent of scripts/)")
    parser.add_argument("--out", help=f"bundle file to write (default: <root>/{DEFAULT_OUT.replace(os.sep, '/')})")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="write nothing; exit 1 if the bundle at --out is missing or differs from a fresh one")
    mode.add_argument("--list", action="store_true", help="write nothing; print the files that would be bundled")
    parser.add_argument("--smoke", action="store_true", help="after writing, run the bundle's --help in an isolated interpreter and fail if it fails")
    args = parser.parse_args(argv)

    root = os.path.abspath(args.root)
    out_path = os.path.abspath(args.out) if args.out else os.path.join(root, DEFAULT_OUT)
    try:
        text, modules, notes = build(root)
    except BundleError as exc:
        print(f"bundle_singlefile: {exc}", file=sys.stderr)
        return 1
    for note in notes:
        print(note, file=sys.stderr)

    if args.list:
        print(ENTRY_NAME)
        for _name, _is_package, relpath, _source in modules:
            print(relpath)
        return 0
    if args.check:
        try:
            with open(out_path, encoding="utf-8", newline="") as handle:
                current = handle.read()
        except (OSError, UnicodeDecodeError):
            print(f"bundle_singlefile: {out_path} is missing or unreadable", file=sys.stderr)
            return 1
        if current != text:
            print(f"bundle_singlefile: {out_path} is stale; run this script again", file=sys.stderr)
            return 1
        print(f"{out_path}: up to date")
        return 0

    try:
        write_bundle(out_path, text)
    except OSError as exc:
        print(f"bundle_singlefile: cannot write {out_path}: {exc}", file=sys.stderr)
        return 1
    print(f"{out_path}: {len(modules) + 1} source files, {len(text.encode('utf-8')):,} bytes, sha256 {sha256_text(text)}")
    if args.smoke:
        code, output = smoke(out_path)
        if code != 0:
            print(f"bundle_singlefile: smoke run failed with exit code {code}:\n{output}", file=sys.stderr)
            return 1
        print("smoke run: --help exited 0")
    return 0


if __name__ == "__main__":
    sys.exit(main())
