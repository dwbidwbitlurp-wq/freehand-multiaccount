"""Shared-only read receipts for Freehand 0.1.5. Installed after fast_history."""

import re
import sqlite3
import threading
import time

import shared


class Receipts:
    """One private sidecar; no session scans, controller creation or journal reads."""

    def __init__(self, base):
        self.path = base / 'seen.sqlite3'
        self.root = base / 'sessions'
        self.lock = threading.Lock()
        self.db = self.version = None

    def connect(self):
        if self.db is None:
            if self.path.is_symlink():
                raise OSError('Invalid receipt file')
            db = sqlite3.connect(self.path, timeout=2, check_same_thread=False)
            db.execute('CREATE TABLE IF NOT EXISTS receipts('
                       'id TEXT PRIMARY KEY, stamp REAL, rev INTEGER, token TEXT, prior REAL)')
            self.db = db
        return self.db

    def snapshot(self, ids):
        # data_version changes for other connections; our own writes invalidate below.
        with self.lock:
            db = self.connect()
            version = db.execute('PRAGMA data_version').fetchone()
            if self.version != version:
                self.cache = {sid: (at, rev) for sid, at, rev in
                              db.execute('SELECT id, stamp, rev FROM receipts')}
                self.version = version
            cache = self.cache
        return {sid: cache[sid] for sid in ids if sid in cache}

    def updated(self, sid):
        if not isinstance(sid, str) or not shared.SID.fullmatch(sid) or not sid.isascii():
            raise ValueError
        folder = self.root / sid
        if (folder.is_symlink() or (folder / '.state').is_symlink() or
                (folder / '.state/meta.json').is_symlink() or (folder / 'session.json').is_symlink() or
                not (folder / 'session.json').is_file()):
            raise ValueError
        try:
            return (folder / '.state' / 'meta.json').stat().st_mtime
        except FileNotFoundError:
            return (folder / 'session.json').stat().st_mtime

    def apply(self, changes):
        if not isinstance(changes, list) or not 1 <= len(changes) <= 256:
            raise ValueError
        now = time.time()
        for item in changes:
            if not isinstance(item, list) or len(item) != 4:
                raise ValueError
            sid, at, op, token = item
            if (op not in ('read', 'legacy', 'review', 'undo') or
                    type(at) not in (float, int) or not 0 < at <= now + 1 or
                    not isinstance(token, str) or not re.fullmatch(
                        '[a-f0-9-]{36}' if op in ('review', 'undo') else '', token)):
                raise ValueError
            if at > self.updated(sid):
                raise ValueError

        result = {}
        with self.lock, self.connect() as db:
            db.execute('BEGIN IMMEDIATE')
            for sid, at, op, token in changes:
                old, rev, owner, prior = db.execute(
                    'SELECT stamp, rev, token, prior FROM receipts WHERE id=?', (sid,)
                ).fetchone() or (0, 0, '', 0)
                # Undo belongs to one Activity action, never to a later read.
                if op == 'undo':
                    change = token == owner and at == old
                    at, token = prior, ''
                elif op == 'legacy':
                    change = not rev
                else:
                    change = at > old or (op == 'read' and at == old and bool(owner))
                if change:
                    self.version = None
                    db.execute('INSERT OR REPLACE INTO receipts VALUES (?,?,?,?,?)',
                               (sid, at, rev + 1, token, old))
                    old, rev = at, rev + 1
                result[sid] = (old, rev)
        return result


_JS = r'''// fh-seen-sync: only first encounters belong to this browser.
const seen = Object.create(null), fhLocal = Object.create(null);
const fhReceipts = new Map(), fhPendingReads = new Map(), fhQueue = [];
const fhTried = new Map();
let fhSaving = false, fhLocalDirty = false;
try {
  for (const [id, at] of Object.entries(JSON.parse(localStorage.getItem("freehand.seen") || "{}"))) {
    if (/^[0-9]{8}-[0-9]{6}-[a-f0-9]{6}$/.test(id) && Number.isFinite(at) && at >= 0 && at <= Date.now()/1000 + 1)
      seen[id] = fhLocal[id] = at;
  }
} catch { /* unavailable or invalid old preferences */ }

function fhMerge(marks) {
  for (const [id, pair] of Object.entries(marks || {})) {
    if (pair[1] < (fhReceipts.get(id)?.[1] || 0)) continue;
    if (pair[1] !== fhReceipts.get(id)?.[1]) fhTried.delete(id);
    fhReceipts.set(id, pair);
    if (!fhPendingReads.has(id)) seen[id] = pair[0];
  }
}

async function fhFlush() {
  if (fhSaving) return;
  fhSaving = true;
  while (fhQueue.length) {
    const changes = fhQueue.splice(0, 256);
    try { fhMerge((await api("/api/fh-seen", {changes})).marks); }
    catch { /* keep optimistic state locally; the next overview can reconcile */ }
    for (const item of changes) {
      const id = item[0];
      if (fhPendingReads.get(id) !== item) continue;
      fhPendingReads.delete(id);
      if (fhReceipts.has(id)) seen[id] = fhReceipts.get(id)[0];
    }
  }
  fhSaving = false;
}

function fhMark(id, at, op = "read", token = "", previous = 0) {
  if (!(at > 0)) return;
  const known = fhReceipts.get(id)?.[0] || 0;
  // A failed write must not create a POST on every idle sidebar redraw.
  if (op === "read" || op === "legacy") {
    if ((fhPendingReads.get(id)?.[1] || known) >= at || fhTried.get(id) === at) return;
    fhTried.set(id, at);
  } else fhTried.delete(id);
  // Explicitly opening an Activity-reviewed version supersedes its Undo.
  if (op === "open") op = "read";
  const item = [id, at, op, token];
  fhPendingReads.set(id, item);
  seen[id] = op === "undo" ? previous : Math.max(known, at);
  if (!fhQueue.length) queueMicrotask(fhFlush);
  fhQueue.push(item);
}

function fhRows(data, rows) {
  fhMerge(data.fhSeen);
  for (const s of rows) {
    // 0.1.5 used wall time for explicit opens/reviews, exactly updated for
    // automatic first encounters. Never publish equality or override an undo.
    if (!fhReceipts.has(s.id) && !fhPendingReads.has(s.id) && fhLocal[s.id] > s.updated && !s.busy)
      fhMark(s.id, s.updated, "legacy");
  }
}

function fhRow(s) {
  if (s.id === view.session && !document.hidden && !s.busy) fhMark(s.id, s.updated);
  else if (!(s.id in seen)) {
    seen[s.id] = fhLocal[s.id] = s.updated;
    if (!fhLocalDirty) queueMicrotask(() => {
      fhLocalDirty = false;
      try { localStorage.setItem("freehand.seen", JSON.stringify(fhLocal)); } catch {}
    });
    fhLocalDirty = true;
  }
}

'''


