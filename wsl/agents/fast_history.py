"""Memory bounds for web history in Freehand 0.1.5. No changes to stored data."""

import json
from collections.abc import Mapping
from functools import cached_property
from time import monotonic

_RENDER = r'''// fh-fast-history: one pending frame for the current Markdown source.
function cancelTextFrame(p) {
  if (!p || p.frame === null) return;
  cancelAnimationFrame(p.frame);
  p.frame = null;
}

function feed(p, delta) {
  p.raw += delta;
  p.closed = false;
  if (view.replaying || p.frame !== null) return;
  const frame = requestAnimationFrame(() => {
    if (p.frame !== frame || view.text !== p) return;
    p.frame = null;
    if (!p.node.isConnected) return;
    renderMarkdown(p.node, p.raw);
    p.drawn = p.raw.length;
    if (nearBottom()) toBottom(); else syncLatest();
  });
  p.frame = frame;
}

// block_end may be followed by another item inside the same Markdown fence.
// Keep the source, but never finish it twice on block_end + turn_end.
function closePaced(p) {
  if (p.closed) return;
  cancelTextFrame(p);
  fillSay(p.node, p.raw, p.drawn === p.raw.length);
  p.drawn = p.raw.length;
  p.closed = true;
  if (!view.replaying) {
    if (nearBottom()) toBottom(); else syncLatest();
  }
}

function closeBlocks() {
  if (view.text) closePaced(view.text);
  view.text = null;
}

'''


def optimize_reader(export):
    """Read the existing JSONL format a line at a time and defer pre-0.1 repairs."""
    if getattr(export.journal, '_fh_streaming', False):
        return
    known_calls = export._known_calls

    class LegacyIndex(Mapping):
        # The upstream timeline asks about legacy data only for exactly 4000
        # characters of reply or unparseable tool arguments. Modern journals
        # should not have to load a second copy of the entire model transcript.
        def __init__(self, directory):
            self.directory = directory

        @cached_property
        def data(self):
            return known_calls(self.directory)

        def __getitem__(self, key):
            return self.data[key]

        def __iter__(self):
            return iter(self.data)

        def __len__(self):
            return len(self.data)

    def journal(directory):
        try:
            stream = (directory / 'log' / 'journal.jsonl').open(encoding='utf-8')
        except FileNotFoundError:
            return
        with stream:
            for line in stream:
                # Keep the exact splitlines and malformed record rules from 0.1.5.
                for raw in line.splitlines():
                    try:
                        yield json.loads(raw)
                    except ValueError:
                        continue

    journal._fh_streaming = True
    export.journal = journal
    export._known_calls = LegacyIndex


def optimize_sidebar(server):
    """0.1.5 web only. Keep only short fallback titles, never transcripts or hits."""
    from functools import lru_cache
    from freehand import export, session

    original = server.Hub.search
    if getattr(original, '_fh_sidebar', False):
        return
    first = session.first_user_text

    @lru_cache(maxsize=64)
    def title_for(directory, signature):
        return first(directory)  # Freehand clips the derived title to 80 characters.

    def title(directory):
        # session.info calls this for every untitled chat in every sidebar poll.
        # A rewrite or atomic replacement by another slot invalidates the result.
        try:
            s = (directory / 'transcript.json').stat()
        except OSError:
            return first(directory)
        return title_for(directory, (s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns))

    def search(self, q, limit=40):
        # Same order, snippets and row flags as Hub.search. Only the cheap first
        # pass changes: do not hold the journal and its lowercase copy at once.
        needle = q.strip().lower()
        if not needle or '\n' in needle or '\r' in needle:
            return original(self, q, limit)
        hits = []
        for s in session.all_sessions():
            if not (s.get('interactive') and s.get('cwd')):
                continue
            line = ''
            if needle not in (s.get('title') or '').lower() and needle not in self.row(s)['project'].lower():
                d = session.sessions_dir() / s['id']
                try:
                    with (d / 'log' / 'journal.jsonl').open(encoding='utf-8', errors='replace') as f:
                        if not any(needle in raw.lower() for raw in f):
                            continue
                except OSError:
                    continue
                # The native timeline still handles rewinds and legacy messages;
                # commands and tool output alone are not conversation hits.
                said = (e.get('text') or '' for e in export.timeline(d) if e['kind'] in ('user', 'assistant'))
                line = next((ln.strip() for text in said for ln in text.splitlines() if needle in ln.lower()), '')
                if not line:
                    continue
                at = line.lower().index(needle)
                line = ('…' if at > 40 else '') + line[max(0, at - 40):at + 80]
            hits.append({**self.row(s), 'line': line})
            if len(hits) >= limit:
                break
        return hits

    search._fh_sidebar = True
    session.first_user_text = title
    server.Hub.search = search


