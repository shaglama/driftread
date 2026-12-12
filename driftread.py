#!/usr/bin/env python3
"""driftread: read a project's whole specification, implementation and docs in ONE request to a
long-context model (SubQ Savant, 4M-token window), and list every place the docs contradict the spec.
Each finding's quotes are then checked mechanically against the corpus, so a misquote or an invented
line is flagged before a person spends time on it.

Subcommands (python 3.11+, standard library only):
  build  CONFIG [--plants PLANTS] [--out DIR]   assemble DIR/corpus.md, DIR/manifest.json (and DIR/key.json)
  run    DIR [--effort low|high|max] [--max-tokens N]   one streamed request; writes DIR/out/
  check  DIR                                     verify every quote; writes DIR/report.md and DIR/findings.json
  score  DIR                                     with planted faults: which were found (reads DIR/key.json)
  merge  OUT DIR...                              union the checked findings of several runs on one corpus

The API key is read from $SUBQ_API_KEY, or from the file named by $SUBQ_KEY_FILE. It is never printed.
"""
import argparse, fnmatch, hashlib, json, os, re, subprocess, sys, time, tomllib, urllib.error, urllib.request

API = os.environ.get('SUBQ_API_URL', 'https://api.subq.ai/v1/chat/completions')
MODEL = os.environ.get('SUBQ_MODEL', 'subq-savant-1.4')
BYTES_PER_TOKEN = 3.16   # measured: 10,584,627 bytes counted as 3,352,281 Savant tokens (12-07)
ROLES = ('authority', 'reference', 'target')


# ---------------------------------------------------------------- build

def _files_from_git(repo, commit, paths, include):
    g = ['git', '-C', os.path.expanduser(repo), '--no-optional-locks']
    full = subprocess.run(g + ['rev-parse', commit], capture_output=True, text=True, check=True).stdout.strip()
    names = subprocess.run(g + ['ls-tree', '-r', '--name-only', full, '--'] + paths,
                           capture_output=True, text=True, check=True).stdout.split('\n')
    out = []
    for name in sorted(n for n in names if n):
        if include and not any(fnmatch.fnmatch(name, p) for p in include):
            continue
        blob = subprocess.run(g + ['show', f'{full}:{name}'], capture_output=True, check=True).stdout
        out.append((name, blob))
    return full, out


def _files_from_dir(root, paths, include):
    root = os.path.expanduser(root)
    out = []
    for p in paths or ['.']:
        base = os.path.join(root, p)
        if os.path.isfile(base):
            cands = [base]
        else:
            cands = []
            for d, dirs, files in os.walk(base):
                dirs[:] = sorted(x for x in dirs if not x.startswith('.'))
                cands += [os.path.join(d, f) for f in files]
        for f in sorted(cands):
            name = os.path.relpath(f, root)
            if include and not any(fnmatch.fnmatch(name, pat) for pat in include):
                continue
            out.append((name, open(f, 'rb').read()))
    return None, out


