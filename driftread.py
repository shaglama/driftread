#!/usr/bin/env python3
"""driftread: read a project's whole specification, implementation and docs in ONE request to a
long-context model (SubQ Savant, 4M-token window), and list every place the docs contradict the spec.
Each finding's quotes are then checked mechanically against the corpus, so a misquote, an invented
line or a citation thousands of lines off is flagged before a person spends time on it.

Subcommands (python 3.11+, standard library only):
  build  CONFIG [--plants PLANTS] [--out DIR]   assemble DIR/corpus.md, DIR/manifest.json (and DIR/key.json)
  run    DIR [--effort low|high|max] [--max-tokens N]   one streamed request; writes DIR/out/
  check  DIR                                     verify every quote; writes DIR/report.md and DIR/findings.json
  score  DIR                                     with planted faults: which were found (reads DIR/key.json)
  merge  OUT DIR...                              union the checked findings of several runs on one corpus
  all    CONFIG [--plants P] [--out DIR] [--effort E] [--max-tokens N]   build, run, check (and score) in one go

The API key is read from $SUBQ_API_KEY, or from the file named by $SUBQ_KEY_FILE. It is never printed
or written to any file.
"""
import argparse, bisect, difflib, fnmatch, hashlib, json, os, re, subprocess, sys, time, tomllib, unicodedata
import urllib.error, urllib.request

API = os.environ.get('SUBQ_API_URL', 'https://api.subq.ai/v1/chat/completions')
MODEL = os.environ.get('SUBQ_MODEL', 'subq-savant-1.4')
BYTES_PER_TOKEN = 3.15   # measured: the example corpus, 11,386,000 bytes = 3,619,049 Savant tokens (12-12)
ROLES = ('authority', 'reference', 'target')
NEAR = 50                # a quote found within this many lines of the cited line counts as cited
MIN_QUOTE = 12           # a quote shorter than this (after normalising) proves nothing
PRICE_IN, PRICE_OUT = 0.10, 0.50   # Savant list prices, US$ per million tokens (input, output), 12-2026
WINDOW = 4_000_000       # Savant's context: prompt plus output must fit
SERVER_CAP = 1800        # seconds: SubQ ends a request at 30 minutes, silently (measured 12-14, twice at 1800.4 s)


def die(msg):
    sys.exit(f'driftread: {msg}')


def _read(path):
    with open(path, encoding='utf-8', newline='') as f:
        return f.read()


def _write(path, text):
    with open(path, 'w', encoding='utf-8', newline='') as f:
        f.write(text)


def _write_json(path, obj):
    _write(path, json.dumps(obj, indent=1, ensure_ascii=False) + '\n')


# ---------------------------------------------------------------- build

def _files_from_git(repo, commit, paths, include):
    g = ['git', '-C', repo, '--no-optional-locks']
    full = subprocess.run(g + ['rev-parse', commit], capture_output=True, text=True, check=True).stdout.strip()
    names = subprocess.run(g + ['ls-tree', '-r', '--name-only', full, '--'] + paths,
                           capture_output=True, text=True, check=True).stdout.split('\n')
    out = []
    for name in sorted(n for n in names if n):
        if include and not any(fnmatch.fnmatch(name, p) for p in include):
            continue
        out.append((name, subprocess.run(g + ['show', f'{full}:{name}'], capture_output=True, check=True).stdout))
    return full, out


def _files_from_dir(root, paths, include, exclude):
    out = []
    for p in paths or ['.']:
        base = os.path.join(root, p)
        if os.path.isfile(base):
            cands = [base]
        else:
            cands = []
            for d, dirs, files in os.walk(base):
                dirs[:] = sorted(x for x in dirs if not x.startswith('.')
                                 and os.path.abspath(os.path.join(d, x)) not in exclude)
                cands += [os.path.join(d, f) for f in files]
        for f in sorted(cands):
            name = os.path.relpath(f, root)
            if os.path.abspath(f) in exclude or os.path.basename(f) in ('key.json', 'corpus.md'):
                continue   # never let an answer key or an earlier corpus into the prompt
            if include and not any(fnmatch.fnmatch(name, pat) for pat in include):
                continue
            with open(f, 'rb') as fh:
                out.append((name, fh.read()))
    return None, out


