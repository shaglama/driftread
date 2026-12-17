"""Build the two Savant messages and their manifest from pinned Git or local files."""

import fnmatch
import hashlib
import json
from pathlib import Path, PurePosixPath, PureWindowsPath
import re
import subprocess
import sys
import tempfile
import tomllib

from . import contracts as c


def _toml(path):
    with open(path, "rb") as stream:
        return tomllib.load(stream)


def _single_line(value):
    return (isinstance(value, str) and bool(value.strip()) and "\0" not in value
            and value.splitlines() == [value])


def _config(path):
    cfg = _toml(path)
    for field in ("title", "intro", "task"):
        if not isinstance(cfg.get(field, ""), str):
            raise ValueError(f"{field} must be a string")
    limit = cfg.get("max_findings", 30)
    if type(limit) is not int or limit < 1:
        raise ValueError("max_findings must be a positive integer")
    # Check roles, uniqueness and required sections before reading sources.
    c.section_roles_from_manifest({"sections": cfg.get("section")})
    for sec in cfg["section"]:
        name = sec["name"]
        if (not _single_line(name) or name != name.strip() or "\\" in name
                or name in (".", "..", "END")):
            raise ValueError(f"Invalid section name: {name!r}")
        if ("dir" in sec) == ("git" in sec):
            raise ValueError(f"{name}: specify exactly one of dir or git")
        if not isinstance(sec.get("describe", ""), str):
            raise ValueError(f"{name}: describe must be a string")
        for field in ("dir", "git", "url", "commit"):
            if field in sec and not _single_line(sec[field]):
                raise ValueError(f"{name}: invalid {field}")
        if "git" in sec:
            if "commit" not in sec or sec["commit"].startswith("-"):
                raise ValueError(f"{name}: git requires a commit")
        elif "commit" in sec:
            raise ValueError(f"{name}: commit requires git")
        for field in ("paths", "include", "exclude"):
            values = sec.get(field, [])
            if not isinstance(values, list) or not all(map(_single_line, values)):
                raise ValueError(f"{name}: {field} must be an array of non-empty strings")
            sec[field] = [v.replace("\\", "/") for v in values]
        for p in sec["paths"]:
            if PureWindowsPath(p).anchor or ".." in PurePosixPath(p).parts:
                raise ValueError(f"{name}: paths must be relative to the source: {p!r}")
        sec["paths"] = sorted({str(PurePosixPath(p)) for p in sec["paths"]})
    return cfg


def _source(config, sec):
    try:
        return (config.parent / Path(sec.get("git") or sec["dir"]).expanduser()).resolve()
    except RuntimeError as exc:
        raise ValueError(f"{sec['name']}: invalid source path: {exc}") from exc


def _git(repo, *args, optional=False):
    result = subprocess.run(["git", "-C", repo, "--no-optional-locks", *args],
                            capture_output=True)
    if result.returncode:
        if optional:
            return None
        detail = result.stderr.decode(errors="replace").strip()
        raise ValueError(f"git {args[0]} in {repo}: {detail}")
    return result.stdout


def _is_repo(repo):
    # A missing clone inside another checkout must never resolve to the parent.
    return (repo / ".git").exists() or ((repo / "HEAD").is_file() and (repo / "objects").is_dir())


def _resolve(repo, pin):
    if _is_repo(repo):
        raw = _git(repo, "rev-parse", "--verify", "--end-of-options", pin + "^{commit}",
                   optional=True)
        if raw:
            return raw.decode("ascii").strip()
    return None


def _expand_short_pin(repo, url, pin):
    """Git fetch needs a full object name. Try advertised refs, then default-branch history."""
    refs = _git(repo, "ls-remote", "--", url).splitlines()
    matches = {line.split()[0].decode("ascii") for line in refs
               if line.startswith(pin.lower().encode("ascii"))}
    if len(matches) == 1:
        return matches.pop()
    if not matches:
        # Older examples refer to non-tip commits. Keep the history search out of
        # the destination so the final repository still has depth one.
        with tempfile.TemporaryDirectory(dir=repo.parent) as tmp:
            scratch = Path(tmp)
            _git(scratch, "init", "--bare", "-q")
            depth, previous = 16, None
            while True:
                _git(scratch, "fetch", "--quiet", "--no-tags", f"--depth={depth}",
                     "--", url, "HEAD")
                full = _resolve(scratch, pin)
                if full:
                    return full
                boundary = scratch / "shallow"
                if not boundary.exists() or boundary.read_bytes() == previous:
                    break
                previous = boundary.read_bytes()
                depth *= 2
    raise ValueError(f"Cannot resolve abbreviated commit {pin!r}. Supply the full commit ID.")


