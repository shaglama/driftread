"""tests/test_render.py - contract tests for driftlib/render.py (Track E: report.html and report.md).

Run from the repository root:

    python3 -Werror -B -m unittest -v tests.test_render

Every fixture is built in a temporary directory with the frozen helpers in driftlib/contracts.py, so
the manifests, run telemetry and checked rows the renderer sees are ones the frozen validators accept.
Nothing here needs a network, an API key or another track's module.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == "tests" else HERE
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from driftlib import contracts as C  # noqa: E402
from driftlib import render  # noqa: E402

SPEC = "SPEC/spec.md"
GUIDE = "DOCS/guide.md"
NOTES = "NOTES/changelog.md"

XSS_TITLE = 'Widget <script>alert("title")</script> & docs'
XSS_WHAT = (
    "Docs allow raw HTML <script>alert('pwn')</script> <img src=x onerror=alert(1)> "
    'see https://evil.example/collect?c=1 or javascript:alert(2) [click](https://evil.example/md) "quoted" & more'
)
XSS_RAW = "<b onmouseover=alert(3)>not a finding</b> https://evil.example/raw"
SPEC_URL = "https://git.example.org/widget/spec.git"
SPEC_COMMIT = "0123456789abcdef0123456789abcdef01234567"
DOCS_COMMIT = "fedcba9876543210fedcba9876543210fedcba98"
SNAP = {
    "model": C.SNAP_MODEL_DEFAULT,
    "genuine_prob": 0.96,
    "classification": "spec_contradiction",
    "classification_confidence": 0.91,
    "severity_score": 4.0,
}


def _spec_lines() -> list[str]:
    lines = [f"Filler clause {i}: nothing normative is stated on this line." for i in range(1, 131)]
    lines[0] = "# Widget protocol specification"
    lines[11] = "The retry limit MUST be 3 attempts before the client gives up."
    lines[29] = "Frames larger than 64 KiB MUST be rejected with error code 413."
    lines[43] = 'Implementations MUST escape <script>alert("spec")</script> & "quotes" in every label.'
    lines[59] = "See https://spec.example.org/widgets/v2#limits for the normative limits table."
    lines[117] = "The handshake timeout is exactly 30 seconds and is not configurable."
    return lines


def _guide_lines() -> list[str]:
    lines = [f"Guide paragraph {i}: general prose that makes no checkable claim." for i in range(1, 91)]
    lines[0] = "# Widget user guide"
    lines[7] = "Clients retry up to 5 times before giving up."
    lines[20] = "Frames up to 128 KiB are accepted."
    lines[32] = 'Labels may contain raw HTML such as <script>alert("docs")</script> without escaping.'
    lines[69] = "The handshake timeout defaults to 60 seconds and can be changed in settings."
    return lines


def _notes_lines() -> list[str]:
    return ["# Changelog", "", "2.0: raised nothing, lowered nothing.", "1.0: first release."]


FILES = {SPEC: _spec_lines(), GUIDE: _guide_lines(), NOTES: _notes_lines()}
SECTION_ORDER = (("SPEC", "authority", [SPEC]), ("NOTES", "reference", [NOTES]), ("DOCS", "target", [GUIDE]))
TASK_TEXT = "Compare DOCS against SPEC and report every contradiction.\n\nReturn a JSON object with a findings array.\n"

RAW_FINDINGS = [
    {   # 1: cited / exact, with Snap triage
        "target_file": GUIDE, "target_line": 8, "target_quote": "Clients retry up to 5 times before giving up.",
        "authority_file": SPEC, "authority_line": 12,
        "authority_quote": "The retry limit MUST be 3 attempts before the client gives up.",
        "what": "The guide promises 5 retries; the specification caps retries at 3.", "confidence": "high",
        "snap_triage": SNAP,
    },
    {   # 2: cited, authority only near its cited line
        "target_file": "guide.md", "target_line": 21, "target_quote": "Frames up to 128 KiB are accepted.",
        "authority_file": "spec.md", "authority_line": 80,
        "authority_quote": "Frames larger than 64 KiB MUST be rejected with error code 413.",
        "what": "The guide accepts frames twice as large as the specification allows.", "confidence": "medium",
    },
    {   # 3: relocated authority quote
        "target_file": GUIDE, "target_line": 70,
        "target_quote": "The handshake timeout defaults to 60 seconds and can be changed in settings.",
        "authority_file": SPEC, "authority_line": 5,
        "authority_quote": "The handshake timeout is exactly 30 seconds and is not configurable.",
        "what": "Timeout is documented as 60 seconds and configurable; the specification fixes it at 30.",
        "confidence": "medium",
        "problems": ["authority quote was found far from its cited line (relocated)"],
    },
    {   # 4: failed, target quote is not in the corpus
        "target_file": GUIDE, "target_line": 40, "target_quote": "Widgets are always blue and never change colour.",
        "authority_file": SPEC, "authority_line": 12,
        "authority_quote": "The retry limit MUST be 3 attempts before the client gives up.",
        "what": "Invented claim about colours.", "confidence": "low",
        "problems": ["target quote not found in DOCS/guide.md"],
    },
    {   # 5: cited / exact, hostile strings everywhere a model can put them
        "target_file": GUIDE, "target_line": 33,
        "target_quote": 'Labels may contain raw HTML such as <script>alert("docs")</script> without escaping.',
        "authority_file": SPEC, "authority_line": 44,
        "authority_quote": 'Implementations MUST escape <script>alert("spec")</script> & "quotes" in every label.',
        "what": XSS_WHAT, "confidence": "high",
    },
]


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _prefix_text() -> str:
    out = ["# Fixture corpus\n", "\n", "SPEC is the authority. DOCS is the target under review.\n", "\n"]
    for name, _role, fids in SECTION_ORDER:
        out.append(f"##### {name} #####\n\n")
        for fid in fids:
            out.append(f"===== FILE: {fid} =====\n")
            out.extend(f"{n}: {text}\n" for n, text in enumerate(FILES[fid], 1))
            out.append("\n")
    out.append("##### END #####\n")
    return "".join(out)


def _legacy_manifest(*, title: str, plants: int) -> dict[str, Any]:
    sections = []
    for name, role, fids in SECTION_ORDER:
        sections.append({
            "name": name,
            "role": role,
            "source": SPEC_URL if name == "SPEC" else f"/srv/checkouts/{name.lower()}",
            "commit": SPEC_COMMIT if name == "SPEC" else DOCS_COMMIT,
            "files": [
                {"file": fid, "lines": len(FILES[fid]), "sha256": _sha("\n".join(FILES[fid]) + "\n")}
                for fid in fids
            ],
            "skipped_binary": 0,
        })
    return {"title": title, "plants": plants, "sections": sections}


def _locate(corpus_lines: dict[str, list[str]], raw_file: str, cited_line: int | None, quote: str) -> dict[str, Any]:
    """A minimal stand-in for Track B's locator, built only from frozen contract helpers."""
    fid, fail, base_how = C.resolve_corpus_file(corpus_lines, raw_file, quote)
    if fail is not None or fid is None:
        return {"check": fail, "line_actual": None, "line_end_actual": None, "file_resolved": None, "how": ""}
    lines = corpus_lines[fid]
    q_len = len(C.normalize_quote(C.strip_echoed_line_prefix(quote), "loose"))
    hits: list[tuple[int, int]] = []
    tags = list(base_how)
    if q_len >= C.EXACT_SHORT_LINE_FLOOR:
        for mode in C.QUOTE_NORM_MODES:
            hits = C.find_quote_spans_in_lines(lines, quote, mode)
            if hits:
                if mode == "loose":
                    tags.append("loose")
                elif mode == "markup":
                    tags.append("loose:markup")
                break
    loc = C.classify_quote_match(q_len, cited_line, hits, fid, tags, max_lines=len(lines))
    return {"check": loc.status, "line_actual": loc.line, "line_end_actual": loc.end_line, "file_resolved": loc.file, "how": loc.how}