def _apply_plants(text, fid, plants, key):
    """Plant every fault aimed at this file. Positions come from the ORIGINAL text; the plants are applied
    from the bottom up, and each key line is computed in the planted text, so it is the line the model sees."""
    spots = []
    for i, p in enumerate(plants):
        if p['file'] != fid:
            continue
        if text.count(p['find']) != 1:
            die(f"plant {i}: 'find' must occur exactly once in {fid} (found {text.count(p['find'])})")
        spots.append((text.index(p['find']), i, p))
    spots.sort()
    for a, b in zip(spots, spots[1:]):
        if a[0] + len(a[2]['find']) > b[0]:
            die(f"plants {a[1]} and {b[1]} overlap in {fid}")
    new = text
    for pos, i, p in reversed(spots):
        new = new[:pos] + p['replace'] + new[pos + len(p['find']):]
    shift = 0
    for pos, i, p in spots:
        key.append({'file': fid, 'line': new[:pos + shift].count('\n') + 1, 'planted': p['replace'],
                    'true': p['find'], 'note': p.get('note', '')})
        shift += len(p['replace']) - len(p['find'])
    return new, {i for _, i, _ in spots}


def build(args):
    cfg = tomllib.loads(_read(args.config))
    plants = tomllib.loads(_read(args.plants)).get('plant', []) if args.plants else []
    out_dir = args.out or os.path.splitext(args.config)[0] + '-run'
    os.makedirs(out_dir, exist_ok=True)
    exclude = {os.path.abspath(out_dir)} | ({os.path.abspath(args.plants)} if args.plants else set())
    here = os.path.dirname(os.path.abspath(args.config))   # a relative path is relative to the config file
    sections, manifest, key, used = [], {'title': cfg.get('title', ''), 'sections': []}, [], set()
    for sec in cfg['section']:
        role = sec.get('role')
        if role not in ROLES:
            die(f"section {sec.get('name')}: role must be one of {ROLES}")
        src = os.path.join(here, os.path.expanduser(sec.get('git') or sec['dir']))
        if 'git' in sec:
            commit, files = _files_from_git(src, sec['commit'], sec.get('paths', []), sec.get('include', []))
        else:
            commit, files = _files_from_dir(src, sec.get('paths', []), sec.get('include', []), exclude)
        body, mfiles, skipped = [], [], 0
        for name, blob in files:
            try:
                text = blob.decode('utf-8')
            except UnicodeDecodeError:
                skipped += 1
                continue
            text = text.replace('\r\n', '\n').replace('\r', '\n')
            fid = f"{sec['name']}/{name}"
            if any(p['file'] == fid for p in plants):
                if role != 'target':
                    die(f'a plant aims at {fid}, which is not in a target section')
                text, hit = _apply_plants(text, fid, plants, key)
                used |= hit
            lines = text.split('\n')
            if lines and lines[-1] == '':
                lines.pop()
            body.append(f'===== FILE: {fid} =====\n' + ''.join(f'{n}: {l}\n' for n, l in enumerate(lines, 1)) + '\n')
            mfiles.append({'file': fid, 'lines': len(lines), 'sha256': hashlib.sha256(text.encode()).hexdigest()})
        sections.append((sec, body))
        manifest['sections'].append({'name': sec['name'], 'role': role,
                                     'source': sec.get('url') or sec.get('git') or sec.get('dir'),
                                     'commit': commit, 'files': mfiles, 'skipped_binary': skipped})
    missing = sorted(set(range(len(plants))) - used)
    if missing:
        die(f'plants whose file is not in the corpus: {missing}')

    def names(role):
        return ', '.join(s['name'] for s, _ in sections if s['role'] == role)
    pre = [cfg.get('intro', '').strip(), '',
           'Below are sets of files. Every line is prefixed with its line number. The sets are:']
    for s, _ in sections:
        what = {'authority': 'AUTHORITY: the final word',
                'reference': 'REFERENCE: supporting evidence only; where it and an AUTHORITY set differ, the AUTHORITY wins',
                'target': 'UNDER REVIEW'}[s['role']]
        pre.append(f"- {s['name']} ({what}): {s.get('describe', '').strip()}")
    task = cfg.get('task') or (
        f"TASK: find every claim in the UNDER REVIEW set ({names('target')}) that an AUTHORITY set "
        f"({names('authority')}) contradicts, or that states as fact something the AUTHORITY does not support. "
        "Ignore style, tone and omissions; report only claims that are wrong or unsupported. If a claim depends "
        "on behaviour the AUTHORITY doesn't settle, don't report it.")
    fmt = ("ANSWER FORMAT: reply with one JSON array and nothing else, most serious finding first, at most "
           f"{cfg.get('max_findings', 30)} findings. Each element is an object with these keys:\n"
           '  "target_file", "target_line" (integer), "target_quote" (the exact words, copied from that line),\n'
           '  "authority_file", "authority_line" (integer), "authority_quote" (the exact words),\n'
           '  "what" (one sentence on what is wrong), "confidence" ("high", "medium" or "low").\n'
           "File names are exactly as in the ===== FILE: ... ===== headers. Quote exactly, without the line-number "
           "prefix; a finding without both quotes doesn't count. If you find nothing, reply [].")
    head = '\n'.join(pre) + '\n\n' + task + '\n\n' + fmt + '\n\n'
    corpus = head + ''.join(f"##### {s['name']} #####\n\n" + ''.join(body) for s, body in sections) \
        + '##### END #####\n\n' + task + '\n\n' + fmt + '\n'
    _write(os.path.join(out_dir, 'corpus.md'), corpus)
    manifest['corpus_bytes'] = len(corpus.encode())
    manifest['corpus_sha256'] = hashlib.sha256(corpus.encode()).hexdigest()
    manifest['est_tokens'] = round(manifest['corpus_bytes'] / BYTES_PER_TOKEN)
    manifest['plants'] = len(key)
    _write_json(os.path.join(out_dir, 'manifest.json'), manifest)
    if key:
        _write_json(os.path.join(out_dir, 'key.json'), key)
    nfiles = sum(len(s['files']) for s in manifest['sections'])
    print(f"{out_dir}: {nfiles} files, {manifest['corpus_bytes']:,} bytes, about {manifest['est_tokens']:,} tokens"
          + (f", {len(key)} PLANTED faults (key in key.json, never sent; this corpus is for measuring, "
             "not for a real review)" if key else ''))
    print(_estimate(manifest['est_tokens']))
    return out_dir