# One web server per profile process. Retain only a timestamp, never a chat.
# Reuse the existing HTTP service loop; no worker, timer or filesystem polling.
_trim_after = 0.0


def _request_trim():
    global _trim_after
    _trim_after = monotonic() + 2.0


def _attach_trim(httpd, hub, trim):
    service = httpd.service_actions
    earliest = 0.0

    def tick():
        global _trim_after
        nonlocal earliest
        service()
        if not _trim_after:
            return
        now = monotonic()
        if now < earliest or now < _trim_after:
            return
        if hub.busy():
            earliest = now + 2.0
            return
        _trim_after = 0.0
        earliest = now + 30.0
        # Only glibc pages already free within this process, not caches,
        # agent objects, Python's GC, or anything owned by another process.
        trim(0)

    httpd.service_actions = tick


def _enable_idle_trim(server):
    import os
    import sys

    original = server.make_server
    if (sys.platform != 'linux' or os.getenv('FH_IDLE_TRIM') == '0'
            or getattr(original, '_fh_idle_trim', False)):
        return
    try:
        import ctypes
        trim = ctypes.CDLL(None).malloc_trim
        trim.argtypes = (ctypes.c_size_t,)
        trim.restype = ctypes.c_int
    except (ImportError, AttributeError, OSError):
        return  # libc without malloc_trim: leave the default allocator alone

    def make_server(*args, **kwargs):
        httpd, hub = original(*args, **kwargs)
        _attach_trim(httpd, hub, trim)
        return httpd, hub

    make_server._fh_idle_trim = True
    server.make_server = make_server


def limit_history_response(handler):
    """Avoid one full-width Unicode copy of large histories before UTF-8 encoding."""
    from io import BytesIO

    original = handler.json
    if getattr(original, '_fh_history_bytes', False):
        return

    def reply_json(self, payload, status=200):
        history = payload.get('history') if type(payload) is dict else None
        if (type(history) is not list or len(history) < 128 or 'state' not in payload
                or not all(type(key) is str for key in payload)):
            return original(self, payload, status)

        # Match the 0.1.5 encoder including key order, escaping and whitespace.
        # Only split between records. Finish encoding before sending any headers;
        # reply() still handles the content length and all HTTP headers as usual.
        encode = json.JSONEncoder(ensure_ascii=False).encode
        body = BytesIO()
        body.write(b'{')
        for i, (key, value) in enumerate(payload.items()):
            if i:
                body.write(b', ')
            body.write(encode(key).encode('utf-8'))
            body.write(b': ')
            if key != 'history':
                body.write(encode(value).encode('utf-8'))
                continue
            body.write(b'[')
            for start in range(0, len(history), 32):
                if start:
                    body.write(b', ')
                # Strip just the batch's brackets; no copy of the encoded slice.
                body.write(memoryview(encode(history[start:start + 32]).encode('utf-8'))[1:-1])
            body.write(b']')
        body.write(b'}')
        try:
            return self.reply(status, body.getvalue(), 'application/json; charset=utf-8')
        finally:
            if body.tell() >= 512 * 1024:
                _request_trim()

    reply_json._fh_history_bytes = True
    handler.json = reply_json


