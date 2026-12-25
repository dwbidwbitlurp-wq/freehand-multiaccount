"""Freehand 0.1.5: compare generated histories and measure Python allocations, no accounts."""

import gc
import json
import os
import sys
import tempfile
import threading
import tracemalloc
from collections import deque
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'wsl' / 'agents'))
import fast_history


def fixture(d):
    (d / 'log').mkdir()
    (d / 'images').mkdir()
    (d / 'images/0001.png').touch()
    entries = [
        dict(kind='user', text='hello', ts=10, images=1),
        dict(kind='assistant', text='ответ', ts=12),
        dict(kind='tool_call', tool='bash', args='{"command":"echo result"}'),
        dict(kind='tool_result', tool='bash', output=str(d / 'out'), ts=13, exit_code=0),
        dict(kind='user', text='removed', ts=14), dict(kind='rewind', users=1),
        dict(kind='user', text='ok', ts=15), dict(kind='interrupt', ts=17),
    ]
    (d / 'out').write_text('$ echo result\nresult\n')
    log = d / 'log/journal.jsonl'
    log.write_text(''.join(json.dumps(x, ensure_ascii=False) + '\n' for x in entries) + '{incomplete')
    # A large model context is distinct from the short public history.
    (d / 'transcript.json').write_text(json.dumps({'items':[{'content':'x' * (8<<20)}]}))
    return log


def measure(fn, directory):
    gc.collect()
    tracemalloc.start()
    try:
        data = fn(directory)
        return data, tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()


def run(base):
    from freehand import control, export
    log = fixture(base)
    old = base / 'old'
    old.mkdir()
    legacy_log = fixture(old)
    text = 'A' * 4012
    command = 'data' * 801
    args = json.dumps({'command':command})
    (old / 'transcript.json').write_text(json.dumps({'items':[
        {'role':'assistant', 'content':[{'text':text}]}, {'arguments':args}]}))
    legacy_log.write_text(json.dumps({'kind':'assistant','text':text[:4000]}) + '\n' +
                          json.dumps({'kind':'tool_call','tool':'bash','args':args[:3000]}) + '\n')
    expected_old = control.history(old)
    assert expected_old[0]['text'] == text and expected_old[1]['args']['command'] == command
    expected, peak = measure(control.history, base)
    assert expected[0]['pictures'] == ['0001.png'] and expected[2]['output'] == 'result'
    assert not any(e.get('text')=='removed' for e in expected)
    fast_history.optimize_reader(export)
    fast_history.optimize_reader(export)
    actual, optimized = measure(control.history, base)
    assert actual == expected and control.history(old) == expected_old
    assert optimized < peak / 4
    print(f'PASS: identical display incl. attachments, rewind, incomplete JSONL, legacy recovery; '
          f'8 MiB transcript, peak Python allocation: {peak/1024:.0f} -> {optimized/1024:.0f} KiB')
    log.unlink()
    assert control.history(base) == []

    # Use native emit/replay without creating an agent, a model request or a watcher.
    delivered = []
    c = SimpleNamespace(lock=threading.RLock(), doing=None, seq=0, buffer=deque(maxlen=500),
                        listeners=[lambda e:delivered.append(e['seq'])])
    fast_history.limit_replay(control.Controller)
    fast_history.limit_replay(control.Controller)
    for i in range(500):
        control.Controller.emit(c, {'type':'external', 'history':[{'type':'user', 'text':str(i)}]})
        control.Controller.emit(c, {'type':'text','delta':str(i)})
    assert delivered == list(range(1,1001))
    assert sum(e['type']=='external' for e in c.buffer) == 1
    replay = control.Controller.replay_after
    assert replay(c, 0) is None and replay(c, 1000) == []
    assert [e['seq'] for e in replay(c, 998)] == [999,1000]
    assert replay(c, 998)[0]['history'][0]['text'] == '499'
    for i in range(600):
        control.Controller.emit(c, {'type':'text', 'delta':'a'})
    assert len(replay(c,1100)) == 500
    print('PASS: last shared history only; 1,000 live events delivered; gaps reload, recent deltas replay.')

    # Batched JSON response encoding must match native json.dumps byte-for-byte.
    from freehand import server, session
    sent = []
    class FakeHandler:
        def reply(self, status, body, mime):
            sent.append((status, body, mime))
        def json(self, payload, status=200):
            self.reply(status, json.dumps(payload, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')
    fast_history.limit_history_response(FakeHandler)
    fast_history.limit_history_response(FakeHandler)
    big_payload = {
        'state': {'id': '20261225-000000-abcdef', 'busy': False},
        'history': [{'type': 'text', 'delta': f'строка {i} "q" \\n'} for i in range(150)],
        'extra': True,
    }
    expected_bytes = json.dumps(big_payload, ensure_ascii=False).encode('utf-8')
    FakeHandler().json(big_payload, 200)
    assert sent[-1] == (200, expected_bytes, 'application/json; charset=utf-8')
    small_payload = {'state': {'id': 'x'}, 'history': [{'type': 'text', 'delta': 'ok'}]}
    FakeHandler().json(small_payload, 201)
    assert sent[-1] == (201, json.dumps(small_payload, ensure_ascii=False).encode('utf-8'), 'application/json; charset=utf-8')

    # Sidebar title cache and streaming search must match native Hub.search.
    work = base / 'proj'
    work.mkdir()
    s1 = session.create(work, interactive=True, web=True)
    (s1 / '.state').mkdir(exist_ok=True)
    (s1 / '.state/meta.json').write_text(json.dumps({'turn': 1, 'status': 'idle'}), encoding='utf-8')
    (s1 / 'transcript.json').write_text(json.dumps({'items': [{'role': 'user', 'content': 'Первая тема'}]}), encoding='utf-8')
    (s1 / 'log').mkdir(exist_ok=True)
    (s1 / 'log/journal.jsonl').write_text(
        json.dumps({'kind': 'user', 'text': 'живое сообщение два'}, ensure_ascii=False) + '\n'
        + json.dumps({'kind': 'user', 'text': 'секретное слово один'}, ensure_ascii=False) + '\n'
        + json.dumps({'kind': 'rewind', 'users': 1}) + '\n',
        encoding='utf-8',
    )
    hub = server.Hub(work)
    native_hit = hub.search('живое')
    native_miss = hub.search('секретное')
    fast_history.optimize_sidebar(server)
    fast_history.optimize_sidebar(server)
    assert session.first_user_text(s1) == 'Первая тема'
    assert session.first_user_text(s1) == 'Первая тема'
    assert hub.search('живое') == native_hit and len(native_hit) == 1
    assert hub.search('секретное') == native_miss == []
    tmp_t = s1 / '.transcript.new'
    tmp_t.write_text(json.dumps({'items': [{'role': 'user', 'content': 'Новая тема'}]}), encoding='utf-8')
    tmp_t.replace(s1 / 'transcript.json')
    assert session.first_user_text(s1) == 'Новая тема'
    assert hub.search('живое')[0]['title'] == 'Новая тема'

    # Renderer patch including scoped tick() and visibility-aware fhClock().
    fast_history.install()
    fast_history.install()
    patched_js = server.STATIC['/app.js'][0].decode('utf-8')
    assert 'function fhClock()' in patched_js and "last?.matches('.turn.live')" in patched_js
    print('PASS: batched history JSON, cached sidebar titles, streaming search, scoped tick/fhClock.')


if __name__ == '__main__':
    with tempfile.TemporaryDirectory(prefix='fh-read-test-') as tmp:
        os.environ.update(HOME=tmp, FREEHAND_HOME=tmp)
        run(Path(tmp))
