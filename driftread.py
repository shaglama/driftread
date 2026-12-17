#!/usr/bin/env python3
"""driftread v2 - CLI dispatch skeleton (P0-A, tag v2.0.0-contracts).

Thin entry point over the driftlib package. The subcommand surface, arguments
and exit-code matrix are frozen in
01-CONTRACTS-AND-WIRE-PROTOCOLS.md section 7 (Rev 7). Each handler dispatches
into its driftlib module as the Phase 1 tracks land; until a track lands, its
subcommand exits 1 with a not-implemented notice. The v1 single-file tool
remains available in git history at 87e88aa.

Stdlib only.
"""

import argparse
import sys


def _pending(name, owner):
    def run(_args):
        print(
            "driftread %s: not yet implemented (Phase 1: %s)" % (name, owner),
            file=sys.stderr,
        )
        return 1

    return run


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
    p.set_defaults(func=_pending("build", "Track A, driftlib/corpus.py"))

    p = sub.add_parser("run", help="run Savant over a built corpus DIR")
    p.add_argument("dir")
    p.add_argument("--effort", choices=["low", "high", "max"])
    p.add_argument("--max-tokens", type=int)
    p.add_argument("--lens")
    p.add_argument("--no-structured", action="store_true")
    p.add_argument("--progress", action="store_true")
    p.set_defaults(func=_pending("run", "Track B, driftlib/client.py"))

    p = sub.add_parser("check", help="verify findings in DIR against its corpus")
    p.add_argument("dir")
    p.add_argument("--fail-on-cited", action="store_true")
    p.add_argument("--sarif", action="store_true")
    p.add_argument("--github", action="store_true")
    p.add_argument("--no-html", action="store_true")
    p.set_defaults(func=_pending("check", "Track C, driftlib/verify.py"))

    p = sub.add_parser("score", help="score findings in DIR against key.json")
    p.add_argument("dir")
    p.set_defaults(func=_pending("score", "D1, driftlib/ensemble.py"))

    p = sub.add_parser("merge", help="merge run DIRs into OUT")
    p.add_argument("out")
    p.add_argument("dirs", nargs="+")
    p.add_argument("--sarif", action="store_true")
    p.add_argument("--no-html", action="store_true")
    p.set_defaults(func=_pending("merge", "D1, driftlib/ensemble.py"))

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
    p.set_defaults(func=_pending("all", "P2 integration"))

    p = sub.add_parser("fetch", help="shallow-fetch repos pinned in CONFIG")
    p.add_argument("config")
    p.add_argument("--force", action="store_true")
    p.set_defaults(func=_pending("fetch", "Track A, driftlib/corpus.py"))

    p = sub.add_parser("html", help="render standalone report.html for DIR")
    p.add_argument("dir")
    p.set_defaults(func=_pending("html", "Track E, driftlib/render.py"))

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
    p.set_defaults(func=_pending("ask", "Track B, driftlib/client.py"))

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
