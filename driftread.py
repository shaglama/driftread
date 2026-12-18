#!/usr/bin/env python3
"""driftread v2 - CLI dispatch (P0-A skeleton, wired at P2 integration).

Thin entry point over the driftlib package. The subcommand surface, arguments
and exit-code matrix are frozen in
01-CONTRACTS-AND-WIRE-PROTOCOLS.md section 7 (Rev 7). Each handler dispatches
into the driftlib module that owns the subcommand; `sweep` and `triage` are
still not-implemented stubs (their Phase 1 tracks D2/D3 did not land). The v1
single-file tool remains available in git history at 87e88aa.

The names `merge`, `score`, `_parse`, `_File`, `_diagnose`, `_locate` and
`_as_int` are re-exported here because the frozen regression suite
(tests/test_regressions_v1.py) addresses the implementation through this
module, as it did the v1 single file.

Stdlib only.
"""

import argparse
import os
import sys
from pathlib import Path

# The driftlib package sits beside this file; make sure it is importable even
# when the interpreter is run isolated (`python3 -I`), which keeps the
# script's folder off sys.path.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from driftlib import client, corpus, ensemble, render, verify

# Re-exports for the frozen regression suite (see the module docstring).
merge = ensemble.merge
score = ensemble.score
_parse = verify._parse
_File = verify._File
_diagnose = client._diagnose
_locate = verify._locate
_as_int = verify._as_int


def _pending(name, owner):
    def run(_args):
        print(
            "driftread %s: not yet implemented (Phase 1: %s)" % (name, owner),
            file=sys.stderr,
        )
        return 1

    return run


def _score(args):
    ensemble.score(args)
    return 0


def _merge(args):
    ensemble.merge(args)
    return 0


def _html(args):
    return render.html_command(args.dir)


def _all(args):
    """Full pipeline: build -> run -> check -> score (01 section 7).

    The stages share the parsed namespace; `args.dir` is set to the build
    output directory for the run, check and score stages, and the first
    non-zero stage result ends the pipeline. The score stage runs only when
    the build wrote a key.json (a planted corpus): doc 01 section 7, the
    `all` row ("score iff key.json written") - BUG-14c, fix proposed in
    Team Duet's T-0002 report (QUESTIONS.md Q5) and applied here at P2.
    """
    config = Path(args.config).absolute()
    out = (
        Path(args.out).resolve()
        if args.out
        else config.with_name(config.stem + "-run").resolve()
    )
    args.dir = str(out)
    args.lens = None
    args.progress = False
    args.sarif = False
    args.github = False
    args.no_html = False
    args.no_breadcrumbs = False
    rc = corpus.build(args)
    if rc:
        return rc
    rc = client.run(args)
    if rc:
        return rc
    rc = verify.check(args)
    if rc:
        return rc
    if os.path.exists(os.path.join(args.dir, 'key.json')):
        score(args)
    return 0


def build_parser():
    parser = argparse.ArgumentParser(
        prog="driftread",
        description="driftread v2 - source-vs-documentation drift checker",
    )
    sub = parser.add_subparsers(dest="subcommand", required=True)

    p = sub.add_parser("build", help="build corpus files from CONFIG")
    p.add_argument("config")
    p.add_argument("--plants")
    p.add_argument("--out")
    p.add_argument("--fetch", action="store_true")
    p.add_argument("--no-breadcrumbs", action="store_true")
    p.set_defaults(func=corpus.build)

    p = sub.add_parser("run", help="run Savant over a built corpus DIR")
    p.add_argument("dir")
    p.add_argument("--effort", choices=["low", "high", "max"])
    p.add_argument("--max-tokens", type=int)
    p.add_argument("--lens")
    p.add_argument("--no-structured", action="store_true")
    p.add_argument("--progress", action="store_true")
    p.set_defaults(func=client.run)

    p = sub.add_parser("check", help="verify findings in DIR against its corpus")
    p.add_argument("dir")
    p.add_argument("--fail-on-cited", action="store_true")
    p.add_argument("--sarif", action="store_true")
    p.add_argument("--github", action="store_true")
    p.add_argument("--no-html", action="store_true")
    p.set_defaults(func=verify.check)

    p = sub.add_parser("score", help="score findings in DIR against key.json")
    p.add_argument("dir")
    p.set_defaults(func=_score)

    p = sub.add_parser("merge", help="merge run DIRs into OUT")
    p.add_argument("out")
    p.add_argument("dirs", nargs="+")
    p.add_argument("--sarif", action="store_true")
    p.add_argument("--no-html", action="store_true")
    p.set_defaults(func=_merge)

    p = sub.add_parser("all", help="full pipeline: build -> run -> check -> score")
    p.add_argument("config")
    p.add_argument("--plants")
    p.add_argument("--out")
    p.add_argument("--effort", choices=["low", "high", "max"])
    p.add_argument("--max-tokens", type=int)
    p.add_argument("--no-structured", action="store_true")
    p.add_argument("--fail-on-cited", action="store_true")
    p.add_argument("--snap", action="store_true")
    p.add_argument("--fetch", action="store_true")
    p.set_defaults(func=_all)

    p = sub.add_parser("fetch", help="shallow-fetch repos pinned in CONFIG")
    p.add_argument("config")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=corpus.fetch)

    p = sub.add_parser("html", help="render standalone report.html for DIR")
    p.add_argument("dir")
    p.set_defaults(func=_html)

    p = sub.add_parser("sweep", help="run N driftread runs and merge them")
    p.add_argument("config")
    p.add_argument("--out")
    p.add_argument("--runs", type=int)
    p.add_argument("--effort", choices=["low", "high", "max"])
    p.add_argument("--snap", action="store_true")
    p.add_argument("--fetch", action="store_true")
    p.set_defaults(func=_pending("sweep", "D2, driftlib/ensemble.py"))

    p = sub.add_parser("triage", help="Snap-triage findings in DIR")
    p.add_argument("dir")
    p.add_argument("--snap-model", default="subq-snap-1.3")
    p.set_defaults(func=_pending("triage", "D3, driftlib/ensemble.py"))

    p = sub.add_parser("ask", help="ask one QUESTION against a built corpus DIR")
    p.add_argument("dir")
    p.add_argument("question")
    p.add_argument("--effort", choices=["low", "high", "max"])
    p.add_argument("--max-tokens", type=int)
    p.set_defaults(func=client.ask)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
