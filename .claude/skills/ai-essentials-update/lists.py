#!/usr/bin/env python3
"""Edit, check and publish the AI Essentials lists (ai/<list>/README.md). Standard library only.

  look URL...                                   title, status and existing matches for each link
  categories LIST                               the headings items can go under
  add LIST --text T [--url U] [--under "A > B"] [--note N] [--body-file F] [--new-category] [--first | --after ITEM]
  move ITEM --to LIST [--under "A > B"] [--from LIST] [--new-category] [--first | --after ITEM]
  order ITEM (--first | --last | --after ITEM) [--from LIST]     new position in the same list
  remove ITEM [--from LIST] [--with-children]
  rename ITEM [--text T] [--url U | --no-link] [--from LIST]     new text or link for an entry, or take its link off
  recheck [LIST...]                             open every link (default: all lists) and report the ones that look dead, moved or unclear
  start | diff | publish -m MESSAGE
  test [--live]                                 check all six pages (publish checks only the ones that changed)

ITEM is an entry's text or link. New entries go last in their category unless --first or --after says otherwise.
One publish updates one list; moving an entry also changes the list it leaves.
"""
import argparse, difflib, functools, glob, html, http.server, json, os, re, shutil, subprocess, sys, tempfile, threading, time
import urllib.request
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

HERE = os.path.dirname(os.path.realpath(__file__))
ROOT = os.path.realpath(os.path.join(HERE, '..', '..', '..'))
SITE = 'https://planetproduct.github.io'
LISTS = ['tools', 'prompts', 'skills', 'resources', 'landscape']
ALIAS = {'toolbox': 'tools', 'toolkit': 'tools', 'my ai toolbox': 'tools', 'tool': 'tools', 'prompt': 'prompts', 'skill': 'skills',
         'resource': 'resources', 'ai landscape': 'landscape'}
SPACED = {'prompts': 6, 'skills': 1}  # blank line before headings down to this level; the default is 2
SHARED = {'github.com', 'x.com', 'twitter.com', 'linkedin.com', 'youtube.com', 'youtu.be', 'medium.com', 'reddit.com', 'substack.com',
          't.co', 'huggingface.co', 'google.com', 'docs.google.com', 'arxiv.org', 'microsoft.com', 'apps.apple.com', 'producthunt.com'}
TRACKING = re.compile(r'^(utm_\w+|fbclid|gclid|igshid|mc_[ce]id|ref_src|ref_url)$', re.I)
DEAD = ' - Discontinued'


def die(msg): sys.exit('ERROR: ' + msg)
def lname(s):
    s = ALIAS.get(s.lower().strip(), s.lower().strip())
    return s if s in LISTS else die(f'unknown list "{s}"; use one of {", ".join(LISTS)}')
def path(n): return os.path.join(ROOT, 'ai', n, 'README.md')
def read(n):
    with open(path(n), encoding='utf-8') as f: return f.read().rstrip('\n').split('\n')
def write(n, lines):
    with open(path(n), 'w', encoding='utf-8') as f: f.write('\n'.join(tidy(n, lines)) + '\n')
def git(*a, check=True):
    r = subprocess.run(['git', '-C', ROOT, *a], capture_output=True, text=True)
    if check and r.returncode: die(f'git {a[0]}: {r.stderr.strip()}')
    return r.stdout


def clean(url):
    p = urlsplit(url.strip())
    if p.scheme not in ('http', 'https') or not p.netloc: die(f'not a full web address: {url}')
    q = p.query
    if any(TRACKING.match(k) for k, _ in parse_qsl(q, keep_blank_values=True)):
        q = urlencode([(k, v) for k, v in parse_qsl(q, keep_blank_values=True) if not TRACKING.match(k)])
    return re.sub(r'\s', '%20', urlunsplit((p.scheme, p.netloc, p.path, q, p.fragment)).replace('(', '%28').replace(')', '%29'))
def norm(url):
    p = urlsplit(clean(url))
    host = p.netloc.lower()
    host = host[4:] if host.startswith('www.') else host
    return host + p.path.rstrip('/') + ('?' + p.query if p.query else '')