def limit_replay(controller):
    """Keep a contiguous SSE suffix with at most one complete external history.

    Old Last-Event-IDs get the normal clean reload via Controller.replay_after.
    Do not modify emitted events, persistence or the model's context.
    """
    original = controller.emit
    if getattr(original, '_fh_latest', False):
        return

    def emit(self, event):
        result = original(self, event)
        if event.get('type') == 'external' and isinstance(event.get('history'), list):
            # Trim after dispatch, under the same lock as replay_after. Another
            # emitter may have appended a snapshot while listeners were running.
            with self.lock:
                seen = False
                for keep, item in enumerate(reversed(self.buffer)):
                    if item.get('type') == 'external' and isinstance(item.get('history'), list):
                        if seen:
                            while len(self.buffer) > keep:
                                self.buffer.popleft()
                            break
                        seen = True
            if len(event['history']) >= 128 and not (event.get('state') or {}).get('elsewhere'):
                _request_trim()
        elif event.get('type') == 'idle':
            _request_trim()
        return result

    emit._fh_latest = True
    controller.emit = emit


def install():
    from freehand import __version__, server

    if __version__ != '0.1.5':
        return
    _enable_idle_trim(server)
    data, mime = server.STATIC['/app.js']
    js = data.decode()
    if _RENDER in js:
        return

    def patch(old, new):
        nonlocal js
        if js.count(old) != 1:
            raise RuntimeError('Freehand renderer changed: ' + old[:45])
        js = js.replace(old, new)

    start = js.index('/* What the model writes is shown at a pace')
    end = js.index('// Group related commands', start)
    patch(js[start:end], _RENDER)
    patch(' paced: new Set(),', '')
    patch('view.text = paced(node, (raw) => renderMarkdown(node, raw), () => fillSay(node, node.dataset.raw));',
          'view.text = { node, raw: "", drawn: -1, closed: false, frame: null };')
    patch('function fillSay(node, text) {\n  renderMarkdown(node, text);',
          'function fillSay(node, text, drawn = false) {\n  if (!drawn) renderMarkdown(node, text);')
    patch('''      // Finish the pacing, but let the next text item resume the same Markdown source and node.
      if (view.text) {
        view.text.node.dataset.raw = view.text.raw;
        closePaced(view.text);
      }''', '      if (view.text) closePaced(view.text);')
    patch('closeBlocks(Boolean(cut));                      // stopped: what it had is there at once, not still flowing',
          'closeBlocks();')
    for mark in ('function rollbackCall() {', 'function drawHistory(history, busy = false) {',
                 'function clearSession(loading = false) {'):
        patch(mark, mark + '\n  cancelTextFrame(view.text);')
    patch('  view.paced = new Set();\n', '')

    patch('  view.replaying = true;', '  view.replaying = true;\n  try {')
    patch('  view.replaying = false;', '  } finally { view.replaying = false; }')
    # drawHistory already calls toBottom once after replay. Avoid forcing layout
    # for each inserted node and each fold, including ordinary assistant records.
    for mark in ('const toBottom = () => {', 'const syncLatest = () => {'):
        patch(mark, mark + '\n  if (view.replaying) return;')
    patch('''  log.classList.add("arriving");
  clearTimeout(view.arriving);
  view.arriving = setTimeout(() => log.classList.remove("arriving"), 260);
''', '')
    patch('        if (!view.replaying) freshly(node);           // it comes in softly, then grows as it is written\n', '')
    # Keep the native deferred Markdown update, also for a selection spanning replies.
    patch('if (!selected.isCollapsed && node.contains(selected.anchorNode)) {',
          'if (!selected.isCollapsed && selected.getRangeAt(0).intersectsNode(node)) {')
    # tick also runs on each streamed fragment. Only inspect the live summary
    # when it is in its normal position; retain the native fallback for retries.
    patch('function tick() {', '''function tick() {
  const last = log.lastElementChild;
  const scope = last?.matches('.turn.live') && last.firstElementChild?.matches('summary')
    ? last.firstElementChild : log;''')
    for cls in ('shimmer', 'took'):
        query = 'log.querySelectorAll(".turn.live > summary > .' + cls + '")'
        patch(query, query.replace('log.', 'scope.'))
    patch('setInterval(tick, 1000);', '''function fhClock() {
  if (!document.hidden && (view.turnStart || view.tool)) tick();
}
setInterval(fhClock, 1000);
document.addEventListener('visibilitychange', fhClock);''')
    server.STATIC['/app.js'] = (js.encode(), mime)