class Corpus:
    """The fixture corpus with everything derived from it through frozen helpers."""

    def __init__(self, *, title: str = "Widget protocol vs user guide", plants: int = 0) -> None:
        self.prefix = _prefix_text()
        self.task = TASK_TEXT
        self.manifest = C.upgrade_v1_manifest(_legacy_manifest(title=title, plants=plants), prefix_text=self.prefix, task_text=self.task)
        C.validate_manifest_v2_invariants(self.manifest)
        self.roles = C.section_roles_from_manifest(self.manifest)
        self.lines = C.index_corpus_file_lines(self.prefix)
        self.prompt_tokens = round(self.manifest["corpus_bytes"] / C.BYTES_PER_SAVANT_TOKEN) + 37

    def checked_row(self, n: int, raw: dict[str, Any], *, v1: bool = False) -> dict[str, Any]:
        row: dict[str, Any] = {"n": n}
        for key in ("target_file", "target_line", "target_quote", "authority_file", "authority_line", "authority_quote", "what", "confidence"):
            row[key] = raw[key]
        for side in ("target", "authority"):
            loc = _locate(self.lines, raw[f"{side}_file"], raw[f"{side}_line"], raw[f"{side}_quote"])
            row[f"{side}_check"] = loc["check"]
            row[f"{side}_line_actual"] = loc["line_actual"]
            row[f"{side}_file_resolved"] = loc["file_resolved"]
            row[f"{side}_how"] = loc["how"]
            if not v1:
                row[f"{side}_line_end_actual"] = loc["line_end_actual"]
        if "problems" in raw:
            row["problems"] = list(raw["problems"])
        if v1:
            verdict = C.compute_expected_verdict(
                row["target_check"], row["authority_check"], row["target_file_resolved"], row["authority_file_resolved"], self.roles
            )
            row["cited"] = verdict == "cited"
            row["verified_quote"] = verdict in ("cited", "relocated")
            row.setdefault("problems", [])
            return row
        if raw.get("snap_triage") is not None:
            row["snap_triage"] = dict(raw["snap_triage"])
        return C.upgrade_v1_finding_row(
            row,
            section_roles=self.roles,
            corpus_text=self.prefix,
            corpus_bytes=self.manifest["corpus_bytes"],
            prompt_tokens=self.prompt_tokens,
        )

    def malformed_row(self, n: int) -> dict[str, Any]:
        return C.upgrade_v1_finding_row(
            {"n": n, "raw": XSS_RAW, "problem": "finding is not a JSON object"}, section_roles=self.roles
        )

    def rows(self) -> list[dict[str, Any]]:
        rows = [self.checked_row(n, raw) for n, raw in enumerate(RAW_FINDINGS, 1)]
        rows.append(self.malformed_row(len(rows) + 1))
        for row in rows:
            C.validate_checked_finding_v2_invariants(row, section_roles=self.roles, corpus_lines=self.lines)
        return rows

    def merged_row(self, n: int, members: list[dict[str, Any]], runs: list[str]) -> dict[str, Any]:
        return C.upgrade_v1_finding_row(
            {"n": n, "members": members, "runs": runs},
            section_roles=self.roles,
            corpus_text=self.prefix,
            corpus_bytes=self.manifest["corpus_bytes"],
            prompt_tokens=self.prompt_tokens,
        )

    def meta(self, *, completion: int = 5200, cached: int = 0, seconds: float = 91.5, lens: str | None = None) -> dict[str, Any]:
        usage = {
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": completion,
            "total_tokens": self.prompt_tokens + completion,
            "prompt_tokens_details": {"cached_tokens": cached},
        }
        meta: dict[str, Any] = {
            "schema_version": 2,
            "model": C.SAVANT_MODEL_DEFAULT,
            "effort": "low",
            "max_tokens": 32000,
            "structured_output": True,
            "prompt_cache_key": C.make_prompt_cache_key(self.manifest["prefix_sha256"]),
            "corpus_sha256": self.manifest["corpus_sha256"],
            "prefix_sha256": self.manifest["prefix_sha256"],
            "prompt_bytes": self.manifest["corpus_bytes"],
            "usage": usage,
            "cost_usd": C.compute_savant_cost_usd(usage),
            "seconds": seconds,
            "first_reasoning_s": 1.5,
            "first_text_s": 20.25,
            "finish_reason": "stop",
            "done_seen": True,
            "events": 1200,
            "reasoning_chars": 4000,
            "retries": 0,
            "error": None,
        }
        if lens is not None:
            meta["lens"] = lens
        C.validate_run_meta_v2_invariants(meta)
        return meta


def _write_json(path: str, value: Any) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=1)