def heads(lines):
    """Headings outside ``` blocks: line, level, text, url, and end (first line after the heading's whole block)."""
    out, code = [], False
    for i, l in enumerate(lines):
        if l.startswith('```'): code = not code
        m = None if code else re.match(r'(#{1,6}) (.+)$', l)
        if m:
            k = re.match(r'\[(.*)\]\(\s*(\S+?)\s*\)$', m[2].strip())
            out.append(dict(line=i, level=len(m[1]), text=(k[1] if k else m[2]).strip(), url=k[2] if k else None, end=len(lines)))
    for a, h in enumerate(out):
        for b in out[a + 1:]:
            if b['level'] <= h['level']: h['end'] = b['line']; break
    return out
def tidy(n, lines):
    out, code = [], False
    for l in lines:
        if l.startswith('```'): code = not code
        m = None if code else re.match(r'(#{1,6}) ', l)
        if not code and not l.strip() and out and not out[-1].strip(): continue
        if m and out and out[-1].strip() and len(m[1]) <= SPACED.get(n, 2): out.append('')
        out.append(l)
    while out and not out[-1].strip(): out.pop()
    return out
def parent(n, lines, under, create=False):
    hs = heads(lines); cur = hs[0]
    for part in [p.strip() for p in (under or '').split('>') if p.strip()]:
        kids = [h for h in hs if h['level'] == cur['level'] + 1 and cur['line'] < h['line'] < cur['end']]
        hit = [h for h in kids if h['text'].lower() == part.lower()]
        if not hit and create:
            lines[cur['end']:cur['end']] = [f'{"#" * (cur["level"] + 1)} {label(part)}']
            return parent(n, lines, under)
        if not hit: die(f'no "{part}" under "{cur["text"]}" in {n}. Options: ' + '; '.join(h['text'] for h in kids if not h['url']))
        cur = hit[0]
    return cur
def label(t):
    t = re.sub(r'\s+', ' ', t).strip()
    if not t or re.search(r'[<>\[\]`]', t): die(f'link text is empty or has one of < > [ ] `: {t!r}')
    return t
def find(q, only=None):
    web = re.match(r'https?://', q)
    out = []
    for n in [only] if only else LISTS:
        for h in heads(read(n))[1:]:
            if (h['url'] and norm(h['url']) == norm(q)) if web else h['text'].lower() == q.lower(): out.append((n, h))
    return out
def one(q, only):
    m = find(q, only)
    if len(m) != 1: die(f'"{q}" matches {len(m)} entries' + (': ' + '; '.join(f'{n} line {h["line"] + 1}' for n, h in m[:8]) + ('; ...' if len(m) > 8 else '') + '. Use the link, or --from' if m else ''))
    return m[0]