def _estimate(tokens):
    """What a run of this corpus will cost and whether it fits, before anything is sent."""
    cin = tokens / 1e6 * PRICE_IN
    hi = 120_000 / 1e6 * PRICE_OUT   # the most output we measured at low effort, on 3.6M tokens (57K to 108K)
    msg = (f"estimate: input about ${cin:.2f} at list price (${PRICE_IN:.2f}/M); output depends on how long the "
           f"model reasons, at most about ${hi:.2f} at low effort in our runs; so at most about ${cin + hi:.2f} "
           "a run. Savant's own token count is the real one.")
    if tokens > WINDOW - 200_000:
        msg += (f"\nWARNING: about {tokens:,} tokens leaves under 200K of the {WINDOW:,}-token window for the "
                "answer and its reasoning. Trim the corpus.")
    elif tokens > 2_500_000:
        msg += (f"\nnote: at this size a reading takes about 12 to 27 minutes, and SubQ ends any request at "
                f"{SERVER_CAP // 60} minutes. In our runs at 3.6M tokens only low effort finished reliably.")
    return msg


# ---------------------------------------------------------------- run

def _key():
    if os.environ.get('SUBQ_API_KEY'):
        return os.environ['SUBQ_API_KEY'].strip()
    f = os.environ.get('SUBQ_KEY_FILE')
    if f:
        return _read(os.path.expanduser(f)).strip()
    die('set SUBQ_API_KEY, or SUBQ_KEY_FILE to a file holding the key')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):   # never carry the Authorization header to another location
        return None