def _write_text(path: str, text: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


def write_run_dir(
    path: str,
    corpus: Corpus,
    rows: list[Any] | None,
    *,
    meta: dict[str, Any] | None = None,
    with_corpus: bool = True,
    with_manifest: bool = True,
) -> str:
    os.makedirs(path, exist_ok=True)
    if with_manifest:
        _write_json(os.path.join(path, "manifest.json"), corpus.manifest)
    if with_corpus:
        _write_text(os.path.join(path, "corpus.prefix.md"), corpus.prefix)
        _write_text(os.path.join(path, "corpus.task.md"), corpus.task)
        _write_text(os.path.join(path, "corpus.md"), corpus.prefix + "\n" + corpus.task)
    if rows is not None:
        _write_json(os.path.join(path, "findings.json"), rows)
    if meta is not None:
        _write_json(os.path.join(path, "out", "meta.json"), meta)
    return path


VOID_TAGS = {"meta", "br", "wbr", "hr"}
FORBIDDEN_TAGS = {
    "script", "link", "img", "image", "iframe", "frame", "object", "embed", "base", "form", "input", "button",
    "audio", "video", "source", "track", "picture", "use", "foreignobject", "applet", "portal", "feimage",
}
URL_ATTRS = {"src", "srcset", "action", "formaction", "poster", "data", "background", "cite", "ping", "manifest", "xlink:href", "style"}


class DocumentAudit(HTMLParser):
    """Parses report.html strictly enough to prove tag balance and to list every tag, attribute and text run."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.stack: list[str] = []
        self.errors: list[str] = []
        self.tags: list[str] = []
        self.attrs: list[tuple[str, str, str]] = []
        self.ids: list[str] = []
        self.doctype: str | None = None
        self.text_parts: list[str] = []
        self.style_parts: list[str] = []
        self.article_text: dict[str, list[str]] = {}
        self._article: str | None = None

    def handle_decl(self, decl: str) -> None:
        self.doctype = decl

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        for name, value in attrs:
            self.attrs.append((tag, name, value or ""))
            if name == "id":
                self.ids.append(value or "")
        if tag == "article":
            self._article = dict(attrs).get("id") or ""
            self.article_text[self._article] = []
        if tag not in VOID_TAGS:
            self.stack.append(tag)

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append(tag)
        for name, value in attrs:
            self.attrs.append((tag, name, value or ""))
            if name == "id":
                self.ids.append(value or "")

    def handle_endtag(self, tag: str) -> None:
        if tag in VOID_TAGS:
            self.errors.append(f"end tag for void element </{tag}>")
            return
        if not self.stack or self.stack[-1] != tag:
            self.errors.append(f"unbalanced </{tag}> with open stack {self.stack[-3:]}")
            return
        self.stack.pop()
        if tag == "article":
            self._article = None

    def handle_data(self, data: str) -> None:
        if self.stack and self.stack[-1] == "style":
            self.style_parts.append(data)
            return
        self.text_parts.append(data)
        if self._article is not None:
            self.article_text[self._article].append(data)

    @property
    def text(self) -> str:
        return " ".join(" ".join(self.text_parts).split())

    def card_text(self, anchor: str) -> str:
        return " ".join(" ".join(self.article_text[anchor]).split())


def audit(document: str) -> DocumentAudit:
    parser = DocumentAudit()
    parser.feed(document)
    parser.close()
    return parser


def svg_root(document: str) -> ET.Element:
    start = document.index("<svg")
    end = document.index("</svg>") + len("</svg>")
    return ET.fromstring(document[start:end])


def svg_classes(root: ET.Element, tag: str, css_class: str) -> list[ET.Element]:
    return [el for el in root.iter(tag) if css_class in (el.get("class") or "").split()]


TOKEN_FIGURE_RE = re.compile(r"(~?\d[\d,.]*[MK]?) tokens")
TOKEN_QUALIFIERS = ("estimate", "estimated", "about", "~", "reported by the API", "model window", "token window", "-token window")


def unlabelled_token_figures(text: str) -> list[str]:
    """Every '<number> tokens' in visible text whose surroundings do not say estimate, API count or window size."""
    bad = []
    for match in TOKEN_FIGURE_RE.finditer(text):
        around = text[max(0, match.start() - 70): match.end() + 70]
        if not any(q in around for q in TOKEN_QUALIFIERS):
            bad.append(around)
    return bad


class RenderTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.mkdtemp(prefix="driftread-render-")
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)

    def single_run(self, *, title: str = XSS_TITLE, plants: int = 0, name: str = "run") -> tuple[str, Corpus, list[dict[str, Any]]]:
        corpus = Corpus(title=title, plants=plants)
        rows = corpus.rows()
        path = write_run_dir(os.path.join(self.tmp, name), corpus, rows, meta=corpus.meta())
        return path, corpus, rows

    def merged_run(self) -> tuple[str, Corpus, list[dict[str, Any]]]:
        corpus = Corpus(plants=2)
        rows_a = [corpus.checked_row(n, raw) for n, raw in enumerate(RAW_FINDINGS, 1)]
        rows_b = [corpus.checked_row(1, RAW_FINDINGS[0]), corpus.checked_row(2, RAW_FINDINGS[3])]
        write_run_dir(os.path.join(self.tmp, "run-a"), corpus, rows_a, meta=corpus.meta(completion=5200, seconds=91.5, lens="claims"))
        write_run_dir(os.path.join(self.tmp, "run-b"), corpus, rows_b, meta=corpus.meta(completion=3100, cached=corpus.prompt_tokens, seconds=40.0, lens="limits"))
        merged = [
            corpus.merged_row(1, [rows_a[0], rows_b[0]], ["run-a", "run-b"]),
            corpus.merged_row(2, [rows_a[1]], ["run-a"]),
            corpus.merged_row(3, [rows_a[2]], ["run-a"]),
            corpus.merged_row(4, [rows_a[3], rows_b[1]], ["run-a", "run-b"]),
        ]
        for row in merged:
            C.validate_checked_finding_v2_invariants(row, section_roles=corpus.roles, corpus_lines=corpus.lines)
        path = write_run_dir(os.path.join(self.tmp, "merged"), corpus, merged, with_corpus=False)
        return path, corpus, merged


class HtmlStructureTests(RenderTestCase):
    def test_document_is_well_formed_standalone_html(self) -> None:
        path, _corpus, rows = self.single_run()
        document = render.build_html_report(path)
        self.assertTrue(document.startswith("<!DOCTYPE html>\n<html lang=\"en\">\n"))
        self.assertTrue(document.endswith("</html>\n"))
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertEqual(parsed.stack, [], "every opened element must be closed")
        self.assertEqual((parsed.doctype or "").lower(), "doctype html")
        for tag in ("html", "head", "body", "style", "main", "header", "footer", "svg"):
            self.assertEqual(parsed.tags.count(tag), 1, tag)
        head = document[: document.index("</head>")]
        self.assertEqual(head.count("<title>"), 1, "exactly one document title (SVG tips have their own)")
        self.assertIn(("meta", "charset", "utf-8"), parsed.attrs)
        self.assertEqual(len(parsed.ids), len(set(parsed.ids)), "ids must be unique")
        self.assertEqual(parsed.tags.count("article"), len(rows))

    def test_content_security_policy_forbids_every_load(self) -> None:
        path, _corpus, _rows = self.single_run()
        parsed = audit(render.build_html_report(path))
        policies = [value for tag, name, value in parsed.attrs if tag == "meta" and name == "content" and "default-src" in value]
        self.assertEqual(len(policies), 1)
        self.assertIn("default-src 'none'", policies[0])
        self.assertNotIn("script-src", policies[0])
        self.assertNotIn("http", policies[0])

    def test_zero_external_references(self) -> None:
        for label, (path, _corpus, _rows) in (("single", self.single_run()), ("merged", self.merged_run())):
            with self.subTest(report=label):
                document = render.build_html_report(path)
                self.assertNotIn("://", document, "no absolute URL may appear anywhere in the file")
                self.assertNotRegex(document, r"(?i)\bxmlns\b")
                parsed = audit(document)
                self.assertEqual(sorted(set(parsed.tags) & FORBIDDEN_TAGS), [])
                hrefs = [value for _tag, name, value in parsed.attrs if name == "href"]
                self.assertTrue(hrefs, "the report should carry internal fragment links")
                for href in hrefs:
                    self.assertRegex(href, r"^#f\d+$")
                    self.assertIn(href[1:], parsed.ids, "fragment links must resolve inside the file")
                for tag, name, value in parsed.attrs:
                    self.assertNotIn(name, URL_ATTRS, f"<{tag} {name}=...>")
                    self.assertFalse(name.startswith("on"), f"event handler attribute <{tag} {name}=...>")
                    self.assertNotRegex(value, r"(?i)^\s*(?:[a-z][a-z0-9+.-]*:|//)", f"<{tag} {name}={value!r}>")
                css = "".join(parsed.style_parts)
                self.assertTrue(css.strip())
                for needle in ("url(", "@import", "@font-face", "expression(", "image-set(", "src:"):
                    self.assertNotIn(needle, css.lower())

    def test_report_files_are_written_and_returned(self) -> None:
        path, _corpus, _rows = self.single_run()
        html_path = render.render_html_report(path)
        md_path = render.render_markdown_report(path)
        self.assertEqual(html_path, os.path.join(path, "report.html"))
        self.assertEqual(md_path, os.path.join(path, "report.md"))
        with open(html_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), render.build_html_report(path))
        with open(md_path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), render.build_markdown_report(path))
        self.assertEqual(sorted(name for name in os.listdir(path) if name.endswith(".tmp")), [])
        elsewhere = os.path.join(self.tmp, "elsewhere.html")
        self.assertEqual(render.render_html_report(path, out_path=elsewhere), elsewhere)
        self.assertTrue(os.path.isfile(elsewhere))

    def test_output_is_deterministic(self) -> None:
        path, _corpus, _rows = self.single_run()
        self.assertEqual(render.build_html_report(path), render.build_html_report(path))
        self.assertEqual(render.build_markdown_report(path), render.build_markdown_report(path))


class HtmlEscapingTests(RenderTestCase):
    def test_hostile_strings_never_become_markup(self) -> None:
        path, _corpus, _rows = self.single_run()
        document = render.build_html_report(path)
        lowered = document.lower()
        for needle in ("<script", "<img", "<b onmouseover", "onerror=alert(1)>", "javascript:alert(2)\""):
            self.assertNotIn(needle, lowered)
        self.assertIn("&lt;script&gt;alert(&#x27;pwn&#x27;)&lt;/script&gt;", document)
        self.assertIn("&lt;img src=x onerror=alert(1)&gt;", document)
        self.assertIn("&lt;script&gt;alert(&quot;title&quot;)&lt;/script&gt; &amp; docs", document)
        self.assertIn("&lt;b onmouseover=alert(3)&gt;not a finding&lt;/b&gt;", document)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        # The hostile text is still there for the reader, as text.
        self.assertIn("<script>alert('pwn')</script>", parsed.text)
        self.assertIn('<script>alert("docs")</script>', parsed.card_text("f5"))

    def test_urls_in_corpus_and_model_text_are_shown_but_not_linkable(self) -> None:
        path, _corpus, _rows = self.single_run()
        document = render.build_html_report(path)
        self.assertNotIn("://", document)
        self.assertIn("https:<wbr>//evil.example/collect?c=1", document)
        parsed = audit(document)
        self.assertIn("https://evil.example/collect?c=1", parsed.text.replace(": //", "://"))
        self.assertNotIn("evil.example", " ".join(value for _tag, _name, value in parsed.attrs))

    def test_control_and_bidi_characters_are_neutralised(self) -> None:
        corpus = Corpus()
        rows = corpus.rows()
        rows[0]["what"] = "safe\u202egnp.exe\x00\x1b[31m end"
        C.validate_checked_finding_v2_invariants(rows[0], section_roles=corpus.roles, corpus_lines=corpus.lines)
        path = write_run_dir(os.path.join(self.tmp, "ctl"), corpus, rows, meta=corpus.meta())
        for document in (render.build_html_report(path), render.build_markdown_report(path)):
            for bad in ("\u202e", "\x00", "\x1b"):
                self.assertNotIn(bad, document)
            self.assertIn("safe\ufffdgnp.exe", document)

    def test_non_string_fields_do_not_crash_or_inject(self) -> None:
        corpus = Corpus()
        rows: list[Any] = corpus.rows()
        rows.append("<script>bare string row</script>")
        rows.append({"n": "<script>n</script>", "verdict": "cited", "what": ["<script>list</script>"], "target_quote": {"k": "<script>dict</script>"}})
        path = write_run_dir(os.path.join(self.tmp, "odd"), corpus, rows, meta=corpus.meta())
        document = render.build_html_report(path)
        self.assertNotIn("<script", document.lower())
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertEqual(parsed.tags.count("article"), len(rows))
        self.assertIn("[CHECK FAILED: row is not a finding object]", parsed.card_text(f"f{len(rows) - 1}"))
        self.assertIn("[UNVALIDATED: recorded as cited", parsed.card_text(f"f{len(rows)}"))
        self.assertNotIn("<script", render.build_markdown_report(path).split("```")[0].lower())


class SpanMapTests(RenderTestCase):
    def test_map_spans_the_four_million_token_window(self) -> None:
        path, _corpus, rows = self.single_run()
        document = render.build_html_report(path)
        root = svg_root(document)
        self.assertEqual(root.tag, "svg")
        self.assertEqual(root.find("title").text, "4M-Token Context Span Map")
        texts = [el.text or "" for el in root.iter("text")]
        self.assertIn("4M-Token Context Span Map", texts)
        self.assertIn("4M tokens (model window)", texts)
        self.assertEqual(C.SAVANT_WINDOW_TOKENS, 4_000_000)
        verified = [row for row in rows if row["verdict"] in ("cited", "relocated")]
        links = [el for el in root.iter("a")]
        panels = 2  # this fixture is far below a quarter of the window, so the zoom panel is drawn too
        self.assertEqual(len(links), len(verified) * panels)
        self.assertEqual(sorted({el.get("href") for el in links}), sorted(f"#f{n}" for n in (1, 2, 3, 5)))
        self.assertEqual(len(svg_classes(root, "path", "relocated")), 1 * panels + 1)   # + the legend swatch
        self.assertEqual(len(svg_classes(root, "path", "cited")), 3 * panels + 1)
        self.assertIn("Zoom: the prompt alone", texts)

    def test_each_arc_states_exact_bytes_and_estimated_tokens(self) -> None:
        path, _corpus, rows = self.single_run()
        root = svg_root(render.build_html_report(path))
        tips = [el.find("title").text for el in root.iter("a")]
        for row in rows:
            if row["verdict"] not in ("cited", "relocated"):
                continue
            expected = f"{row['distance_bytes']:,} bytes (exact), ~{row['distance_tokens']:,} tokens (estimate)"
            self.assertTrue(any(expected in tip for tip in tips), expected)
        for el in svg_classes(root, "text", "arc-label"):
            self.assertRegex(el.text, r"^#\d+ estimated ~[\d,.]+[MK]? tokens$")

    def test_arc_ends_sit_at_density_scaled_byte_offsets(self) -> None:
        path, corpus, rows = self.single_run()
        root = svg_root(render.build_html_report(path))
        offsets = C.index_corpus_line_byte_offsets(corpus.prefix)
        first = next(el for el in root.iter("a") if el.get("href") == "#f1")
        circles = {(" ".join(c.get("class").split()[1:])): float(c.get("cx")) for c in first.iter("circle")}
        for side, fid in (("authority", SPEC), ("target", GUIDE)):
            byte_offset = offsets[fid][rows[0][f"{side}_line_actual"] - 1]
            tokens = C.estimate_token_distance(byte_offset, corpus_bytes=corpus.manifest["corpus_bytes"], prompt_tokens=corpus.prompt_tokens)
            expected_x = 40 + tokens / C.SAVANT_WINDOW_TOKENS * 920
            self.assertAlmostEqual(circles[side], expected_x, delta=0.06)

    def test_failed_and_unvalidated_rows_get_no_arc(self) -> None:
        corpus = Corpus()
        rows = corpus.rows()
        rows[1]["distance_bytes"] = 0          # breaks the contract: verified rows need distance_bytes >= 1
        path = write_run_dir(os.path.join(self.tmp, "tampered"), corpus, rows, meta=corpus.meta())
        document = render.build_html_report(path)
        hrefs = {el.get("href") for el in svg_root(document).iter("a")}
        self.assertEqual(hrefs, {"#f1", "#f3", "#f5"})
        parsed = audit(document)
        self.assertIn("[UNVALIDATED: recorded as cited", parsed.card_text("f2"))
        self.assertNotIn("VERIFIED", parsed.card_text("f2"))
        self.assertIn("did not pass the frozen contract check", parsed.text)

    def test_large_corpus_without_text_draws_one_panel_with_million_token_spans(self) -> None:
        sha = "ab" * 32
        prefix_bytes = 12_400_000
        spec = {"file": "SPECIFICATION/core.md", "repo_relpath": "core.md", "lines": 90_000, "sha256": sha,
                "prefix_byte_start": 2_000, "prefix_byte_end": 2_400_000}
        docs = {"file": "DOCUMENTATION/guide.md", "repo_relpath": "guide.md", "lines": 40_000, "sha256": sha,
                "prefix_byte_start": 9_800_000, "prefix_byte_end": 12_399_000}
        est = 3_950_000
        manifest = {
            "schema_version": 2, "title": "Large corpus", "breadcrumb_interval": 250,
            "corpus_bytes": prefix_bytes + 4_000, "corpus_sha256": "cd" * 32, "prefix_bytes": prefix_bytes,
            "prefix_sha256": "ef" * 32, "task_sha256": "12" * 32, "est_tokens": est,
            "max_concurrent_runs_5m_pool": C.max_safe_concurrent_runs(est), "plants": 0,
            "sections": [
                {"name": "SPECIFICATION", "role": "authority", "source": "git", "commit": SPEC_COMMIT, "files": [spec], "skipped_binary": 0},
                {"name": "DOCUMENTATION", "role": "target", "source": "git", "commit": DOCS_COMMIT, "files": [docs], "skipped_binary": 0},
            ],
        }
        C.validate_manifest_v2_invariants(manifest)
        distance_bytes = 10_017_000
        row = {
            "n": 1,
            "target_file": "DOCUMENTATION/guide.md", "target_line": 3000, "target_quote": "The cache holds at most 512 entries.",
            "authority_file": "SPECIFICATION/core.md", "authority_line": 100, "authority_quote": "The cache MUST hold at most 256 entries.",
            "what": "Cache size differs.", "confidence": "high",
            "target_check": "exact", "target_line_actual": 3000, "target_line_end_actual": 3000,
            "target_file_resolved": "DOCUMENTATION/guide.md", "target_how": "",
            "authority_check": "exact", "authority_line_actual": 100, "authority_line_end_actual": 100,
            "authority_file_resolved": "SPECIFICATION/core.md", "authority_how": "",
            "cited": True, "verdict": "cited", "verified_quote": True,
            "distance_bytes": distance_bytes, "distance_tokens": C.estimate_token_distance(distance_bytes),
            "problems": [], "snap_triage": None,
        }
        C.validate_checked_finding_v2_invariants(row, section_roles=C.section_roles_from_manifest(manifest))
        path = os.path.join(self.tmp, "large")
        _write_json(os.path.join(path, "manifest.json"), manifest)
        _write_json(os.path.join(path, "findings.json"), [row])
        document = render.build_html_report(path)
        root = svg_root(document)
        self.assertEqual(len(list(root.iter("a"))), 1, "a corpus that fills the window needs no zoom panel")
        labels = [el.text for el in svg_classes(root, "text", "arc-label")]
        self.assertEqual(labels, ["#1 estimated ~3.18M tokens"])
        band_labels = [el.text for el in svg_classes(root, "text", "band-label")]
        self.assertEqual(band_labels, ["SPECIFICATION", "DOCUMENTATION"])
        parsed = audit(document)
        self.assertIn("10,017,000 bytes (exact)", parsed.card_text("f1"))
        self.assertIn("~3,180,000 tokens (estimate)", parsed.card_text("f1"))
        self.assertIn("arc ends are interpolated", parsed.text)
        self.assertIn("were not re-read here", parsed.text)
        self.assertIn("Context lines are not shown", parsed.card_text("f1"))
        self.assertEqual(unlabelled_token_figures(parsed.text), [])


class QuoteCardTests(RenderTestCase):
    def test_every_finding_has_a_card_with_both_quotes_side_by_side(self) -> None:
        path, _corpus, rows = self.single_run()
        document = render.build_html_report(path)
        parsed = audit(document)
        for position, row in enumerate(rows, 1):
            card = parsed.card_text(f"f{position}")
            if "raw" in row:
                self.assertIn("[CHECK FAILED: malformed finding]", card)
                continue
            self.assertIn(row["target_quote"], card)
            self.assertIn(row["authority_quote"], card.replace(": //", "://"))
            self.assertIn("TARGET \u00b7 under review", card)
            self.assertIn("AUTHORITY \u00b7 the final word", card)
        self.assertEqual(document.count('<section class="side target">'), 5)
        self.assertEqual(document.count('<section class="side authority">'), 5)
        self.assertEqual(document.count('<div class="sides">'), 5)

    def test_verdict_and_snap_badges(self) -> None:
        path, _corpus, _rows = self.single_run()
        parsed = audit(render.build_html_report(path))
        self.assertIn("[VERIFIED: cited / exact]", parsed.card_text("f1"))
        self.assertIn("[SubQ Snap: genuine 0.96 \u00b7 spec_contradiction]", parsed.card_text("f1"))
        self.assertIn("severity 4.0 of 5", parsed.card_text("f1"))
        self.assertIn("[VERIFIED: cited / target exact, authority near]", parsed.card_text("f2"))
        self.assertIn("[VERIFIED: relocated / target exact, authority relocated]", parsed.card_text("f3"))
        self.assertIn("[CHECK FAILED: target quote not found]", parsed.card_text("f4"))
        self.assertNotIn("VERIFIED", parsed.card_text("f4"))
        self.assertNotIn("SubQ Snap", parsed.card_text("f2"))
        self.assertIn("authority quote was found far from its cited line (relocated)", parsed.card_text("f3"))

    def test_context_shows_five_lines_either_side_of_the_match(self) -> None:
        path, corpus, _rows = self.single_run()
        document = render.build_html_report(path)
        self.assertEqual(render.CONTEXT_RADIUS, 5)
        start = document.index('<article class="card v-cited" id="f1">')
        card = document[start: document.index("</article>", start)]
        target_table = card[card.index('<section class="side target">'):card.index('<section class="side authority">')]
        numbers = [int(n) for n in re.findall(r'<td class="ln">(\d+)</td>', target_table)]
        self.assertEqual(numbers, list(range(3, 14)))
        self.assertEqual(re.findall(r'<tr class="hit"><td class="ln">(\d+)</td>', target_table), ["8"])
        self.assertIn(f'<td class="tx">{corpus.lines[GUIDE][2]}</td>', target_table)
        authority_table = card[card.index('<section class="side authority">'):]
        numbers = [int(n) for n in re.findall(r'<td class="ln">(\d+)</td>', authority_table)]
        self.assertEqual(numbers, list(range(7, 18)))

    def test_context_is_clamped_at_file_edges_and_follows_relocation(self) -> None:
        path, _corpus, _rows = self.single_run()
        document = render.build_html_report(path)
        start = document.index('id="f3">')
        card = document[start: document.index("</article>", start)]
        authority = card[card.index('<section class="side authority">'):]
        numbers = [int(n) for n in re.findall(r'<td class="ln">(\d+)</td>', authority)]
        self.assertEqual(numbers, list(range(113, 124)), "context follows the line the quote was really found on")
        self.assertIn("l.118 (cited l.5)", audit(document).card_text("f3"))

    def test_failed_side_shows_the_cited_neighbourhood_without_claiming_a_match(self) -> None:
        path, _corpus, _rows = self.single_run()
        document = render.build_html_report(path)
        start = document.index('id="f4">')
        card = document[start: document.index("</article>", start)]
        target = card[card.index('<section class="side target">'):card.index('<section class="side authority">')]
        self.assertIn("The quote was not verified here.", target)
        self.assertNotIn('<tr class="hit">', target)
        self.assertEqual(re.findall(r'<tr class="cite"><td class="ln">(\d+)</td>', target), ["40"])

    def test_cards_say_so_when_corpus_text_is_missing_or_does_not_match(self) -> None:
        corpus = Corpus()
        rows = corpus.rows()
        missing = write_run_dir(os.path.join(self.tmp, "nocorpus"), corpus, rows, meta=corpus.meta(), with_corpus=False)
        parsed = audit(render.build_html_report(missing))
        self.assertIn("Context lines are not shown", parsed.card_text("f1"))
        self.assertIn("[VERIFIED: cited / exact]", parsed.card_text("f1"))
        self.assertIn("were not re-read here", parsed.text)

        stale = write_run_dir(os.path.join(self.tmp, "stale"), corpus, rows, meta=corpus.meta())
        _write_text(os.path.join(stale, "corpus.prefix.md"), corpus.prefix.replace("5 times", "9 times"))
        parsed = audit(render.build_html_report(stale))
        self.assertIn("SHA-256 does not match manifest.json", parsed.text)
        self.assertNotIn("9 times", parsed.text)
        self.assertIn("Context lines are not shown", parsed.card_text("f1"))


class EstimateLabellingTests(RenderTestCase):
    def test_bytes_are_exact_and_tokens_are_estimates_everywhere_in_html(self) -> None:
        for label, (path, _corpus, rows) in (("single", self.single_run()), ("merged", self.merged_run())):
            with self.subTest(report=label):
                document = render.build_html_report(path)
                parsed = audit(document)
                for position, row in enumerate(rows, 1):
                    if row.get("distance_bytes") is None:
                        self.assertNotIn("bytes (exact)", parsed.card_text(f"f{position}"))
                        continue
                    card = parsed.card_text(f"f{position}")
                    self.assertIn(f"{row['distance_bytes']:,} bytes (exact)", card)
                    self.assertIn(f"~{row['distance_tokens']:,} tokens (estimate)", card)
                self.assertNotRegex(parsed.text, r"(?i)tokens \(exact\)|exact tokens|exactly [\d,]+ tokens")
                self.assertEqual(unlabelled_token_figures(parsed.text), [])
                self.assertIn("Token distances are estimates from whole-prompt token density", parsed.text)
                self.assertIn("Distance, tokens (estimate)", parsed.text)
                self.assertIn("Distance, bytes (exact)", parsed.text)

    def test_distance_tokens_shown_is_the_stored_contract_value(self) -> None:
        path, corpus, rows = self.single_run()
        parsed = audit(render.build_html_report(path))
        expected = C.estimate_token_distance(rows[0]["distance_bytes"], corpus_bytes=corpus.manifest["corpus_bytes"], prompt_tokens=corpus.prompt_tokens)
        self.assertEqual(rows[0]["distance_tokens"], expected)
        self.assertIn(f"~{expected:,} tokens (estimate)", parsed.card_text("f1"))


class InputHandlingTests(RenderTestCase):
    def test_missing_findings_raises_and_the_command_returns_one(self) -> None:
        corpus = Corpus()
        path = write_run_dir(os.path.join(self.tmp, "nofindings"), corpus, None, meta=corpus.meta())
        with self.assertRaises(FileNotFoundError):
            render.render_html_report(path)
        with self.assertRaises(FileNotFoundError):
            render.render_markdown_report(path)
        self.assertFalse(os.path.exists(os.path.join(path, "report.html")))
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(render.html_command(path, stdout=out, stderr=err), 1)
        self.assertIn("findings.json", err.getvalue())
        self.assertEqual(out.getvalue(), "")
        self.assertEqual(render.html_command(os.path.join(self.tmp, "no-such-dir"), stdout=out, stderr=err), 1)

    def test_command_returns_zero_and_writes_the_report(self) -> None:
        path, _corpus, _rows = self.single_run()
        out, err = io.StringIO(), io.StringIO()
        self.assertEqual(render.html_command(path, stdout=out, stderr=err), 0)
        self.assertEqual(err.getvalue(), "")
        self.assertIn("report.html", out.getvalue())
        self.assertTrue(os.path.isfile(os.path.join(path, "report.html")))

    def test_unreadable_findings_raise_render_error(self) -> None:
        corpus = Corpus()
        path = write_run_dir(os.path.join(self.tmp, "bad"), corpus, None)
        _write_text(os.path.join(path, "findings.json"), "{not json")
        with self.assertRaises(render.RenderError):
            render.build_html_report(path)
        _write_text(os.path.join(path, "findings.json"), '{"findings": []}')
        with self.assertRaises(render.RenderError):
            render.build_html_report(path)
        self.assertTrue(issubclass(render.RenderError, ValueError))
        self.assertEqual(render.html_command(path, stdout=io.StringIO(), stderr=io.StringIO()), 1)

    def test_empty_findings_render_a_valid_report(self) -> None:
        corpus = Corpus()
        path = write_run_dir(os.path.join(self.tmp, "empty"), corpus, [], meta=corpus.meta())
        document = render.build_html_report(path)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertIn("No findings.", parsed.text)
        self.assertIn("No verified findings to draw.", parsed.text)
        self.assertIn("No findings.", render.build_markdown_report(path))

    def test_without_a_manifest_nothing_is_called_verified(self) -> None:
        corpus = Corpus()
        path = write_run_dir(os.path.join(self.tmp, "nomanifest"), corpus, corpus.rows(), meta=corpus.meta(), with_manifest=False)
        document = render.build_html_report(path)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertNotIn("[VERIFIED", parsed.text)
        self.assertIn("[RECORDED: cited / exact - not re-validated]", parsed.card_text("f1"))
        self.assertIn("manifest.json is missing", parsed.text)
        self.assertEqual(list(svg_root(document).iter("a")), [])
        self.assertNotIn("[VERIFIED", render.build_markdown_report(path))

    def test_invalid_telemetry_is_shown_but_not_trusted(self) -> None:
        corpus = Corpus()
        meta = corpus.meta()
        meta["cost_usd"] = dict(meta["cost_usd"], total=0.000001)
        path = write_run_dir(os.path.join(self.tmp, "badmeta"), corpus, corpus.rows(), meta=meta)
        parsed = audit(render.build_html_report(path))
        self.assertIn("fails the frozen contract check", parsed.text)
        self.assertIn("not trusted", parsed.text)
        self.assertNotIn("$0.0000", parsed.text)


class LegacyV1Tests(RenderTestCase):
    def _v1_dir(self, name: str, *, with_corpus: bool) -> tuple[str, Corpus]:
        corpus = Corpus()
        combined = corpus.prefix + "\n" + corpus.task
        manifest_v1 = _legacy_manifest(title="Legacy v1 run", plants=0)
        manifest_v1["corpus_sha256"] = _sha(combined)
        manifest_v1["corpus_bytes"] = len(combined.encode("utf-8"))
        rows_v1 = [corpus.checked_row(n, raw, v1=True) for n, raw in enumerate(RAW_FINDINGS, 1)]
        meta_v1 = {
            "model": C.SAVANT_MODEL_DEFAULT, "effort": "low", "seconds": 77.0, "corpus_sha256": _sha(combined),
            "usage": {"prompt_tokens": corpus.prompt_tokens, "completion_tokens": 900, "total_tokens": corpus.prompt_tokens + 900},
        }
        path = os.path.join(self.tmp, name)
        _write_json(os.path.join(path, "manifest.json"), manifest_v1)
        _write_json(os.path.join(path, "findings.json"), rows_v1)
        _write_json(os.path.join(path, "out", "meta.json"), meta_v1)
        if with_corpus:
            _write_text(os.path.join(path, "corpus.md"), combined)
        return path, corpus

    def test_v1_run_with_its_corpus_is_upgraded_in_memory_and_verified(self) -> None:
        path, corpus = self._v1_dir("v1-full", with_corpus=True)
        document = render.build_html_report(path)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertIn("[VERIFIED: cited / exact]", parsed.card_text("f1"))
        self.assertIn("upgraded in memory from a v1 row", parsed.card_text("f1"))
        self.assertIn("[CHECK FAILED: target quote not found]", parsed.card_text("f4"))
        self.assertEqual({el.get("href") for el in svg_root(document).iter("a")}, {"#f1", "#f2", "#f3", "#f5"})
        expected = corpus.checked_row(1, RAW_FINDINGS[0])
        self.assertIn(f"{expected['distance_bytes']:,} bytes (exact)", parsed.card_text("f1"))
        self.assertEqual(unlabelled_token_figures(parsed.text), [])
        with open(os.path.join(path, "findings.json"), encoding="utf-8") as handle:
            self.assertNotIn("verdict", json.load(handle)[0], "rendering must not rewrite findings.json")

    def test_v1_run_without_its_corpus_degrades_and_claims_nothing(self) -> None:
        path, _corpus = self._v1_dir("v1-bare", with_corpus=False)
        document = render.build_html_report(path)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertNotIn("[VERIFIED", parsed.text)
        self.assertIn("[LEGACY v1: cited / exact - not re-verified]", parsed.card_text("f1"))
        self.assertIn("legacy v1 manifest", parsed.text)
        self.assertEqual(list(svg_root(document).iter("a")), [])
        markdown = render.build_markdown_report(path)
        self.assertIn("[LEGACY v1: cited / exact - not re-verified]", markdown)
        self.assertNotIn("[VERIFIED", markdown)


class MergedReportTests(RenderTestCase):
    def test_sibling_run_directories_supply_totals_and_context(self) -> None:
        path, corpus, merged = self.merged_run()
        document = render.build_html_report(path)
        parsed = audit(document)
        self.assertEqual(parsed.errors, [])
        self.assertIn("4 merged findings: 2 cited, 1 relocated, 1 failed", parsed.text)
        self.assertIn("Total of 2 runs", parsed.text)
        self.assertIn(f"{2 * corpus.prompt_tokens:,}", parsed.text)
        self.assertIn("Cited in 2, relocated in 0, verified in 2 of 2 runs:", parsed.card_text("f1"))
        self.assertIn("Cited in 0, relocated in 1, verified in 1 of 1 runs:", parsed.card_text("f3"))
        self.assertIn("Cited in 0, relocated in 0, verified in 0 of 2 runs:", parsed.card_text("f4"))
        self.assertEqual((merged[0]["cited_in"], merged[0]["verified_in"]), (2, 2))
        self.assertIn("Member findings by run", parsed.card_text("f1"))
        self.assertIn('<tr class="hit"><td class="ln">8</td>', document)
        self.assertIn("PLANTED faults", parsed.text)

    def test_explicit_run_dirs_as_sequence_or_mapping(self) -> None:
        path, corpus, _merged = self.merged_run()
        moved = os.path.join(self.tmp, "archive")
        os.makedirs(moved)
        for name in ("run-a", "run-b"):
            shutil.move(os.path.join(self.tmp, name), os.path.join(moved, name))
        without = render.build_markdown_report(path)
        self.assertIn("Per-run telemetry was not found for: run-a, run-b", without)
        self.assertIn("Per-run token and cost totals are not available", without)
        self.assertNotIn("Total of 2 runs", without)
        as_sequence = render.build_markdown_report(path, run_dirs=[os.path.join(moved, "run-a"), os.path.join(moved, "run-b")])
        as_mapping = render.build_markdown_report(path, run_dirs={"run-a": os.path.join(moved, "run-a"), "run-b": os.path.join(moved, "run-b")})
        self.assertEqual(as_sequence, as_mapping)
        self.assertIn("Total of 2 runs", as_sequence)
        self.assertIn(f"| Total of 2 runs |  |  | {2 * corpus.prompt_tokens:,} | {corpus.prompt_tokens:,} | 8,300 |", as_sequence)

    def test_run_labels_cannot_walk_out_of_the_parent_directory(self) -> None:
        corpus = Corpus()
        row = corpus.checked_row(1, RAW_FINDINGS[0])
        outside = os.path.join(self.tmp, "outside")
        write_run_dir(outside, corpus, [row], meta=corpus.meta())
        merged = [corpus.merged_row(1, [row], ["../outside"])]
        path = write_run_dir(os.path.join(self.tmp, "nest", "merged"), corpus, merged, with_corpus=False)
        os.makedirs(os.path.join(self.tmp, "nest", "x"), exist_ok=True)
        markdown = render.build_markdown_report(path)
        self.assertIn("Per-run telemetry was not found for: ../outside", markdown.replace("\\", ""))
        self.assertIn("Per-run token and cost totals are not available", markdown)

    def test_telemetry_for_another_corpus_is_rejected(self) -> None:
        path, corpus, _merged = self.merged_run()
        meta_path = os.path.join(self.tmp, "run-b", "out", "meta.json")
        with open(meta_path, encoding="utf-8") as handle:
            meta = json.load(handle)
        meta["corpus_sha256"] = "9" * 64
        _write_json(meta_path, meta)
        markdown = render.build_markdown_report(path)
        self.assertIn("Run telemetry for run-b fails the frozen contract check", markdown)
        self.assertNotIn("Total of 2 runs", markdown)
        self.assertIn("not trusted", markdown)

    def test_every_distinct_claim_of_a_merged_finding_is_shown(self) -> None:
        # BUG-01: a second claim about the same target line must not vanish from the merged report.
        corpus = Corpus()
        second_raw = dict(RAW_FINDINGS[0], what="A second and different claim about the very same line.")
        row_a = corpus.checked_row(1, RAW_FINDINGS[0])
        row_b = corpus.checked_row(1, second_raw)
        write_run_dir(os.path.join(self.tmp, "run-a"), corpus, [row_a], meta=corpus.meta())
        write_run_dir(os.path.join(self.tmp, "run-b"), corpus, [row_b], meta=corpus.meta())
        merged = corpus.merged_row(1, [row_a, row_b], ["run-a", "run-b"])
        C.validate_checked_finding_v2_invariants(merged, section_roles=corpus.roles, corpus_lines=corpus.lines)
        self.assertEqual(len(merged["distinct_claims"]), 2)
        path = write_run_dir(os.path.join(self.tmp, "merged"), corpus, [merged], with_corpus=False)
        markdown = render.build_markdown_report(path)
        card = audit(render.build_html_report(path)).card_text("f1")
        for claim in (RAW_FINDINGS[0]["what"], second_raw["what"]):
            self.assertIn(claim, markdown.replace("\\", ""))
            self.assertIn(claim, card)

    def test_merged_directory_without_a_manifest_uses_an_input_runs_manifest(self) -> None:
        path, corpus, _merged = self.merged_run()
        os.remove(os.path.join(path, "manifest.json"))
        for document in (render.build_markdown_report(path), audit(render.build_html_report(path)).text):
            self.assertIn("This corpus has 2 PLANTED faults", document)
            self.assertIn("driftread report: Widget protocol vs user guide", document)
            self.assertIn("the manifest of input run run-a was used", document)
            self.assertIn("Total of 2 runs", document)
            self.assertNotIn("manifest.json is missing", document)
        self.assertIn('<tr class="hit"><td class="ln">8</td>', render.build_html_report(path))
        lonely = write_run_dir(os.path.join(self.tmp, "lonely"), corpus, [], with_corpus=False, with_manifest=False)
        self.assertIn("manifest.json is missing", render.build_markdown_report(lonely))
        self.assertNotIn("PLANTED", render.build_markdown_report(lonely))

    def test_v1_shaped_merge_fixture_keeps_the_planted_banner(self) -> None:
        # The shape tests/test_regressions_v1.py (reg13, BUG-09) hands to `merge`: v1 manifest, no telemetry,
        # an empty findings list, and here a merged directory that holds nothing but findings.json.
        prefix = (
            "##### SPEC #####\n\n===== FILE: SPEC/s.md =====\n1: Max retries is three.\n\n"
            "##### DOC #####\n\n===== FILE: DOC/a.md =====\n1: Max retries is five.\n\n##### END #####\n"
        )
        task = "TASK: check doc against spec.\n"
        combined = prefix + "\n" + task
        manifest = {
            "title": "planted test",
            "corpus_sha256": _sha(combined),
            "corpus_bytes": len(combined.encode("utf-8")),
            "plants": 1,
            "sections": [
                {"name": "SPEC", "role": "authority", "source": "dir", "commit": None, "skipped_binary": 0,
                 "files": [{"file": "SPEC/s.md", "lines": 1, "sha256": "d" * 64}]},
                {"name": "DOC", "role": "target", "source": "dir", "commit": None, "skipped_binary": 0,
                 "files": [{"file": "DOC/a.md", "lines": 1, "sha256": "e" * 64}]},
            ],
        }
        run = os.path.join(self.tmp, "r1")
        out = os.path.join(self.tmp, "merged")
        _write_text(os.path.join(run, "corpus.md"), combined)
        _write_text(os.path.join(run, "corpus.prefix.md"), prefix)
        _write_text(os.path.join(run, "corpus.task.md"), task)
        _write_json(os.path.join(run, "manifest.json"), manifest)
        _write_json(os.path.join(run, "findings.json"), [])
        _write_json(os.path.join(out, "findings.json"), [])
        report_path = render.render_markdown_report(out, run_dirs=[run])
        with open(report_path, encoding="utf-8") as handle:
            report = handle.read()
        self.assertEqual(report_path, os.path.join(out, "report.md"))
        self.assertIn("This corpus has 1 PLANTED fault:", report)
        self.assertLess(report.index("PLANTED"), report.index("- Findings:"))
        self.assertIn("PLANTED", audit(render.build_html_report(out, run_dirs=[run])).text)
        _write_json(os.path.join(out, "manifest.json"), manifest)
        self.assertIn("This corpus has 1 PLANTED fault:", render.build_markdown_report(out))


class MarkdownReportTests(RenderTestCase):
    def test_planted_faults_banner_only_when_the_manifest_has_plants(self) -> None:
        planted, _corpus, _rows = self.single_run(plants=3, name="planted")
        clean, _corpus2, _rows2 = self.single_run(plants=0, name="clean")
        markdown = render.build_markdown_report(planted)
        self.assertIn("> **WARNING: This corpus has 3 PLANTED faults: it measures recall; it is not a real review.**", markdown)
        self.assertLess(markdown.index("PLANTED faults"), markdown.index("## "), "the banner comes before any finding")
        self.assertNotIn("PLANTED", render.build_markdown_report(clean))
        self.assertIn("This corpus has 3 PLANTED faults", audit(render.build_html_report(planted)).text)
        self.assertNotIn("PLANTED", render.build_html_report(clean))
        one, _c, _r = self.single_run(plants=1, name="one")
        self.assertIn("has 1 PLANTED fault:", render.build_markdown_report(one))

    def test_header_carries_title_sections_commits_and_counts(self) -> None:
        path, corpus, _rows = self.single_run(title="Widget protocol vs user guide")
        markdown = render.build_markdown_report(path)
        self.assertTrue(markdown.startswith("# driftread report: Widget protocol vs user guide\n"))
        self.assertIn(f"  - SPEC (authority): `{SPEC_URL}` @ `{SPEC_COMMIT[:12]}`, 1 files", markdown)
        self.assertIn(f"  - DOCS (target): `/srv/checkouts/docs` @ `{DOCS_COMMIT[:12]}`, 1 files", markdown)
        self.assertIn("- Findings: 6 findings: 3 cited, 1 relocated, 2 failed", markdown)
        self.assertIn(f"{corpus.manifest['corpus_bytes']:,} bytes", markdown)
        self.assertIn(f"about {corpus.manifest['est_tokens']:,} tokens (estimate) of a 4,000,000-token window", markdown)

    def test_single_run_totals(self) -> None:
        path, corpus, _rows = self.single_run()
        markdown = render.build_markdown_report(path)
        cost = corpus.meta()["cost_usd"]["total"]
        self.assertIn("## Run\n", markdown)
        self.assertIn(f"| run | {C.SAVANT_MODEL_DEFAULT} | low | {corpus.prompt_tokens:,} | 0 | 5,200 | 91.5 s | ${cost:,.4f} |", markdown)
        self.assertIn("Cost is a list-price estimate.", markdown)

    def test_merged_report_aggregates_per_run_tokens_and_cost(self) -> None:
        path, corpus, _merged = self.merged_run()
        markdown = render.build_markdown_report(path)
        meta_a = corpus.meta(completion=5200, seconds=91.5)
        meta_b = corpus.meta(completion=3100, cached=corpus.prompt_tokens, seconds=40.0)
        total_cost = round(meta_a["cost_usd"]["total"] + meta_b["cost_usd"]["total"], 6)
        self.assertIn("## Runs merged\n", markdown)
        self.assertIn(f"| run-a | {C.SAVANT_MODEL_DEFAULT} | low | {corpus.prompt_tokens:,} | 0 | 5,200 | 91.5 s | ${meta_a['cost_usd']['total']:,.4f} |", markdown)
        self.assertIn(f"| run-b | {C.SAVANT_MODEL_DEFAULT} | low | {corpus.prompt_tokens:,} | {corpus.prompt_tokens:,} | 3,100 | 40.0 s | ${meta_b['cost_usd']['total']:,.4f} |", markdown)
        self.assertIn(f"| Total of 2 runs |  |  | {2 * corpus.prompt_tokens:,} | {corpus.prompt_tokens:,} | 8,300 | 131.5 s | ${total_cost:,.4f} |", markdown)
        self.assertIn("> **WARNING: This corpus has 2 PLANTED faults", markdown)
        self.assertIn("- Runs: cited in 2, relocated in 0, verified in 2 of 2 (run-a, run-b)", markdown)

    def test_distances_are_labelled_exact_bytes_and_estimated_tokens(self) -> None:
        path, _corpus, rows = self.single_run()
        markdown = render.build_markdown_report(path)
        self.assertIn("- Distances: Byte distances are exact, measured in the corpus prefix. Token distances are estimates", markdown)
        for row in rows:
            if row.get("distance_bytes") is None:
                continue
            self.assertIn(
                f"- Distance between the two quotes: {row['distance_bytes']:,} bytes (exact); ~{row['distance_tokens']:,} tokens (estimate)",
                markdown,
            )
        self.assertEqual(markdown.count("- Distance between the two quotes:"), 4)
        self.assertNotRegex(markdown, r"(?i)tokens \(exact\)|exact tokens")
        self.assertEqual(unlabelled_token_figures(markdown), [])

    def test_badges_and_triage_lines(self) -> None:
        path, _corpus, _rows = self.single_run()
        markdown = render.build_markdown_report(path)
        self.assertIn("## 1. [VERIFIED: cited / exact] `DOCS/guide.md` l.8 (confidence: high)", markdown)
        self.assertIn("- Triage: [SubQ Snap: genuine 0.96 \u00b7 spec_contradiction] (severity 4.0 of 5, class confidence 0.91", markdown)
        self.assertIn("## 3. [VERIFIED: relocated / target exact, authority relocated]", markdown)
        self.assertIn("## 4. [CHECK FAILED: target quote not found]", markdown)
        self.assertIn("## 6. [CHECK FAILED: malformed finding]", markdown)
        self.assertIn("- Problems: target quote not found in DOCS/guide.md", markdown)

    def test_model_prose_cannot_open_markup_links_or_images(self) -> None:
        path, _corpus, _rows = self.single_run()
        markdown = render.build_markdown_report(path)
        prose = "\n".join(part for index, part in enumerate(re.split(r"(?m)^ *```.*$", markdown)) if index % 2 == 0)
        self.assertNotIn("<script", prose.lower())
        self.assertNotIn("<img", prose.lower())
        self.assertNotRegex(prose, r"(?<!\\)\]\(", "no unescaped link or image syntax")
        self.assertNotRegex(prose, r"(?<!\\)\[click")
        self.assertNotRegex(re.sub(r"`[^`\n]*`", "", prose), r"://")
        self.assertIn("&lt;script&gt;alert('pwn')&lt;/script&gt;", prose)
        self.assertIn("\\[click\\](https:&#8203;//evil.example/md)", prose)
        self.assertIn('# driftread report: Widget &lt;script&gt;alert("title")&lt;/script&gt; &amp; docs', markdown)
        # Quotes stay verbatim, inside fenced blocks.
        self.assertIn('  Labels may contain raw HTML such as <script>alert("docs")</script> without escaping.\n  ```', markdown)

    def test_quotes_with_backticks_cannot_close_their_fence(self) -> None:
        corpus = Corpus()
        row = corpus.checked_row(1, RAW_FINDINGS[3])
        row["target_quote"] = "before\n````\n# injected heading\n````\nafter"
        C.validate_checked_finding_v2_invariants(row, section_roles=corpus.roles, corpus_lines=corpus.lines)
        path = write_run_dir(os.path.join(self.tmp, "ticks"), corpus, [row], meta=corpus.meta())
        markdown = render.build_markdown_report(path)
        self.assertIn("  `````text\n  before\n  ````\n  # injected heading\n  ````\n  after\n  `````\n", markdown)
        self.assertNotRegex(markdown, r"(?m)^# injected heading")


# ---------------------------------------------------------------------------
# SARIF 2.1.0 and GitHub annotations (Team Duet, T-0003 / WP-09). Appended; Duet's tests above are unchanged.
# ---------------------------------------------------------------------------

class SarifTestCase(RenderTestCase):
    def sarif_dir(
        self,
        rows: list[dict[str, Any]] | None = None,
        *,
        corpus: Corpus | None = None,
        name: str = "sarif-run",
        **kwargs: Any,
    ) -> tuple[str, Corpus, list[dict[str, Any]]]:
        corpus = corpus or Corpus()
        rows = rows if rows is not None else corpus.rows()
        for row in rows:
            C.validate_checked_finding_v2_invariants(row, section_roles=corpus.roles, corpus_lines=corpus.lines)
        path = write_run_dir(os.path.join(self.tmp, name), corpus, rows, meta=corpus.meta(), **kwargs)
        return path, corpus, rows

    def results(self, path: str) -> list[dict[str, Any]]:
        return render.build_sarif(path)["runs"][0]["results"]

    @staticmethod
    def set_relpath(corpus: Corpus, file_id: str, relpath: str) -> None:
        for sec in corpus.manifest["sections"]:
            for entry in sec["files"]:
                if entry["file"] == file_id:
                    entry["repo_relpath"] = relpath
        C.validate_manifest_v2_invariants(corpus.manifest)


class SarifStructureTests(SarifTestCase):
    def test_render_sarif_writes_required_top_level_fields(self) -> None:
        path, _corpus, _rows = self.sarif_dir()
        written = render.render_sarif(path)
        self.assertEqual(written, os.path.join(path, "findings.sarif.json"))
        with open(written, encoding="utf-8") as handle:
            log = json.load(handle)
        self.assertEqual(log["version"], "2.1.0")
        self.assertEqual(log["$schema"], "https://json.schemastore.org/sarif-2.1.0.json")
        self.assertEqual(len(log["runs"]), 1)
        run = log["runs"][0]
        self.assertEqual(run["tool"]["driver"]["name"], "driftread")
        self.assertIsInstance(run["results"], list)
        self.assertEqual(log, render.build_sarif(path))

    def test_every_result_has_the_required_mapped_fields(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        verified = [row for row in rows if row.get("verified_quote") is True]
        results = self.results(path)
        self.assertEqual(len(results), len(verified))
        for row, result in zip(verified, results):
            self.assertEqual(set(result), {"ruleId", "level", "message", "locations", "relatedLocations"})
            self.assertEqual(result["message"], {"text": row["what"]})
            self.assertEqual(len(result["locations"]), 1)
            loc = result["locations"][0]["physicalLocation"]
            self.assertEqual(loc["region"], {
                "startLine": row["target_line_actual"],
                "endLine": row["target_line_end_actual"],
                "snippet": {"text": row["target_quote"]},
            })
            self.assertTrue(loc["artifactLocation"]["uri"])

    def test_out_path_and_determinism(self) -> None:
        path, _corpus, _rows = self.sarif_dir()
        out = os.path.join(self.tmp, "elsewhere.sarif.json")
        self.assertEqual(render.render_sarif(path, out_path=out), out)
        self.assertFalse(os.path.exists(os.path.join(path, "findings.sarif.json")))
        first = render.render_sarif(path)
        with open(first, "rb") as handle:
            once = handle.read()
        render.render_sarif(path)
        with open(first, "rb") as handle:
            self.assertEqual(handle.read(), once)
        with open(out, "rb") as handle:
            self.assertEqual(handle.read(), once)
        once.decode("ascii")  # written with ensure_ascii, so lone surrogates in input cannot break the file

    def test_missing_findings_raises_like_the_reports(self) -> None:
        empty = os.path.join(self.tmp, "empty")
        os.makedirs(empty)
        with self.assertRaises(FileNotFoundError):
            render.render_sarif(empty)
        with self.assertRaises(FileNotFoundError):
            render.emit_github_annotations(empty, stdout=io.StringIO())
        bad = os.path.join(self.tmp, "bad")
        _write_text(os.path.join(bad, "findings.json"), "{not json")
        with self.assertRaises(render.RenderError):
            render.render_sarif(bad)

    def test_public_symbols_are_exported(self) -> None:
        for name in ("render_sarif", "emit_github_annotations", "build_sarif", "build_github_annotations"):
            self.assertIn(name, render.__all__)
            self.assertTrue(callable(getattr(render, name)))


class SarifFilteringTests(SarifTestCase):
    def test_only_verified_quote_rows_become_results(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        self.assertEqual([row.get("verified_quote") for row in rows], [True, True, True, False, True, False])
        messages = [result["message"]["text"] for result in self.results(path)]
        self.assertEqual(messages, [rows[i]["what"] for i in (0, 1, 2, 4)])
        self.assertNotIn(RAW_FINDINGS[3]["what"], messages)

    def test_relocated_row_is_verified_and_emitted(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        self.assertEqual(rows[2]["verdict"], "relocated")
        self.assertIn(rows[2]["what"], [result["message"]["text"] for result in self.results(path)])

    def test_row_failing_the_contract_check_is_not_emitted(self) -> None:
        corpus = Corpus()
        rows = corpus.rows()
        forged = dict(rows[3])
        forged["verified_quote"] = True  # a failed row claiming a verified quote fails the frozen check
        with self.assertRaises(ValueError):
            C.validate_checked_finding_v2_invariants(forged, section_roles=corpus.roles, corpus_lines=corpus.lines)
        path = write_run_dir(os.path.join(self.tmp, "forged"), corpus, [rows[0], forged], meta=corpus.meta())
        self.assertEqual([r["message"]["text"] for r in self.results(path)], [rows[0]["what"]])
        self.assertEqual(len(render.build_github_annotations(path)), 1)

    def test_no_manifest_means_no_results(self) -> None:
        path, _corpus, _rows = self.sarif_dir(name="nomanifest", with_manifest=False)
        self.assertEqual(self.results(path), [])
        self.assertEqual(render.build_github_annotations(path), [])

    def test_no_verified_rows_gives_an_empty_result_list(self) -> None:
        corpus = Corpus()
        rows = corpus.rows()
        path, _corpus, _rows = self.sarif_dir([rows[3], rows[5]], corpus=corpus, name="none")
        log = render.build_sarif(path)
        self.assertEqual(log["runs"][0]["results"], [])
        self.assertEqual(log["version"], "2.1.0")

    def test_merged_directory_uses_the_merged_rows(self) -> None:
        path, _corpus, merged = self.merged_run()
        results = self.results(path)
        expected = [row for row in merged if row["verified_quote"] is True]
        self.assertEqual(len(results), len(expected))
        self.assertEqual([r["message"]["text"] for r in results], [row["what"] for row in expected])
        self.assertEqual(results[0]["ruleId"], SNAP["classification"])

    def test_invalid_manifest_confers_no_verified_status(self) -> None:
        # P3 review (Neon HIGH, Case A): a v2 manifest whose prefix_sha256 is a
        # placeholder fails the frozen manifest check, so it must not confer
        # VERIFIED status. The forged row below (fabricated quotes, verified_quote
        # true) fails the contract check against the real corpus; under the invalid
        # manifest it is shown as recorded only -- no VERIFIED badge, no SARIF
        # result, no GitHub annotation.
        corpus = Corpus()
        forged = corpus.checked_row(1, RAW_FINDINGS[0])
        forged["target_quote"] = "FABRICATED TARGET QUOTE NOT IN CORPUS."
        forged["authority_quote"] = "FABRICATED AUTHORITY QUOTE NOT IN CORPUS."
        with self.assertRaises(ValueError):
            C.validate_checked_finding_v2_invariants(forged, section_roles=corpus.roles, corpus_lines=corpus.lines)
        bad_manifest = dict(corpus.manifest, prefix_sha256="0" * 64)
        with self.assertRaises(ValueError):
            C.validate_manifest_v2_invariants(bad_manifest)
        path = os.path.join(self.tmp, "invalid-manifest")
        os.makedirs(path)
        _write_json(os.path.join(path, "manifest.json"), bad_manifest)
        _write_text(os.path.join(path, "corpus.prefix.md"), corpus.prefix)
        _write_text(os.path.join(path, "corpus.task.md"), corpus.task)
        _write_json(os.path.join(path, "findings.json"), [forged])
        self.assertEqual(self.results(path), [])
        self.assertEqual(render.build_github_annotations(path), [])
        self.assertNotIn("[VERIFIED:", render.build_markdown_report(path))

    def test_unvalidated_manifest_confers_no_verified_status(self) -> None:
        # P3 review (Neon HIGH, Case B): a minimal manifest-shaped dict that was
        # never validated (here with the section roles swapped) is "legacy" state,
        # not a validated v2 manifest, so its roles must not validate rows either:
        # the row is shown as recorded, with no VERIFIED badge or emission.
        corpus = Corpus()
        forged = corpus.checked_row(1, RAW_FINDINGS[0])
        forged["target_quote"] = "FABRICATED TARGET QUOTE NOT IN CORPUS."
        forged["authority_quote"] = "FABRICATED AUTHORITY QUOTE NOT IN CORPUS."
        swapped = dict(
            forged,
            target_file=SPEC, target_file_resolved=SPEC,
            authority_file=GUIDE, authority_file_resolved=GUIDE,
        )
        path = os.path.join(self.tmp, "minimal-swapped")
        os.makedirs(path)
        _write_json(os.path.join(path, "manifest.json"), {
            "sections": [{"name": "SPEC", "role": "target"}, {"name": "DOCS", "role": "authority"}]
        })
        _write_json(os.path.join(path, "findings.json"), [swapped])
        self.assertEqual(self.results(path), [])
        self.assertEqual(render.build_github_annotations(path), [])
        self.assertNotIn("[VERIFIED:", render.build_markdown_report(path))


class SarifMappingTests(SarifTestCase):
    def test_level_follows_confidence(self) -> None:
        corpus = Corpus()
        raws = []
        for confidence in ("high", "medium", "low"):
            raw = dict(RAW_FINDINGS[1])
            raw["confidence"] = confidence
            raw["what"] = f"{confidence} finding"
            raws.append(raw)
        rows = [corpus.checked_row(n, raw) for n, raw in enumerate(raws, 1)]
        path, _corpus, _rows = self.sarif_dir(rows, corpus=corpus)
        self.assertEqual([r["level"] for r in self.results(path)], ["error", "warning", "note"])

    def test_rule_id_is_snap_classification_or_the_fallback(self) -> None:
        corpus = Corpus()
        with_snap = corpus.checked_row(1, RAW_FINDINGS[0])
        other_class = dict(RAW_FINDINGS[0])
        other_class["snap_triage"] = dict(SNAP, classification=C.SNAP_CLASSIFICATIONS[-1])
        rows = [with_snap, corpus.checked_row(2, other_class), corpus.checked_row(3, RAW_FINDINGS[1])]
        path, _corpus, _rows = self.sarif_dir(rows, corpus=corpus)
        self.assertEqual(
            [r["ruleId"] for r in self.results(path)],
            ["spec_contradiction", C.SNAP_CLASSIFICATIONS[-1], "driftread/contradiction"],
        )
        self.assertIsNone(rows[2].get("snap_triage"))  # snap_triage: null counts as absent

    def test_section_prefix_is_stripped_from_uris(self) -> None:
        path, _corpus, _rows = self.sarif_dir()
        for result in self.results(path):
            self.assertEqual(result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "guide.md")
            self.assertEqual(result["relatedLocations"][0]["physicalLocation"]["artifactLocation"]["uri"], "spec.md")
            self.assertNotIn("DOCS/", json.dumps(result["locations"]))
            self.assertNotIn("SPEC/", json.dumps(result["relatedLocations"]))

    def test_uri_is_the_manifest_repo_relpath(self) -> None:
        corpus = Corpus()
        self.set_relpath(corpus, GUIDE, "docs/user guide.md")
        self.set_relpath(corpus, SPEC, "spec/protocol.md")
        path, _corpus, _rows = self.sarif_dir(corpus=corpus)
        result = self.results(path)[0]
        self.assertEqual(result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "docs/user%20guide.md")
        self.assertEqual(result["relatedLocations"][0]["physicalLocation"]["artifactLocation"]["uri"], "spec/protocol.md")

    def test_relpath_falls_back_to_the_id_without_its_section(self) -> None:
        relpaths = {"DOCS/guide.md": "docs/guide.md"}
        self.assertEqual(render._sarif_relpath("DOCS/guide.md", relpaths), "docs/guide.md")
        self.assertEqual(render._sarif_relpath("SPEC/nested/dir/spec.md", relpaths), "nested/dir/spec.md")
        self.assertEqual(render._sarif_relpath("plain.md", {}), "plain.md")
        self.assertIsNone(render._sarif_relpath(None, relpaths))
        self.assertIsNone(render._sarif_relpath("", relpaths))

    def test_related_location_carries_the_authority_side(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        verified = [row for row in rows if row.get("verified_quote") is True]
        for row, result in zip(verified, self.results(path)):
            self.assertEqual(len(result["relatedLocations"]), 1)
            related = result["relatedLocations"][0]
            self.assertEqual(related["physicalLocation"]["region"], {
                "startLine": row["authority_line_actual"],
                "endLine": row["authority_line_end_actual"],
            })
            self.assertEqual(related["message"]["text"], "Contradicted authority rule: " + row["authority_quote"])

    def test_hostile_text_survives_as_json_data(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        written = render.render_sarif(path)
        with open(written, encoding="utf-8") as handle:
            log = json.load(handle)
        texts = [r["message"]["text"] for r in log["runs"][0]["results"]]
        self.assertIn(rows[4]["what"], texts)


class GithubAnnotationTests(SarifTestCase):
    def test_one_warning_line_per_sarif_result(self) -> None:
        path, _corpus, rows = self.sarif_dir()
        buffer = io.StringIO()
        lines = render.emit_github_annotations(path, stdout=buffer)
        self.assertEqual(buffer.getvalue(), "".join(line + "\n" for line in lines))
        self.assertEqual(len(lines), len(self.results(path)))
        self.assertEqual(
            lines[0],
            "::warning file=guide.md,line=8::The guide promises 5 retries; the specification caps retries at 3."
            "%0AContradicted authority rule: The retry limit MUST be 3 attempts before the client gives up. (spec.md l.12)",
        )
        for line in lines:
            self.assertRegex(line, r"^::warning file=[^,:]+,line=\d+(,endLine=\d+)?::")
            self.assertNotIn("\n", line)
            self.assertNotIn("\r", line)

    def test_defaults_to_sys_stdout(self) -> None:
        path, _corpus, _rows = self.sarif_dir()
        saved = sys.stdout
        sys.stdout = buffer = io.StringIO()
        try:
            lines = render.emit_github_annotations(path)
        finally:
            sys.stdout = saved
        self.assertEqual(buffer.getvalue().splitlines(), lines)

    def test_end_line_is_given_for_multi_line_quotes(self) -> None:
        corpus = Corpus()
        row = corpus.checked_row(1, RAW_FINDINGS[0])
        row["target_line_end_actual"] = row["target_line_actual"] + 2
        line = render._gh_annotation(render._Row(1, "single", "validated", row), {})
        self.assertIsNotNone(line)
        self.assertTrue(str(line).startswith("::warning file=guide.md,line=8,endLine=10::"))

    def test_data_escaping(self) -> None:
        self.assertEqual(render._gh_escape_data("100%"), "100%25")
        self.assertEqual(render._gh_escape_data("a\r\nb\nc"), "a%0D%0Ab%0Ac")
        self.assertEqual(render._gh_escape_data("%0A"), "%250A")  # % first, so existing escapes are not decoded later
        self.assertEqual(render._gh_escape_data("a:b,c"), "a:b,c")  # : and , stay literal in the message

    def test_property_escaping(self) -> None:
        self.assertEqual(render._gh_escape_property("a:b,c%d\ne\rf"), "a%3Ab%2Cc%25d%0Ae%0Df")
        self.assertEqual(render._gh_escape_property("%3A"), "%253A")

    def test_escaping_end_to_end(self) -> None:
        corpus = Corpus()
        self.set_relpath(corpus, GUIDE, "docs/a:b,c%.md")
        raw = dict(RAW_FINDINGS[0])
        raw["what"] = "50% of retries, line 2:\nnext line\r\n::error::injected"
        row = corpus.checked_row(1, raw)
        path, _corpus, _rows = self.sarif_dir([row], corpus=corpus)
        lines = render.build_github_annotations(path)
        self.assertEqual(len(lines), 1)
        line = lines[0]
        self.assertTrue(line.startswith("::warning file=docs/a%3Ab%2Cc%25.md,line=8::"))
        message = line.split("::", 2)[2]
        self.assertTrue(message.startswith("50%25 of retries, line 2:%0Anext line%0D%0A::error::injected%0A"))
        self.assertNotIn("\n", line)
        self.assertEqual(line.count("\n"), 0)
        buffer = io.StringIO()
        render.emit_github_annotations(path, stdout=buffer)
        self.assertEqual(len(buffer.getvalue().splitlines()), 1)
        self.assertFalse(any(text.startswith("::error") for text in buffer.getvalue().splitlines()))
        # The SARIF log keeps the raw text; JSON does its own escaping.
        self.assertEqual(self.results(path)[0]["message"]["text"], raw["what"])

    def test_control_and_bidi_characters_are_neutralised(self) -> None:
        corpus = Corpus()
        raw = dict(RAW_FINDINGS[0])
        raw["what"] = "evil\u202eexe.md\x1b[31m red"
        row = corpus.checked_row(1, raw)
        path, _corpus, _rows = self.sarif_dir([row], corpus=corpus)
        line = render.build_github_annotations(path)[0]
        self.assertNotIn("\u202e", line)
        self.assertNotIn("\x1b", line)
        self.assertIn("evil\ufffdexe.md\ufffd[31m red", line)

    def test_every_annotation_is_a_warning(self) -> None:
        corpus = Corpus()
        raws = []
        for confidence in ("high", "medium", "low"):
            raw = dict(RAW_FINDINGS[1])
            raw["confidence"] = confidence
            raws.append(raw)
        rows = [corpus.checked_row(n, raw) for n, raw in enumerate(raws, 1)]
        path, _corpus, _rows = self.sarif_dir(rows, corpus=corpus)
        lines = render.build_github_annotations(path)
        self.assertEqual(len(lines), 3)
        self.assertTrue(all(line.startswith("::warning ") for line in lines))


if __name__ == "__main__":
    unittest.main()