def fetch(url):
    """(status, final address, start of the page). curl follows redirects that Python 3.9 doesn't. Status 0: no answer."""
    r = subprocess.run(['curl', '-sSL', '--compressed', '--proto', '=http,https', '--proto-redir', '=http,https', '--max-redirs', '10', '--connect-timeout', '10', '--max-time', '25',
        '-A', 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (compatible; link-check)', '-H', 'Accept: text/html,*/*',
        '-w', '\n@@%{http_code} %{url_effective}', '--url', url], capture_output=True)
    body, _, end = r.stdout.decode('utf-8', 'replace').rpartition('\n@@')
    code, _, final = end.partition(' ')
    err = r.stderr.decode('utf-8', 'replace').strip().split('\n')[-1]
    return int(code or 0), final or url, body[:400000], err
CLOSED = re.compile(r"(?:is|are|been|has|will|we're|we are|was)\s+(?:now\s+|officially\s+|be\s+)?(?:shut(?:ting)?\s+down|turned\s+down|discontinued|sunset(?:ting|ted)?|winding\s+down|no\s+longer\s+available|closing\s+down)"
    r"|domain\s+(?:name\s+)?(?:is|may\s+be)\s+for\s+sale|buy\s+this\s+domain|parked\s+(?:free|domain)|end\s+of\s+life|this\s+repository\s+(?:was|has\s+been)\s+archived", re.I)
def site(url): return '.'.join(norm(url).split('/')[0].split('?')[0].split(':')[0].split('.')[-2:])
def verify(url):
    """One link's verdict: ok, dead, closing, moved or unclear, with the reason. Only 'dead' and 'closing' suggest a mark, after a look by a person."""
    from urllib.parse import quote
    host = norm(url).split('/')[0]; ask = url
    if host in ('x.com', 'twitter.com') and '/status/' in url: ask = 'https://publish.x.com/oembed?omit_script=1&url=' + quote(re.sub('twitter.com', 'x.com', url), safe='')
    elif host in ('youtube.com', 'youtu.be') and ('watch' in url or host == 'youtu.be'): ask = 'https://www.youtube.com/oembed?format=json&url=' + quote(url, safe='')
    for wait in (0, 4, 10):
        time.sleep(wait); code, final, body, err = fetch(ask)
        if 200 <= code < 400 or code in (401, 403): break
    if ask != url: return ('ok', '') if code in (200, 401, 403) else ('dead', f'post or video gone ({code})') if code in (400, 404) else ('unclear', f'{code} {err}'.strip())
    if code in (404, 410): return 'dead', str(code)
    if not code: return ('dead', 'no such domain') if 'resolve host' in err.lower() else ('unclear', err[:120])
    if code >= 400: return 'unclear', f'{code} (blocked or temporary)'
    text = re.sub(r'\s+', ' ', html.unescape(re.sub(r'(?is)<(script|style|noscript)\b.*?</\1>|<[^>]+>', ' ', body)))
    m = CLOSED.search(text); title = re.search(r'(?is)<title[^>]*>(.*?)</title>', body); title = re.sub(r'\s+', ' ', html.unescape(title[1])).strip()[:80] if title else ''
    if m: return 'closing', '...' + text[max(0, m.start() - 70):m.end() + 60].strip() + '...'
    if site(final) != site(url) and host != 't.co': return 'moved', f'{final}  "{title}"'
    return 'ok', ''
def recheck(a):
    from concurrent.futures import ThreadPoolExecutor
    from collections import defaultdict
    todo = [(n, h) for n in [lname(x) for x in a.lists] or LISTS for h in heads(read(n)) if h['url']]
    locks = defaultdict(lambda: threading.Semaphore(4))  # at most 4 at a time per site
    def run(u):
        with locks[site(u)]: return verify(u)
    urls = list(dict.fromkeys(h['url'] for _, h in todo))
    for u in urls: locks[site(u)]
    with ThreadPoolExecutor(24) as ex: found = dict(zip(urls, ex.map(run, urls)))
    marked = lambda h: h['text'].endswith(DEAD)
    for kind, title in (('dead', 'DEAD'), ('closing', 'MAY HAVE SHUT DOWN (read the page first)'), ('moved', 'NOW ON ANOTHER SITE (look: renamed, sold or hijacked?)'), ('unclear', 'COULD NOT TELL')):
        rows = [(n, h) for n, h in todo if found[h['url']][0] == kind and not marked(h)]
        if rows: print(f'\n{title}: {len(rows)}')
        for n, h in rows: print(f'  {n} line {h["line"] + 1}: {h["text"]}  {h["url"]}  [{found[h["url"]][1]}]')
    back = [(n, h) for n, h in todo if marked(h) and found[h['url']][0] == 'ok']
    if back: print(f'\nMARKED AS DISCONTINUED BUT OPENS: {len(back)}'); [print(f'  {n}: {h["text"]}  {h["url"]}') for n, h in back]
    print(f'\nchecked {len(urls)} links: ' + ', '.join(f'{sum(v[0] == k for v in found.values())} {k}' for k in ('ok', 'dead', 'closing', 'moved', 'unclear')))
def look(url):
    url = clean(url); r = dict(url=url, status=None, title=None, description=None)
    try:
        r['status'], final, t, err = fetch(url)
        if not r['status']: r['error'] = err[:150]
        elif norm(final) != norm(url): r['redirects_to'] = clean(final)
        m = re.search(r'<title[^>]*>(.*?)</title>', t, re.S | re.I)
        r['title'] = re.sub(r'\s+', ' ', html.unescape(m[1])).strip()[:200] if m else None
        for tag in re.findall(r'<meta\b[^>]*>', t, re.I):
            c = re.search(r'content=(["\'])(.*?)\1', tag, re.S | re.I)
            if c and re.search(r'(name|property)=["\'](og:)?description["\']', tag, re.I): r['description'] = html.unescape(c[2]).strip()[:300]; break
    except Exception as e: r['error'] = str(e)[:150]
    seen = {norm(u) for u in (url, r.get('redirects_to')) if u}; host = norm(url).split('/')[0].split('?')[0]
    r['already_listed'], r['same_site'] = [], []
    for n in LISTS:
        for h in heads(read(n)):
            if not h['url']: continue
            if norm(h['url']) in seen: r['already_listed'].append(f'{n}: {h["text"]}')
            elif host not in SHARED and norm(h['url']).split('/')[0] == host: r['same_site'].append(f'{n}: {h["text"]}')
    return r


def insert(n, block, under, create=False, first=False, after=None):
    lines = read(n)
    if after:
        if under: die('use --under or --after, not both')
        p = one(after, n)[1]; depth = p['level']
    else: p = parent(n, lines, under, create); depth = p['level'] + 1
    old = len(re.match(r'#+', block[0])[0])
    code, out = False, []
    for l in block:
        if l.startswith('```'): code = not code
        m = None if code else re.match(r'(#+)( .*)', l)
        if m and len(m[1]) + depth - old > 6: die('that is nested too deep (6 levels at most); choose a higher category')
        out.append('#' * (len(m[1]) + depth - old) + m[2] if m else l)
    kids = [h['line'] for h in heads(lines) if p['line'] < h['line'] < p['end']]
    if first and kids: lines[kids[0]:kids[0]] = out; return write(n, lines)
    end = p['end']
    while end > 0 and not lines[end - 1].strip(): end -= 1
    gap = [] if end >= p['end'] else ['']
    lines[end:p['end']] = out + gap
    write(n, lines)
def add(a):
    n, text = lname(a.list), label(a.text); url = clean(a.url) if a.url else None
    if url and find(url): die(f'already listed: {find(url)[0][0]}')
    if n == 'prompts' and not (url or a.body_file): die('a prompt needs a link, its text, or both')
    block = [f'# [{text}]({url})' if url else f'# {text}']
    if a.note:
        if re.search(r'[<>\n]', a.note) or re.match(r'\s*(#|```)', a.note): die('notes are one line of plain text')
        block.append(a.note.strip())
    if a.body_file:
        body = open(a.body_file, encoding='utf-8').read().strip('\n')
        if not body.strip() or '```' in body: die('the text is empty or contains ```')
        block += ['', '```text', *body.split('\n'), '```']
    insert(n, block, a.under, a.new_category, a.first, a.after); print(f'added to {n}: {text}')
def cut(n, h):
    lines = read(n); block = lines[h['line']:h['end']]; del lines[h['line']:h['end']]
    while block and not block[-1].strip(): block.pop()
    write(n, lines); return block
def move(a):
    n, h = one(a.what, a.source and lname(a.source)); to = lname(a.to); before = {x: read(x) for x in {n, to}}
    try: insert(to, cut(n, h), a.under, a.new_category, a.first, a.after)
    except SystemExit:
        for x, l in before.items(): write(x, l)
        raise
    print(f'moved {h["text"]}: {n} -> {to}')
def order(a):
    n, h = one(a.what, a.source and lname(a.source)); before = read(n); up, level = [], h['level']
    for x in reversed([x for x in heads(before) if x['line'] < h['line']]):
        if x['level'] < level: up.insert(0, x['text']); level = x['level']
    try: insert(n, cut(n, h), None if a.after else ' > '.join(up[1:]), first=a.first, after=a.after)
    except SystemExit: write(n, before); raise
    print(f'reordered in {n}: {h["text"]}')
def rename(a):
    n, h = one(a.what, a.source and lname(a.source)); lines = read(n)
    if not (a.text or a.url or a.no_link): die('give --text, --url or --no-link')
    text = label(a.text) if a.text else h['text']; url = None if a.no_link else clean(a.url) if a.url else h['url']
    same = [(m, x) for m, x in find(url) if (m, x['line']) != (n, h['line'])] if a.url else []
    if same: die(f'already listed: {same[0][0]}: {same[0][1]["text"]}')
    lines[h['line']] = '#' * h['level'] + ' ' + (f'[{text}]({url})' if url else text)
    write(n, lines); print(f'changed in {n}: {h["text"]} {h["url"] or ""} -> {text} {url or "(no link)"}')
def remove(a):
    n, h = one(a.what, a.source and lname(a.source)); kids = [x for x in heads(read(n)) if h['line'] < x['line'] < h['end']]
    if kids and not a.with_children: die(f'"{h["text"]}" has {len(kids)} entries under it: ' + '; '.join(k['text'] for k in kids[:8]) + ('; ...' if len(kids) > 8 else '') + '. Add --with-children to remove them too')
    print(f'removed from {n}:\n' + '\n'.join(cut(n, h)))


def entries(text): return [(h['text'], h['url']) for h in heads(text.rstrip('\n').split('\n'))]
def diff():
    """What changed since the last publish, and anything that looks wrong."""
    from collections import Counter
    problems, changed, seen, gained, lost = [], [], {}, {}, {}
    for n in LISTS:
        new = '\n'.join(read(n)); old = git('show', f'HEAD:ai/{n}/README.md').rstrip('\n')
        a, b = Counter(entries(old)), Counter(entries(new))
        for sign, c in (('-', a - b), ('+', b - a)):
            for (t, u), k in c.items(): print(f'{sign} {n}: {t}' + (f'  {u}' if u else '') + (f'  (x{k})' if k > 1 else ''))
        if old != new: changed.append(n); gained[n], lost[n] = b - a, a - b
        was, now = ([t for t, u in entries(x) if (t, u) in a and (t, u) in b] for x in (old, new))
        if was != now and sorted(was) == sorted(now):
            print(f'~ {n}: new order'); print('\n'.join('    ' + l for l in list(difflib.unified_diff(was, now, n=1, lineterm=''))[2:]))
        elif old != new and a == b: print(f'~ {n}: text changed')
        if new.count('\n```') % 2 or sum(h['level'] == 1 for h in heads(new.split('\n'))) != 1: problems.append(f'{n}: broken ``` block or title')
        for t, u in b - a:
            if u and not re.match(r'https?://', u): problems.append(f'{n}: {t} has a bad link')
        for t, u in b:
            if u: seen.setdefault(norm(u), []).append(f'{n}: {t}' + (' *' if (t, u) in b - a else ''))
    into = [n for n in changed if gained[n]]
    if len(changed) > 1 and not (len(into) == 1 and all(lost[n] and not lost[n] - gained[into[0]] for n in changed if n != into[0])):
        problems.append('more than one list changed (' + ', '.join(changed) + '); only moving entries into one list may do that')
    problems += ['listed twice: ' + ' / '.join(v) for v in seen.values() if len(v) > 1 and any(x.endswith('*') for x in v)]
    other = [l[3:] for l in git('status', '--porcelain', '--untracked-files=all').splitlines() if l[3:] not in {f'ai/{n}/README.md' for n in LISTS}]
    if other: problems.append('other files changed: ' + ', '.join(other))
    for p in problems: print('PROBLEM ' + p)
    if not changed: print('no changes to the lists')
    return changed, problems


def browser():
    c = [os.environ.get('CHROME', '')] + sorted(glob.glob(os.path.expanduser('~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/*shell*')) +
        glob.glob(os.path.expanduser('~/.cache/ms-playwright/chromium_headless_shell-*/*/*shell*')), reverse=True)
    c += ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', shutil.which('google-chrome') or '', shutil.which('chromium') or '']
    return next((x for x in c if x and os.path.isfile(x) and os.access(x, os.X_OK)), None)
def blocks(lines):
    """The copyable texts: what's inside each ``` block."""
    out, cur = [], None
    for l in lines:
        if l.startswith('```'):
            if cur is not None: out.append('\n'.join(cur).strip()); cur = None
            else: cur = []
        elif cur is not None: cur.append(l)
    return out
def test(live=False, only=None):
    """Open the pages in a headless browser, all at once, and check that the map, the full list and the exact copyable texts appear. Default: every page."""
    exe, node = browser(), shutil.which('node')
    if not exe or not node: print('SKIPPED page test: needs Node 22+ and Chrome or Playwright'); return True
    srv = None; base = SITE + '/'
    if not live:
        class Quiet(http.server.SimpleHTTPRequestHandler):
            def log_message(self, *a): pass
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
        threading.Thread(target=srv.serve_forever, daemon=True).start(); base = f'http://127.0.0.1:{srv.server_port}/'
    every = {n: dict(count=len(heads(read(n))), blocks=blocks(read(n))) for n in LISTS}
    want = {f'ai/{n}/': every[n] for n in only or LISTS}
    want['ai/'] = dict(count=sum(x['count'] for x in every.values()), blocks=[b for x in every.values() for b in x['blocks']])
    prof = tempfile.mkdtemp()
    b = subprocess.Popen([exe, '--headless', '--remote-debugging-port=0', f'--user-data-dir={prof}', 'about:blank'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        port = os.path.join(prof, 'DevToolsActivePort')
        for _ in range(60):
            if os.path.exists(port) and open(port).read().strip(): break
            time.sleep(0.25)
        else: print('page test: the browser did not start'); return False
        r = subprocess.run([node, os.path.join(HERE, 'pagetest.mjs'), open(port).read().split()[0], base, json.dumps(want)], capture_output=True, text=True, timeout=120)
        print((r.stdout + r.stderr).strip()); return r.returncode == 0
    finally:
        b.terminate(); b.wait()
        if srv: srv.shutdown()
        shutil.rmtree(prof, ignore_errors=True)
def start():
    if git('status', '--porcelain').strip(): die('there are unpublished changes; publish or discard them first:\n' + git('status', '--short'))
    git('fetch', '-q', 'origin'); git('merge', '-q', '--ff-only', 'origin/main'); print('up to date: ' + git('log', '-1', '--format=%h %s').strip())
def publish(a):
    if git('branch', '--show-current').strip() != 'main': die('not on the main branch')
    changed, problems = diff()
    if not changed or problems: die('not published')
    if not test(only=changed): die('page test failed; not published')
    git('fetch', '-q', 'origin')
    if git('rev-list', 'HEAD..origin/main').strip(): die('GitHub has newer changes; not published')
    git('add', *[f'ai/{n}/README.md' for n in changed]); git('commit', '-q', '-m', a.message); git('push', '-q', 'origin', 'main')
    print('pushed ' + git('log', '-1', '--format=%h %s').strip())
    def is_live(n):
        try:
            with urllib.request.urlopen(f'{SITE}/ai/{n}/README.md?{time.time()}', timeout=10) as f: return f.read() == open(path(n), 'rb').read()
        except Exception: return False
    todo = set(changed)
    for _ in range(80):
        todo = {n for n in todo if not is_live(n)}
        if not todo: break
        time.sleep(3)
    if todo: die('pushed, but not live after 4 minutes: ' + ', '.join(sorted(todo)))
    if not test(live=True, only=changed): die('live, but the live page test failed')
    print(f'live and checked: {SITE}/ai/')


def place(x, required=False):
    g = x.add_mutually_exclusive_group(required=required); g.add_argument('--first', action='store_true'); g.add_argument('--after'); return g
def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter); s = p.add_subparsers(dest='cmd', required=True)
    s.add_parser('look').add_argument('urls', nargs='+'); s.add_parser('categories').add_argument('list')
    x = s.add_parser('add'); x.add_argument('list'); x.add_argument('--text', required=True)
    for o in ('--url', '--under', '--note', '--body-file'): x.add_argument(o)
    x.add_argument('--new-category', action='store_true'); place(x)
    x = s.add_parser('move'); x.add_argument('what'); x.add_argument('--to', required=True); x.add_argument('--under'); x.add_argument('--from', dest='source'); x.add_argument('--new-category', action='store_true'); place(x)
    x = s.add_parser('order'); x.add_argument('what'); x.add_argument('--from', dest='source'); place(x, True).add_argument('--last', action='store_true')
    x = s.add_parser('remove'); x.add_argument('what'); x.add_argument('--from', dest='source'); x.add_argument('--with-children', action='store_true')
    x = s.add_parser('rename'); x.add_argument('what'); x.add_argument('--text'); x.add_argument('--from', dest='source')
    g = x.add_mutually_exclusive_group(); g.add_argument('--url'); g.add_argument('--no-link', action='store_true')
    s.add_parser('recheck').add_argument('lists', nargs='*')
    s.add_parser('start'); s.add_parser('diff'); s.add_parser('test').add_argument('--live', action='store_true')
    s.add_parser('publish').add_argument('-m', dest='message', required=True)
    a = p.parse_args()
    if a.cmd == 'look':
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(6) as ex: print(json.dumps(list(ex.map(look, a.urls)), indent=1, ensure_ascii=False))
    elif a.cmd == 'categories':
        hs = heads(read(lname(a.list)))
        for i, h in enumerate(hs[1:], 1):
            if not h['url'] and i + 1 < len(hs) and hs[i + 1]['level'] > h['level']: print('  ' * (h['level'] - 2) + h['text'])
    elif a.cmd == 'diff': sys.exit(1 if diff()[1] else 0)
    elif a.cmd == 'test': sys.exit(0 if test(a.live) else 1)
    elif a.cmd == 'start': start()
    else: {'add': add, 'move': move, 'order': order, 'rename': rename, 'recheck': recheck, 'remove': remove, 'publish': publish}[a.cmd](a)


if __name__ == '__main__': main()