def build(args):
    cfg = tomllib.load(open(args.config, 'rb'))
    plants = tomllib.load(open(args.plants, 'rb')).get('plant', []) if args.plants else []
    out_dir = args.out or os.path.splitext(args.config)[0] + '-run'
    os.makedirs(out_dir, exist_ok=True)
    sections, manifest, key = [], {'title': cfg.get('title', ''), 'sections': []}, []
    used = set()
    for sec in cfg['section']:
        role = sec['role']
        assert role in ROLES, f"role must be one of {ROLES}: {role}"
        here = os.path.dirname(os.path.abspath(args.config))   # a relative path is relative to the config file
        src = os.path.join(here, os.path.expanduser(sec.get('git') or sec['dir']))
        if 'git' in sec:
            commit, files = _files_from_git(src, sec['commit'], sec.get('paths', []), sec.get('include', []))
        else:
            commit, files = _files_from_dir(src, sec.get('paths', []), sec.get('include', []))
        body, mfiles, skipped = [], [], 0
        for name, blob in files:
            try:
                text = blob.decode('utf-8')
            except UnicodeDecodeError:
                skipped += 1
                continue
            fid = f"{sec['name']}/{name}"
            for i, p in enumerate(plants):
                if p['file'] == fid:
                    assert role == 'target', f'plant {i} is not in a target section: {fid}'
                    assert text.count(p['find']) == 1, f"plant {i}: 'find' must occur exactly once in {fid}"
                    line = text[:text.index(p['find'])].count('\n') + 1
                    text = text.replace(p['find'], p['replace'])
                    key.append({'file': fid, 'line': line, 'planted': p['replace'], 'true': p['find'],
                                'note': p.get('note', '')})
                    used.add(i)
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
    assert not missing, f'plants whose file is not in the corpus: {missing}'

    def lst(role):
        return [s for s, _ in sections if s['role'] == role]
    pre = [cfg.get('intro', '').strip(), '',
           'Below are sets of files. Every line is prefixed with its line number. The sets are:']
    for s, _ in sections:
        what = {'authority': 'AUTHORITY: the final word',
                'reference': 'REFERENCE: supporting evidence only; where it and an AUTHORITY set differ, the AUTHORITY wins',
                'target': 'UNDER REVIEW'}[s['role']]
        pre.append(f"- {s['name']} ({what}): {s.get('describe', '').strip()}")
    task = cfg.get('task') or (
        f"TASK: find every claim in the UNDER REVIEW set ({', '.join(x['name'] for x in lst('target'))}) that an "
        f"AUTHORITY set ({', '.join(x['name'] for x in lst('authority'))}) contradicts, or that states as fact "
        "something the AUTHORITY does not support. Ignore style, tone and omissions; report only claims that are "
        "wrong or unsupported. If a claim depends on behaviour the AUTHORITY doesn't settle, don't report it.")
    fmt = ("ANSWER FORMAT: reply with one JSON array and nothing else, most serious finding first, at most "
           f"{cfg.get('max_findings', 30)} findings. Each element is an object with these keys:\n"
           '  "target_file", "target_line" (integer), "target_quote" (the exact words, copied from that line),\n'
           '  "authority_file", "authority_line" (integer), "authority_quote" (the exact words),\n'
           '  "what" (one sentence on what is wrong), "confidence" ("high", "medium" or "low").\n'
           "File names are exactly as in the ===== FILE: ... ===== headers. Quote exactly, without the line-number "
           "prefix; a finding without both quotes doesn't count. If you find nothing, reply [].")
    head = '\n'.join(pre) + '\n\n' + task + '\n\n' + fmt + '\n\n'
    parts = [head]
    for s, body in sections:
        parts.append(f"##### {s['name']} #####\n\n" + ''.join(body))
    parts.append('##### END #####\n\n' + task + '\n\n' + fmt + '\n')
    corpus = ''.join(parts)
    open(os.path.join(out_dir, 'corpus.md'), 'w').write(corpus)
    manifest['corpus_bytes'] = len(corpus.encode())
    manifest['corpus_sha256'] = hashlib.sha256(corpus.encode()).hexdigest()
    manifest['est_tokens'] = round(manifest['corpus_bytes'] / BYTES_PER_TOKEN)
    manifest['plants'] = len(key)
    json.dump(manifest, open(os.path.join(out_dir, 'manifest.json'), 'w'), indent=1)
    if key:
        json.dump(key, open(os.path.join(out_dir, 'key.json'), 'w'), indent=1)
    nfiles = sum(len(s['files']) for s in manifest['sections'])
    print(f"{out_dir}: {nfiles} files, {manifest['corpus_bytes']:,} bytes, about {manifest['est_tokens']:,} tokens"
          + (f", {len(key)} planted faults (key in key.json; don't show it to the model)" if key else ''))


# ---------------------------------------------------------------- run

