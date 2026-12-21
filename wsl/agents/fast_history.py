"""Memory bounds for web history in Freehand 0.1.5. No changes to stored data."""

import json
from collections.abc import Mapping
from functools import cached_property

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
        return result

    emit._fh_latest = True
    controller.emit = emit


def install():
    from freehand import __version__, server

    if __version__ != '0.1.5':
        return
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
    server.STATIC['/app.js'] = (js.encode(), mime)