def _fetch(config, sections, force=False):
    pins = {}
    for sec in sections:
        if "git" not in sec:
            continue
        if "url" not in sec:
            raise ValueError(f"{sec['name']}: fetch requires a url")
        repo = _source(config, sec)
        url = sec["url"]
        if ":" not in url or url.startswith((".", "/")):
            url = str((config.parent / url).resolve())
        key = (repo, sec["commit"])
        if pins.setdefault(key, url) != url:
            raise ValueError(f"Conflicting URLs for {repo} at {sec['commit']}")

    for (repo, pin), url in pins.items():
        if not force and _resolve(repo, pin):
            continue
        if not _is_repo(repo):
            repo.mkdir(parents=True, exist_ok=True)
            if any(repo.iterdir()):
                raise ValueError(f"Refusing to initialize non-empty directory {repo}")
            _git(repo, "init", "-q")
        if re.fullmatch(r"[0-9a-fA-F]{4,39}", pin):
            ref = _expand_short_pin(repo, url, pin)
        else:
            ref = pin
        # Tags (including annotated release tags) must remain resolvable by name.
        # Never reset an existing worktree, even when --force refreshes a pin.
        if not re.fullmatch(r"[0-9a-fA-F]{40}|[0-9a-fA-F]{64}", ref):
            tag = ref.removeprefix("refs/tags/")
            _git(repo, "check-ref-format", "refs/tags/" + tag)
            ref = f"refs/tags/{tag}:refs/tags/{tag}"
        flags = ["--force"] if force else []
        # Avoid grafting a shallow boundary into an existing full checkout.
        if (_git(repo, "rev-parse", "--is-shallow-repository").strip() == b"true"
                or not _git(repo, "for-each-ref", "--count=1")):
            flags.append("--depth=1")
        _git(repo, "fetch", "--no-tags", *flags, "--", url, ref)
        full = _resolve(repo, pin)
        if not full or full != _resolve(repo, "FETCH_HEAD"):
            raise ValueError(f"Fetched commit does not match {pin!r} in {repo}")
        # Keep non-tag objects reachable across subsequent fetches and gc.
        _git(repo, "update-ref", f"refs/driftread/{full}", full)
        print(f"{repo}: fetched {full}")


def fetch(args):
    """CLI handler for fetching every distinct Git pin in CONFIG."""
    try:
        config = Path(args.config).absolute()
        _fetch(config, _config(config)["section"], getattr(args, "force", False))
        return 0
    except (ValueError, OSError) as exc:
        print(f"driftread fetch: {exc}", file=sys.stderr)
        return 1


_RESERVED = {"key.json", "corpus.md", "corpus.prefix.md", "corpus.task.md"}


def _wanted(name, include, exclude):
    return (PurePosixPath(name).name not in _RESERVED
            and (not include or any(fnmatch.fnmatchcase(name, p) for p in include))
            and not any(fnmatch.fnmatchcase(name, p) for p in exclude))