def _key():
    if os.environ.get('SUBQ_API_KEY'):
        return os.environ['SUBQ_API_KEY'].strip()
    f = os.environ.get('SUBQ_KEY_FILE')
    if f:
        return open(os.path.expanduser(f)).read().strip()
    sys.exit('set SUBQ_API_KEY, or SUBQ_KEY_FILE to a file holding the key')


def run(args):
    key = _key()
    prompt = open(os.path.join(args.dir, 'corpus.md')).read()
    out = os.path.join(args.dir, 'out')
    os.makedirs(out, exist_ok=True)
    req_body = {'model': MODEL, 'messages': [{'role': 'user', 'content': prompt}], 'stream': True,
                'stream_options': {'include_usage': True}, 'reasoning_effort': args.effort}
    if args.max_tokens:   # SubQ's advice: leave it out, or set it high, so reasoning can't use up the answer's room
        req_body['max_tokens'] = args.max_tokens
    req = urllib.request.Request(API, data=json.dumps(req_body).encode(),
                                 headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
    t0 = time.time()
    text, usage, finish, model, done, events, reasoning_chars = [], None, None, None, False, 0, 0
    try:
        with urllib.request.urlopen(req, timeout=900) as r:   # per read; the answer comes in one burst at the end
            for raw in r:
                line = raw.decode(errors='replace').strip()
                if not line.startswith('data:'):
                    continue
                data = line[5:].strip()
                if data == '[DONE]':
                    done = True
                    break
                events += 1
                ev = json.loads(data)
                model = ev.get('model') or model
                usage = ev.get('usage') or usage
                for ch in ev.get('choices') or []:
                    d = ch.get('delta') or {}
                    reasoning_chars += len(d.get('reasoning') or '')
                    if d.get('content'):
                        text.append(d['content'])
                    finish = ch.get('finish_reason') or finish
    except urllib.error.HTTPError as e:
        msg = e.read().decode(errors='replace')[:2000].replace(key, '<key>')
        json.dump({'error': e.code, 'body': msg, 'seconds': round(time.time() - t0, 1)},
                  open(os.path.join(out, 'meta.json'), 'w'), indent=1)
        sys.exit(f'HTTP {e.code}: {msg[:400]}')
    answer = ''.join(text)
    open(os.path.join(out, 'answer.md'), 'w').write(answer)
    meta = {'model': model, 'effort': args.effort, 'max_tokens': args.max_tokens, 'usage': usage,
            'seconds': round(time.time() - t0, 1), 'finish_reason': finish, 'done_seen': done, 'events': events,
            'reasoning_chars': reasoning_chars, 'corpus_sha256': hashlib.sha256(prompt.encode()).hexdigest()}
    json.dump(meta, open(os.path.join(out, 'meta.json'), 'w'), indent=1)
    u = usage or {}
    print(f"{model}: {meta['seconds']} s, finish {finish}, [DONE] {'seen' if done else 'MISSING'}, "
          f"prompt {u.get('prompt_tokens')}, output {u.get('completion_tokens')}")
    if finish == 'length' and not answer.strip():
        print('no answer: the reasoning used all the output room. Re-run without --max-tokens, or higher.')


# ---------------------------------------------------------------- check

def _norm(s):
    s = s.replace('’', "'").replace('‘', "'").replace('“', '"').replace('”', '"')
    return re.sub(r'\s+', ' ', s).strip()


def _load_files(dir_):
    files, cur = {}, None
    for line in open(os.path.join(dir_, 'corpus.md')):
        m = re.match(r'===== FILE: (.*) =====$', line.rstrip('\n'))
        if m:
            cur = files.setdefault(m.group(1), [])
            continue
        if line.startswith('##### '):
            cur = None
            continue
        if cur is not None:
            m = re.match(r'(\d+): (.*)$', line.rstrip('\n'))
            if m and int(m.group(1)) == len(cur) + 1:
                cur.append(m.group(2))
    return files


def _resolve(files, name):
    if name in files:
        return name
    hits = [f for f in files if f.endswith('/' + name) or f.endswith(name)]
    return hits[0] if len(hits) == 1 else None


def _locate(files, fname, line, quote, window=3):
    """(status, actual line, resolved file): status is 'exact' (within `window` lines of the cited line),
    'moved' (elsewhere in that file), 'not found', or 'no such file'. One-line matches are preferred to
    matches spanning two or three lines, and the match nearest the cited line wins."""
    f = _resolve(files, fname or '')
    if f is None:
        return 'no such file', None, fname
    q = _norm(quote or '')
    if not q:
        return 'not found', None, f
    lines = files[f]
    for span in (1, 2, 3):
        hits = [st + 1 for st in range(len(lines)) if q in _norm(' '.join(lines[st:st + span]))]
        if hits:
            near = min(hits, key=lambda h: abs(h - line) if isinstance(line, int) else 0)
            ok = isinstance(line, int) and abs(near - line) <= window
            return ('exact' if ok else 'moved'), near, f
    return 'not found', None, f


def _parse(answer):
    a = answer.strip()
    a = re.sub(r'^```(?:json)?\s*|\s*```$', '', a)
    i, j = a.find('['), a.rfind(']')
    if i < 0 or j < i:
        raise ValueError('no JSON array in the answer')
    return json.loads(a[i:j + 1])


def check(args):
    files = _load_files(args.dir)
    answer = open(os.path.join(args.dir, 'out', 'answer.md')).read()
    try:
        found = _parse(answer)
    except (ValueError, json.JSONDecodeError) as e:
        sys.exit(f'could not read the answer as JSON ({e}); see out/answer.md')
    rows = []
    for n, f in enumerate(found, 1):
        t = _locate(files, f.get('target_file'), f.get('target_line'), f.get('target_quote'))
        a = _locate(files, f.get('authority_file'), f.get('authority_line'), f.get('authority_quote'))
        rows.append({'n': n, **f, 'target_check': t[0], 'target_line_actual': t[1], 'target_file_resolved': t[2],
                     'authority_check': a[0], 'authority_line_actual': a[1], 'authority_file_resolved': a[2],
                     'cited': t[0] in ('exact', 'moved') and a[0] in ('exact', 'moved')})
    json.dump(rows, open(os.path.join(args.dir, 'findings.json'), 'w'), indent=1)
    meta = json.load(open(os.path.join(args.dir, 'out', 'meta.json')))
    man = json.load(open(os.path.join(args.dir, 'manifest.json')))
    u = meta.get('usage') or {}
    ok = sum(r['cited'] for r in rows)
    rep = [f"# driftread report: {man.get('title', '')}", '',
           f"Corpus: {sum(len(s['files']) for s in man['sections'])} files, {man['corpus_bytes']:,} bytes; "
           f"model {meta.get('model')}, effort {meta.get('effort', 'low')}: {u.get('prompt_tokens')} prompt tokens, "
           f"{u.get('completion_tokens')} output tokens, {meta.get('seconds')} s.", '',
           *[f"- {s['name']} ({s['role']}): {s['source']}" + (f" @ {s['commit'][:12]}" if s['commit'] else '')
             + f", {len(s['files'])} files" for s in man['sections']], '',
           f"**{len(rows)} findings; {ok} with both quotes found in the corpus, {len(rows) - ok} not.** "
           "A finding whose quotes check out is cited correctly, not proven: each still needs a person, or a test, "
           "to decide whether the docs or the spec is wrong.", '']
    for r in rows:
        mark = 'cited' if r['cited'] else 'CHECK FAILED'
        rep += [f"## {r['n']}. [{mark}] {r.get('target_file')} l.{r.get('target_line')} ({r.get('confidence')})", '',
                f"{r.get('what', '')}", '',
                f"- under review: \"{r.get('target_quote')}\": {r['target_check']}"
                + (f" (at l.{r['target_line_actual']})" if r['target_check'] == 'moved' else ''),
                f"- authority, {r.get('authority_file')} l.{r.get('authority_line')}: \"{r.get('authority_quote')}\": "
                f"{r['authority_check']}" + (f" (at l.{r['authority_line_actual']})" if r['authority_check'] == 'moved' else ''),
                '']
    open(os.path.join(args.dir, 'report.md'), 'w').write('\n'.join(rep))
    print(f'{len(rows)} findings, {ok} cited correctly; report.md written')


# ---------------------------------------------------------------- score

def score(args):
    key = json.load(open(os.path.join(args.dir, 'key.json')))
    rows = json.load(open(os.path.join(args.dir, 'findings.json')))
    hit_rows, nfound = set(), 0
    print(f'{len(key)} planted faults:')
    for k in key:
        hits = [r for r in rows if r['target_file_resolved'] == k['file'] and (
            (r['target_line_actual'] and abs(r['target_line_actual'] - k['line']) <= 2)
            or (isinstance(r.get('target_line'), int) and abs(r['target_line'] - k['line']) <= 2))]
        hit_rows |= {r['n'] for r in hits}
        nfound += bool(hits)
        print(f"  {'FOUND' if hits else 'missed'}  {k['file']} l.{k['line']}"
              + (f"  (finding {', '.join(str(r['n']) for r in hits)})" if hits else ''))
    others = [r for r in rows if r['n'] not in hit_rows]
    print(f'found {nfound} of {len(key)} planted; other findings: {len(others)} '
          '(each needs checking: real drift, or a false claim)')


# ---------------------------------------------------------------- merge

def merge(args):
    """Union the checked findings of several runs on the same corpus. Runs vary (the reasoning length differs
    run to run), so two or three cheap runs find more than one. A finding seen in more runs is listed first."""
    shas = {json.load(open(os.path.join(d, 'manifest.json')))['corpus_sha256'] for d in args.dirs}
    assert len(shas) == 1, 'merge runs on the same corpus only (corpus_sha256 differs)'
    os.makedirs(args.out, exist_ok=True)
    groups = []
    for d in args.dirs:
        for r in json.load(open(os.path.join(d, 'findings.json'))):
            line = r['target_line_actual'] or r.get('target_line')
            for g in groups:
                gl = g['target_line_actual'] or g.get('target_line')
                if g['target_file_resolved'] == r['target_file_resolved'] and isinstance(line, int) \
                        and isinstance(gl, int) and abs(line - gl) <= 2:
                    g['runs'].append(d)
                    break
            else:
                groups.append({**r, 'runs': [d]})
    groups.sort(key=lambda g: (-len(g['runs']), not g['cited']))
    for n, g in enumerate(groups, 1):
        g['n'] = n
    json.dump(groups, open(os.path.join(args.out, 'findings.json'), 'w'), indent=1)
    key = os.path.join(args.dirs[0], 'key.json')
    if os.path.exists(key):
        open(os.path.join(args.out, 'key.json'), 'w').write(open(key).read())
    rep = [f'# driftread: {len(args.dirs)} runs merged', '',
           f'{len(groups)} distinct findings; {sum(g["cited"] for g in groups)} cited correctly.', '']
    for g in groups:
        rep += [f"## {g['n']}. [{'cited' if g['cited'] else 'CHECK FAILED'}] {g['target_file_resolved']} "
                f"l.{g['target_line_actual'] or g.get('target_line')}: in {len(g['runs'])} of {len(args.dirs)} runs",
                '', g.get('what', ''), '',
                f"- under review: \"{g.get('target_quote')}\"",
                f"- authority, {g['authority_file_resolved']} l.{g['authority_line_actual'] or g.get('authority_line')}: "
                f"\"{g.get('authority_quote')}\"", '']
    open(os.path.join(args.out, 'report.md'), 'w').write('\n'.join(rep))
    print(f'{len(groups)} distinct findings from {len(args.dirs)} runs; report.md written')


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
    a = ap.parse_args()
    {'build': build, 'run': run, 'check': check, 'score': score, 'merge': merge}[a.cmd](a)


if __name__ == '__main__':
    main()