def _patch(app, activity):
    def sub(text, old, new):
        if text.count(old) != 1:
            raise RuntimeError('Freehand seen marker changed: ' + old[:45])
        return text.replace(old, new)

    start = app.index('// Which sessions the person has seen finished')
    end = app.index('// what sessionRow is about to show:', start)
    app = app[:start] + _JS + app[end:]
    app = sub(app, 'const { hits, projects } = await api(withCwd(`/api/search?q=${encodeURIComponent(q)}`));',
              'const { hits, projects, fhSeen } = await api(withCwd(`/api/search?q=${encodeURIComponent(q)}`)); fhMerge(fhSeen);')
    app = sub(app, '  noticeFinished(data);', '''  fhRows(data, [...sessionGroups(data).flatMap(p => p.sessions), ...(data.pinned || [])]);
  noticeFinished(data);''')
    app = sub(app, 'if (!(s.id in seen) || (s.id === view.session && !document.hidden)) markSeen(s.id, s.updated);',
              'fhRow(s);')
    app = sub(app, '  markSeen(id);', '  if (!document.hidden) fhMark(id, data.fhUpdated, "open");')
    # Use message versions, not the browser clock or its one-second grace period.
    app = app.replace('seen[s.id] + 1', 'seen[s.id]').replace('seen[r.id] + 1', 'seen[r.id]')
    activity = sub(activity, 'reviewedAt(s) + 1', 'reviewedAt(s)')
    activity = sub(activity, 'items = data.items;\n        // opened with nothing',
                   'items = data.items;\n        fhRows(data, items);\n        // opened with nothing')
    activity = sub(activity, '''const before = ids.map((id) => [id, seen[id]]);
        for (const id of ids) markSeen(id);''', '''const token = crypto.randomUUID();
        const versions = new Map(items.map(s => [s.id, s.updated]));
        const before = ids.map(id => [id, seen[id] || 0, versions.get(id)]);
        for (const [id, , at] of before) fhMark(id, at, "review", token);''')
    activity = sub(activity, 'for (const [id, at] of before) unmarkSeen(id, at);',
                   'for (const [id, prev, at] of before) fhMark(id, at, "undo", token, prev);')
    return app, activity


def install(server):
    files = server.STATIC
    if b'// fh-seen-sync:' in files['/app.js'][0]:
        return
    names = ('/app.js', '/workbench.js')
    scripts = _patch(*(files[name][0].decode() for name in names))
    store = Receipts(shared.BASE)
    original_json, original_post = server.Handler.json, server.Handler.post

    def respond(handler, payload, status=200):
        # Decorate only the existing list, Activity, search and open responses.
        if status == 200 and isinstance(payload, dict):
            try:
                if 'projects_total' in payload:
                    groups = [payload['no_project'], *payload['projects']]
                    ids = {s['id'] for p in groups for s in p['sessions']}
                    ids.update(s['id'] for s in payload['pinned'])
                    payload['fhSeen'] = store.snapshot(ids)
                elif 'items' in payload and handler.path.split('?')[0] == '/api/workbench/tasks':
                    payload['fhSeen'] = store.snapshot(s['id'] for s in payload['items'])
                elif 'hits' in payload and handler.path.split('?')[0] == '/api/search':
                    payload['fhSeen'] = store.snapshot(s['id'] for s in payload['hits'])
                elif 'asset_ticket' in payload and 'history' in payload:
                    payload['fhUpdated'] = store.updated(payload['state']['id'])
            except (OSError, ValueError, sqlite3.Error):
                pass  # A missing chat or unavailable sidecar must not break the native UI.
        return original_json(handler, payload, status)

    def post(handler, parts, data):
        if parts != ['api', 'fh-seen']:
            return original_post(handler, parts, data)
        try:
            return {'marks': store.apply(data.get('changes') if isinstance(data, dict) else None)}
        except ValueError:
            raise server.ApiError(400, 'Invalid read receipt.') from None
        except (OSError, sqlite3.Error):
            raise server.ApiError(503, 'Read receipts unavailable.') from None

    for name, script in zip(names, scripts):
        files[name] = (script.encode(), files[name][1])
    server.Handler.json, server.Handler.post = respond, post