def _files_from_git(repo, commit, paths, include, exclude=(), *, omit=()):
    repo = Path(repo).resolve()
    full = _resolve(repo, commit)
    if not full:
        raise ValueError(f"Missing Git repository or commit {commit!r} at {repo}. "
                         "Clone it or use driftread fetch CONFIG / build --fetch with a url.")
    tree = _git(repo, "--literal-pathspecs", "ls-tree", "-r", "-z", full, "--", *paths)
    blobs = {}
    for entry in tree.split(b"\0"):
        if not entry:
            continue
        meta, raw = entry.split(b"\t", 1)
        _, kind, oid = meta.split()
        if kind != b"blob":  # submodule
            continue
        name = raw.decode("utf-8")
        if _wanted(name, include, exclude) and repo / name not in omit:
            blobs[name] = oid

    files = []
    if blobs:
        # Send OIDs, never paths, on the line-oriented batch protocol. Drain each
        # response before the next request so neither pipe can fill and deadlock.
        with subprocess.Popen(["git", "-C", repo, "cat-file", "--batch"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as batch:
            for name, oid in sorted(blobs.items()):
                batch.stdin.write(oid + b"\n")
                batch.stdin.flush()
                header = batch.stdout.readline().split()
                if len(header) != 3 or header[:2] != [oid, b"blob"]:
                    raise ValueError(f"git cat-file failed for {name!r}")
                size = int(header[2])
                blob = batch.stdout.read(size)
                if len(blob) != size or batch.stdout.read(1) != b"\n":
                    raise ValueError(f"Truncated git cat-file response for {name!r}")
                files.append((name, blob))
        if batch.returncode:
            raise ValueError(f"git cat-file failed in {repo} (exit {batch.returncode})")
    return full, files


def _is_run(folder):
    if (folder / "corpus.prefix.md").is_file() and (folder / "corpus.task.md").is_file():
        return True
    if (folder / "findings.json").is_file() and (folder / "report.md").is_file():
        return True
    if (folder / "manifest.json").is_file():
        if any((folder / f).is_file() for f in ("corpus.md", "findings.json", "out/meta.json")):
            return True
        try:
            data = json.loads((folder / "manifest.json").read_bytes())
        except (ValueError, OSError):
            return False
        return isinstance(data, dict) and "corpus_sha256" in data and "sections" in data
    return False


def _files_from_dir(root, paths, include, exclude=(), *, omit=()):
    root = Path(root).resolve()
    if not root.is_dir():
        raise ValueError(f"Missing source directory {root}")
    # Visit each path once, even for overlapping roots. Prune from the top so
    # explicit paths such as old-run/out/answer.md cannot bypass a run guard.
    roots = {root / p for p in paths} or {root}
    files = []

    def visit(folder):
        if folder in omit or _is_run(folder):
            return
        whole = any(folder.is_relative_to(p) for p in roots)
        for path in folder.iterdir():
            if path in omit or path.is_symlink():
                continue
            if not whole and not any(p.is_relative_to(path) for p in roots):
                continue
            if path.is_dir():
                if not path.name.startswith(".") or not whole or path in roots:
                    visit(path)
            elif path.is_file():
                name = path.relative_to(root).as_posix()
                if _wanted(name, include, exclude):
                    files.append((name, path.read_bytes()))

    visit(root)
    return None, sorted(files)


def _plants(path):
    if not path:
        return []
    plants = _toml(path).get("plant", [])
    if not isinstance(plants, list):
        raise ValueError("Expected [[plant]] entries")
    for i, plant in enumerate(plants):
        if (not isinstance(plant, dict) or not _single_line(plant.get("file"))
                or not isinstance(plant.get("find"), str) or not plant["find"]
                or not isinstance(plant.get("replace"), str)
                or not isinstance(plant.get("note", ""), str)):
            raise ValueError(f"Invalid plant {i}: expected file, non-empty find and replace strings")
    return plants


def _apply_plants(text, fid, plants, key):
    """Locate against the original, but record line numbers in the planted copy."""
    spots = []
    for i, plant in enumerate(plants):
        if plant["file"] != fid:
            continue
        find = plant["find"]
        pos = text.find(find)
        if pos < 0 or text.find(find, pos + 1) >= 0:
            raise ValueError(f"plant {i}: 'find' must occur exactly once in {fid}")
        spots.append((pos, i, plant))
    cursor, line = 0, 1
    parts = []
    for pos, i, plant in sorted(spots):
        if pos < cursor:
            raise ValueError(f"Overlapping plants in {fid} at plant {i}")
        before = text[cursor:pos]
        line += before.count("\n")
        key.append({"file": fid, "line": line, "planted": plant["replace"],
                    "true": plant["find"], "note": plant.get("note", "")})
        parts.extend((before, plant["replace"]))
        line += plant["replace"].count("\n")
        cursor = pos + len(plant["find"])
    parts.append(text[cursor:])
    return "".join(parts), {i for _, i, _ in spots}


def _declarations(sections):
    roles = {
        "authority": "AUTHORITY: the final word",
        "reference": "REFERENCE: supporting evidence only. AUTHORITY wins on conflict",
        "target": "UNDER REVIEW",
    }
    lines = ["Each source line begins with its line number. The file sets are:"]
    for sec in sections:
        description = " ".join(sec.get("describe", "").strip().splitlines())
        lines.append(f"- {sec['name']} ({roles[sec['role']]}): {description}".rstrip())
    return "\n".join(lines) + "\n\n"


def _task(cfg, lens: c.LensSpec | None = None):
    task = cfg.get("task", "").strip() or (
        "Find every claim in the UNDER REVIEW files that the AUTHORITY contradicts "
        "or does not support. Ignore style, tone, omissions and behavior the AUTHORITY "
        "does not settle."
    )
    if not task.startswith("TASK:"):
        task = "TASK: " + task
    limit = cfg.get("max_findings", 30)
    parts = [cfg.get("intro", "").strip(), task]
    if lens:
        parts.append(lens.focus_prompt)
        limit = lens.max_findings
    parts.append(
        'ANSWER FORMAT: Return only a JSON object with a "findings" array, most serious first, '
        f'at most {limit} findings. Each finding must have exactly these fields:\n'
        '"target_file", "target_line" (integer), "target_quote" (exact text under review),\n'
        '"authority_file", "authority_line" (integer), "authority_quote" (exact authority text),\n'
        '"what" (one sentence explaining the contradiction), "confidence" ("high", "medium" or "low").\n'
        'Use file IDs exactly as printed in the FILE headers. Copy both quotes without line '
        'numbers. If there are no findings, return {"findings": []}.'
    )
    return "\n\n".join(part for part in parts if part) + "\n"


def _numbered(fid, lines, interval):
    yield f"===== FILE: {fid} =====\n"
    total = len(lines)
    for i, line in enumerate(lines, 1):
        if interval and total > c.BREADCRUMB_MIN_FILE_LINES and i > 1 and (i - 1) % interval == 0:
            end = min(i + interval - 1, total)
            yield f"===== CONT: {fid} (lines {i}..{end} of {total}) =====\n"
        yield f"{i}: {line}\n"
    yield "\n"


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _assemble(config, sections, omit, plants, interval):
    blocks = [_declarations(sections)]
    records, key, used = [], [], set()
    for sec in sections:
        src = _source(config, sec)
        selection = sec["paths"], sec["include"], sec["exclude"]
        if "git" in sec:
            commit, files = _files_from_git(src, sec["commit"], *selection, omit=omit)
        else:
            commit, files = _files_from_dir(src, *selection, omit=omit)
        record = {"name": sec["name"], "role": sec["role"],
                  "source": sec.get("url") or sec.get("git") or sec["dir"],
                  "commit": commit, "files": [], "skipped_binary": 0}
        if "url" in sec:
            record["url"] = sec["url"]
        records.append(record)
        blocks.append(f"##### {sec['name']} #####\n\n")
        for name, blob in files:
            if not _single_line(name) or "\\" in name:
                raise ValueError(f"Cannot represent path {name!r} in a POSIX file header")
            try:
                text = blob.decode("utf-8")
            except UnicodeDecodeError:
                record["skipped_binary"] += 1
                continue
            if "\0" in text:
                record["skipped_binary"] += 1
                continue
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            fid = f"{sec['name']}/{name}"
            if any(p["file"] == fid for p in plants):
                if sec["role"] != "target":
                    raise ValueError(f"Plant aims at {fid}, which is not in a target section")
                text, applied = _apply_plants(text, fid, plants, key)
                used.update(applied)
            lines = text.splitlines()
            blocks.append("".join(_numbered(fid, lines, interval)))
            record["files"].append({"file": fid, "repo_relpath": name, "lines": len(lines),
                                    "sha256": _sha(text.encode())})
    if len(used) != len(plants):
        raise ValueError(f"Plants missing from corpus: {sorted(set(range(len(plants))) - used)}")
    blocks.append("##### END #####\n")
    prefix = "".join(blocks)
    spans = c.index_corpus_file_byte_spans(prefix)
    for rec in records:
        for file in rec["files"]:
            file["prefix_byte_start"], file["prefix_byte_end"] = spans[file["file"]]
    return prefix.encode(), records, key


def _estimate(tokens):
    millions = tokens / 1_000_000
    msg = (f"Estimated input USD {millions * c.SAVANT_PRICE_IN_UNCACHED:.3f} uncached, "
           f"USD {millions * c.SAVANT_PRICE_IN_CACHED:.3f} cached. "
           f"Output USD {c.SAVANT_PRICE_OUT:.2f}/M tokens.")
    if tokens > c.SAVANT_WINDOW_TOKENS - c.SAVANT_SAFETY_OUTPUT_RESERVE:
        msg += (f"\nWARNING: Less than {c.SAVANT_SAFETY_OUTPUT_RESERVE:,} tokens left for "
                "reasoning and output. Trim the corpus.")
    elif tokens > 2_500_000:
        msg += f"\nSavant ends requests at {c.SAVANT_SERVER_WALL_CAP_SEC // 60} minutes."
    return msg


def _write_json(path, data):
    path.write_bytes((json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode())


def _build(args):
    config = Path(args.config).absolute()
    cfg = _config(config)
    sections = cfg["section"]
    out = Path(args.out or config.with_name(config.stem + "-run")).resolve()
    plant_path = Path(args.plants).resolve() if args.plants else None
    plants = _plants(plant_path)
    omit = {config.resolve(), out}
    if plant_path:
        omit.add(plant_path)
    if any(_source(config, sec) == out for sec in sections):
        raise ValueError("Output must be separate from the source root")
    if getattr(args, "fetch", False):
        _fetch(config, sections)
    interval = 0 if getattr(args, "no_breadcrumbs", False) else c.BREADCRUMB_INTERVAL_LINES
    prefix, records, key = _assemble(config, sections, omit, plants, interval)
    task = _task(cfg, getattr(args, "lens", None)).encode()
    corpus = prefix + b"\n" + task
    tokens = round(len(corpus) / c.BYTES_PER_SAVANT_TOKEN)
    manifest = {
        "schema_version": 2, "title": cfg.get("title", ""), "breadcrumb_interval": interval,
        "prefix_bytes": len(prefix), "prefix_sha256": _sha(prefix),
        "task_sha256": _sha(task), "corpus_bytes": len(corpus), "corpus_sha256": _sha(corpus),
        "est_tokens": tokens, "max_concurrent_runs_5m_pool": c.max_safe_concurrent_runs(tokens),
        "plants": len(key), "sections": records,
    }
    c.validate_manifest_v2_invariants(manifest)
    out.mkdir(parents=True, exist_ok=True)
    for name in _RESERVED | {"manifest.json"}:
        if (out / name).is_symlink():
            raise ValueError(f"Refusing to overwrite output symlink {out / name}")
    if not key and (out / "key.json").exists() and not _is_run(out):
        raise ValueError(f"Refusing to remove unrelated key.json from {out}")
    (out / "corpus.prefix.md").write_bytes(prefix)
    (out / "corpus.task.md").write_bytes(task)
    (out / "corpus.md").write_bytes(corpus)
    if key:
        _write_json(out / "key.json", key)
    else:
        (out / "key.json").unlink(missing_ok=True)
    _write_json(out / "manifest.json", manifest)
    count = sum(len(sec["files"]) for sec in records)
    print(f"{out}: {count} files, {len(corpus):,} bytes, about {tokens:,} tokens")
    if key:
        print(f"{len(key)} PLANTED faults. Use this corpus only for measuring recall.")
    print(_estimate(tokens))


def build(args):
    """CLI handler. All configuration, Git and plant errors exit with status 1."""
    try:
        _build(args)
        return 0
    except (ValueError, OSError) as exc:
        print(f"driftread build: {exc}", file=sys.stderr)
        return 1