def run(args):
    if not API.startswith('https://'):
        die(f'SUBQ_API_URL must be https: {API}')
    key = _key()
    prompt = _read(os.path.join(args.dir, 'corpus.md'))
    out = os.path.join(args.dir, 'out')
    os.makedirs(out, exist_ok=True)
    body = {'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}], 'stream': True,
            'stream_options': {'include_usage': True}, 'reasoning_effort': args.effort}
    if args.max_tokens:   # SubQ's advice: leave it out, or set it high, so reasoning can't use up the answer's room
        body['max_tokens'] = args.max_tokens
    req = urllib.request.Request(API, data=json.dumps(body).encode(),
                                 headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(_NoRedirect)
    t0 = time.time()
    text, usage, finish, model, done, events, reasoning_chars, error = [], None, None, None, False, 0, 0, None
    try:
        with opener.open(req, timeout=900) as r:   # per read; the answer comes in one burst at the end
            for raw in r:
                line = raw.decode('utf-8', errors='replace').strip()
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if data == '[DONE]':
                    done = True
                    break
                try:
                    ev = json.loads(data)
                except json.JSONDecodeError:
                    continue
                events += 1
                model = ev.get('model') or model
                usage = ev.get('usage') or usage
                for ch in ev.get('choices') or []:
                    d = ch.get('delta') or {}
                    reasoning_chars += len(d.get('reasoning') or '')
                    if d.get('content'):
                        text.append(d['content'])
                    finish = ch.get('finish_reason') or finish
    except urllib.error.HTTPError as e:
        error = f"HTTP {e.code}: {e.read().decode(errors='replace')[:2000].replace(key, '<key>')}"
    except Exception as e:   # a reset or timeout mid-stream: keep what arrived
        error = f'{type(e).__name__}: {str(e).replace(key, "<key>")[:500]}'
    answer = ''.join(text)
    _write(os.path.join(out, 'answer.md'), answer)
    meta = {'model': model or MODEL, 'effort': args.effort, 'max_tokens': args.max_tokens, 'usage': usage,
            'seconds': round(time.time() - t0, 1), 'finish_reason': finish, 'done_seen': done, 'events': events,
            'reasoning_chars': reasoning_chars, 'corpus_sha256': hashlib.sha256(prompt.encode()).hexdigest(),
            'error': error}
    _write_json(os.path.join(out, 'meta.json'), meta)
    u = usage or {}
    print(f"{meta['model']}: {meta['seconds']} s, finish {finish}, [DONE] {'seen' if done else 'MISSING'}, "
          f"prompt {u.get('prompt_tokens')}, output {u.get('completion_tokens')}" + (f'; {error}' if error else ''))
    why = _diagnose(meta, answer)
    if why:
        print(why)
        meta['diagnosis'] = why
        _write_json(os.path.join(out, 'meta.json'), meta)
    if error or why:
        sys.exit(1)


def _diagnose(meta, answer):
    """Say plainly why a run gave no usable answer; None when it ended normally."""
    if meta.get('error'):
        return None   # already printed
    if meta.get('finish_reason') == 'length' and not answer.strip():
        return 'no answer: the reasoning used all the output room. Re-run without --max-tokens, or higher.'
    if not meta.get('done_seen') and not meta.get('finish_reason'):
        secs = meta.get('seconds') or 0
        if secs >= SERVER_CAP - 5:
            return (f'CUT: the stream ended after {secs} s with no finish reason, no [DONE] and no error. That is '
                    f"SubQ's {SERVER_CAP // 60}-minute limit per request. Use a lower effort, or a smaller corpus.")
        return (f'CUT: the stream ended after {secs} s with no finish reason and no [DONE]. The answer, if any, '
                'is incomplete; run it again.')
    return None


# ---------------------------------------------------------------- check

_DASHES = dict.fromkeys(map(ord, '‐‑‒–—―−'), '-')


def _norm(s, loose=False):
    s = unicodedata.normalize('NFKC', s or '').translate(_DASHES)
    s = s.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    s = s.replace('…', '...')
    if loose:
        s = re.sub(r'[`*_]', '', s)
    return re.sub(r'\s+', ' ', s).strip()


class _File:
    """One corpus file, normalised once, searchable across line breaks."""
    def __init__(self, lines):
        self.lines = lines
        self.text, self.starts = {}, {}
        for loose in (False, True):
            parts, starts, pos = [], [], 0
            for l in lines:
                n = _norm(l, loose)
                starts.append(pos)
                parts.append(n)
                pos += len(n) + 1
            self.text[loose], self.starts[loose] = ' '.join(parts), starts

    def find(self, quote, loose):
        q = _norm(quote, loose)
        hits, i = [], self.text[loose].find(q) if q else -1
        while i >= 0 and len(hits) < 1000:
            hits.append(bisect.bisect_right(self.starts[loose], i))   # 1-based line of the match's start
            i = self.text[loose].find(q, i + 1)
        return hits


def _load(dir_):
    files, cur = {}, None
    with open(os.path.join(dir_, 'corpus.md'), encoding='utf-8', newline='') as f:
        for line in f:
            line = line.rstrip('\n')
            m = re.match(r'===== FILE: (.*) =====$', line)
            if m:
                cur = files.setdefault(m.group(1), [])
                continue
            if line.startswith('##### '):
                cur = None
                continue
            if cur is not None:
                m = re.match(r'(\d+): (.*)$', line, re.S)
                if m and int(m.group(1)) == len(cur) + 1:
                    cur.append(m.group(2))
    return {k: _File(v) for k, v in files.items()}


def _as_int(v):
    try:
        return int(v)
    except (TypeError, ValueError):
        return None


def _candidates(files, name):
    name = (name or '').strip().strip('/')
    if not name:
        return []
    if name in files:
        return [name]
    want = [c.lower() for c in name.split('/')]
    out = []
    for f in files:
        have = [c.lower() for c in f.split('/')]
        if have[-len(want):] == want:
            out.append(f)
        elif len(want) == 1 and '.' not in want[0] and os.path.splitext(have[-1])[0] == want[0]:
            out.append(f)   # "DECISIONS" for DECISIONS.md
        elif len(want) > 1 and have[0] == want[0] and have[-1] == want[-1]:
            out.append(f)   # "SPECIFICATION/DECISIONS.md" for SPECIFICATION/meta/specs/DECISIONS.md
    return out


def _locate(files, fname, line, quote):
    """-> dict(status, line, file, how). status: exact (within 3 lines of the cited line), near (within NEAR),
    far (in the file, further off), not found, too short, no such file, ambiguous file. how: 'loose' (matched only
    with backticks and emphasis ignored) and/or 'file by quote' (the name didn't resolve; the quote did, uniquely)."""
    q = re.sub(r'^\s*\d+:\s', '', quote or '')
    if len(_norm(q)) < MIN_QUOTE:
        return {'status': 'too short', 'line': None, 'file': fname, 'how': ''}
    cands, how = _candidates(files, fname), ''
    if len(cands) != 1:
        pool = cands or list(files)
        hits = [f for f in pool if files[f].find(q, False) or files[f].find(q, True)]
        if len(hits) != 1:
            return {'status': 'ambiguous file' if cands else 'no such file', 'line': None, 'file': fname, 'how': ''}
        cands, how = hits, 'file by quote'
    f = cands[0]
    for loose in (False, True):
        hits = files[f].find(q, loose)
        if hits:
            best = min(hits, key=lambda h: abs(h - line)) if line is not None else hits[0]
            off = abs(best - line) if line is not None else None
            status = 'exact' if off is not None and off <= 3 else 'near' if off is not None and off <= NEAR else 'far'
            return {'status': status, 'line': best, 'file': f,
                    'how': ', '.join(x for x in (how, 'loose' if loose else '') if x)}
    return {'status': 'not found', 'line': None, 'file': f, 'how': how}


def _parse(answer):
    a = answer.strip()
    dec = json.JSONDecoder()
    for m in re.finditer(r'\[', a):
        try:
            obj, _ = dec.raw_decode(a, m.start())
        except json.JSONDecodeError:
            continue
        if isinstance(obj, list):
            return obj
    raise ValueError('no JSON array in the answer')


def check(args):
    files = _load(args.dir)
    man = json.loads(_read(os.path.join(args.dir, 'manifest.json')))
    roles = {s['name']: s['role'] for s in man['sections']}
    meta = json.loads(_read(os.path.join(args.dir, 'out', 'meta.json')))
    if meta.get('corpus_sha256') and meta['corpus_sha256'] != man['corpus_sha256']:
        die('out/meta.json was made from a different corpus than manifest.json describes')
    try:
        found = _parse(_read(os.path.join(args.dir, 'out', 'answer.md')))
    except ValueError as e:
        die(f'could not read the answer as JSON ({e}); see out/answer.md')
    rows = []
    for n, f in enumerate(found, 1):
        if not isinstance(f, dict):
            rows.append({'n': n, 'raw': f, 'cited': False, 'problem': 'not an object'})
            continue
        tl, al = _as_int(f.get('target_line')), _as_int(f.get('authority_line'))
        t = _locate(files, f.get('target_file'), tl, f.get('target_quote'))
        a = _locate(files, f.get('authority_file'), al, f.get('authority_quote'))
        problems = []
        for side, loc, want in (('target', t, 'target'), ('authority', a, 'authority')):
            if loc['status'] not in ('exact', 'near'):
                problems.append(f"{side} quote {loc['status']}"
                                + (f" (it is at l.{loc['line']})" if loc['status'] == 'far' else ''))
            sec = (loc['file'] or '').split('/', 1)[0]
            if loc['status'] in ('exact', 'near', 'far') and roles.get(sec) != want:
                problems.append(f"{side} is in {sec}, a {roles.get(sec)} section")
        rows.append({**f, 'n': n, 'target_line': tl, 'authority_line': al,
                     'target_check': t['status'], 'target_line_actual': t['line'], 'target_file_resolved': t['file'],
                     'target_how': t['how'], 'authority_check': a['status'], 'authority_line_actual': a['line'],
                     'authority_file_resolved': a['file'], 'authority_how': a['how'],
                     'cited': not problems, 'problems': problems})
    _write_json(os.path.join(args.dir, 'findings.json'), rows)
    u = meta.get('usage') or {}
    ok = sum(r['cited'] for r in rows)
    rep = [f"# driftread report: {man.get('title', '')}", '']
    if man.get('plants'):
        rep += [f"**This corpus has {man['plants']} PLANTED faults: it measures recall; it is not a real review.**", '']
    rep += [f"Corpus: {sum(len(s['files']) for s in man['sections'])} files, {man['corpus_bytes']:,} bytes; "
            f"model {meta.get('model')}, effort {meta.get('effort', 'not recorded')}: {u.get('prompt_tokens')} "
            f"prompt tokens, {u.get('completion_tokens')} output tokens, {meta.get('seconds')} s.", '',
            *[f"- {s['name']} ({s['role']}): {s['source']}" + (f" @ {s['commit'][:12]}" if s['commit'] else '')
              + f", {len(s['files'])} files" for s in man['sections']], '',
            f"**{len(rows)} findings: {ok} cited (both quotes found within {NEAR} lines of the cited lines, each in "
            f"the right kind of section), {len(rows) - ok} not.** Cited means the quotes are real and where the model "
            "said; it doesn't mean the finding is right. Each still needs a person, or a test, to decide.", '']
    for r in rows:
        if 'problem' in r:
            rep += [f"## {r['n']}. [NOT CHECKED] {r['problem']}: {json.dumps(r['raw'], ensure_ascii=False)[:300]}", '']
            continue
        mark = 'cited' if r['cited'] else 'CHECK FAILED: ' + '; '.join(r['problems'])
        rep += [f"## {r['n']}. [{mark}] {r.get('target_file')} l.{r['target_line']} ({r.get('confidence')})", '',
                f"{r.get('what', '')}", '']
        for side in ('target', 'authority'):
            st, act, fr = r[f'{side}_check'], r[f'{side}_line_actual'], r[f'{side}_file_resolved']
            label = 'under review' if side == 'target' else 'authority'
            moved = act and (act != r[side + '_line'] or fr != r.get(side + '_file'))
            rep.append(f"- {label}, {r.get(side + '_file')} l.{r[side + '_line']}: \"{r.get(side + '_quote')}\": {st}"
                       + (f" (found at {fr} l.{act})" if moved else '')
                       + (f" [{r[side + '_how']}]" if r[side + '_how'] else ''))
            if act and fr in files:
                rep.append(f"  - corpus l.{act}: `{files[fr].lines[act - 1][:300]}`")
        rep.append('')
    _write(os.path.join(args.dir, 'report.md'), '\n'.join(rep))
    print(f'{len(rows)} findings, {ok} cited; report.md written'
          + (f' (a corpus with {man["plants"]} PLANTED faults)' if man.get('plants') else ''))


# ---------------------------------------------------------------- score

def _overlaps(quote, planted):
    a, b = _norm(quote, True), _norm(planted, True)
    m = difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match(0, len(a), 0, len(b))
    return m.size >= min(len(b), 10)


def score(args):
    """A plant is found when a finding's under-review quote is located within 2 lines of the plant AND
    overlaps the planted text. A finding counts for one plant at most."""
    key = json.loads(_read(os.path.join(args.dir, 'key.json')))
    rows = [r for r in json.loads(_read(os.path.join(args.dir, 'findings.json'))) if 'problem' not in r]
    used, nfound = set(), 0
    print(f'{len(key)} planted faults:')
    for k in key:
        hits = [r for r in rows if r['n'] not in used and r['target_file_resolved'] == k['file']
                and r['target_line_actual'] and abs(r['target_line_actual'] - k['line']) <= 2
                and _overlaps(r.get('target_quote'), k['planted'])]
        if hits:
            nfound += 1
            used.add(hits[0]['n'])
        print(f"  {'FOUND' if hits else 'missed'}  {k['file']} l.{k['line']}"
              + (f"  (finding {hits[0]['n']}{'' if hits[0]['cited'] else ', but its check failed'})" if hits else ''))
    others = [r for r in rows if r['n'] not in used]
    print(f'found {nfound} of {len(key)} planted; other findings: {len(others)} '
          '(each needs checking: real drift, or a false claim)')


# ---------------------------------------------------------------- merge

def merge(args):
    """Union the checked findings of several runs on the same corpus; a finding seen in more runs comes first.
    Two findings join only if they come from different runs, name the same file and sit within 2 lines."""
    shas = set()
    for d in args.dirs:
        man = json.loads(_read(os.path.join(d, 'manifest.json')))
        shas.add(man['corpus_sha256'])
        m = os.path.join(d, 'out', 'meta.json')
        if os.path.exists(m) and json.loads(_read(m)).get('corpus_sha256') not in (None, man['corpus_sha256']):
            die(f'{d}: its answer was made from a different corpus than its manifest describes')
    if len(shas) != 1:
        die('merge runs on the same corpus only (corpus_sha256 differs)')
    os.makedirs(args.out, exist_ok=True)
    groups = []
    for d in args.dirs:
        for r in json.loads(_read(os.path.join(d, 'findings.json'))):
            if 'problem' in r:
                continue
            line = r['target_line_actual'] or r.get('target_line')
            for g in groups:
                if d in g['runs']:
                    continue
                gl = g['members'][0]['target_line_actual'] or g['members'][0].get('target_line')
                if g['file'] == r['target_file_resolved'] and line and gl and abs(line - gl) <= 2:
                    g['runs'].append(d)
                    g['members'].append(r)
                    break
            else:
                groups.append({'file': r['target_file_resolved'], 'runs': [d], 'members': [r]})
    for g in groups:
        g['cited_in'] = sum(m['cited'] for m in g['members'])
    groups.sort(key=lambda g: (-len(g['runs']), -g['cited_in']))
    flat = []
    for n, g in enumerate(groups, 1):
        best = next((m for m in g['members'] if m['cited']), g['members'][0])
        flat.append({**best, 'n': n, 'file': g['file'], 'runs': [os.path.basename(os.path.normpath(d)) for d in g['runs']],
                     'cited_in': g['cited_in'], 'cited': g['cited_in'] > 0, 'members': g['members']})
    _write_json(os.path.join(args.out, 'findings.json'), flat)
    key = os.path.join(args.dirs[0], 'key.json')
    if os.path.exists(key):
        _write(os.path.join(args.out, 'key.json'), _read(key))
    rep = [f'# driftread: {len(args.dirs)} runs merged', '',
           f'{len(flat)} distinct findings; {sum(g["cited"] for g in flat)} cited in at least one run.', '']
    for g in flat:
        rep += [f"## {g['n']}. {g['file']} l.{g['target_line_actual'] or g.get('target_line')}: "
                f"in {len(g['runs'])} of {len(args.dirs)} runs, cited in {g['cited_in']}", '', g.get('what', ''), '']
        for m, d in zip(g['members'], g['runs']):
            far = m['authority_check'] in ('near', 'far')
            rep.append(f"- {d}: target l.{m.get('target_line')} ({m['target_check']}), authority "
                       f"{m.get('authority_file')} l.{m.get('authority_line')} ({m['authority_check']}"
                       + (f", at l.{m['authority_line_actual']}" if far else '') + ')')
        rep.append('')
    _write(os.path.join(args.out, 'report.md'), '\n'.join(rep))
    print(f'{len(flat)} distinct findings from {len(args.dirs)} runs; report.md written')


def all_(args):
    """build, run, check and (with plants) score, stopping at the first step that fails."""
    args.dir = build(args)
    run(args)
    check(args)
    if args.plants:
        score(args)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest='cmd', required=True)
    b = sub.add_parser('build'); b.add_argument('config'); b.add_argument('--plants'); b.add_argument('--out')
    r = sub.add_parser('run'); r.add_argument('dir')
    r.add_argument('--effort', default='low', choices=['low', 'high', 'max'])
    r.add_argument('--max-tokens', type=int, default=None)
    c = sub.add_parser('check'); c.add_argument('dir')
    s = sub.add_parser('score'); s.add_argument('dir')
    m = sub.add_parser('merge'); m.add_argument('out'); m.add_argument('dirs', nargs='+')
    al = sub.add_parser('all'); al.add_argument('config'); al.add_argument('--plants'); al.add_argument('--out')
    al.add_argument('--effort', default='low', choices=['low', 'high', 'max'])
    al.add_argument('--max-tokens', type=int, default=None)
    a = ap.parse_args()
    {'build': build, 'run': run, 'check': check, 'score': score, 'merge': merge, 'all': all_}[a.cmd](a)


if __name__ == '__main__':
    main()
