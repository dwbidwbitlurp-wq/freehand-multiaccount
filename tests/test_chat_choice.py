"""Shared choice between two independent Freehand processes. No network or real profiles."""
import json
import os
import runpy
import subprocess
import sys
import tempfile
import time
from pathlib import Path

WSL = Path(__file__).resolve().parents[1] / 'wsl'
EFFORT = 'reasoning_effort'
ASTRA = 'gpt-6.3-astra'


def start(root, n):
    assert root.name.startswith('fh-choice-test-')
    slot = root / f'.freehand-{n}'
    os.environ.update(HOME=str(root), XDG_CONFIG_HOME=str(root / '.config'),
                      FH_CHAT_MODE='Shared', FH_SLOT=str(n), FREEHAND_HOME=str(slot))
    work = root / 'work'
    os.chdir(work)
    studio = runpy.run_path(str(WSL / 'studio.py'))
    studio['install']()
    runpy.run_path(str(WSL / 'agents/freehand-web.py'))['enable']()
    from freehand import server
    assert b'case "fh_choice"' in server.STATIC['/app.js'][0]
    return server.Hub(work), studio


def describe(c):
    from freehand.runtime.providers import Responses
    state = c.state()
    request = Responses().body(c.agent, False)
    reasoning = request['reasoning']
    active = reasoning.get('experimental', {}).get('persistent') == {'deadline': '24h'}
    assert active == ('clock' in {t['type'] for t in request['tools']})
    assert request['model'] == state['model']
    if active:
        assert 'effort' not in reasoning
    else:
        assert reasoning.get('effort') == state[EFFORT], reasoning
    return [state['model'], state[EFFORT], c.agent.cfg[EFFORT], active]


def peer(root, sid):
    hub, _ = start(root, 2)
    c = hub.controller(sid)
    events = []
    c.listeners.append(events.append)
    print(json.dumps(describe(c)), flush=True)
    for line in sys.stdin:
        op, *args = json.loads(line)
        if op == 'watch':
            for _ in range(65):
                if any(e['type'] == 'fh_choice' and e['state'][EFFORT] == args[0] for e in events):
                    break
                time.sleep(.05)
            else:
                raise AssertionError('No live mode change')
            assert not any('history' in e for e in events if e['type'] == 'fh_choice')
            events.clear()
        if op == 'pick':
            c.configure(*args)
        if op == 'other':
            result = describe(hub.controller(args[0]))
        else:
            result = describe(c)
        print(json.dumps(result), flush=True)
    c.closed = True


def main(root):
    conf = root / '.config/freehand-multi'
    conf.mkdir(parents=True)
    (conf / 'config.env').write_text('FH_SLOT_COUNT=3\n')
    work = root / 'work'
    work.mkdir()
    for n in (1, 2, 3):
        home = root / f'.freehand-{n}'
        home.mkdir()
        config = dict(model=ASTRA if n == 1 else 'gpt-5.4', provider='openai-responses',
                      auth='none', api_base='https://api.openai.com/v1',
                      reasoning_effort='xhigh' if n == 1 else 'low', session_titles='off',
                      projects={str(work): 'trusted'})
        (home / 'config.json').write_text(json.dumps(config))
    hub, studio = start(root, 1)
    from freehand import session
    from freehand.control import ControlError
    c = hub.create(work)
    d = c.dir
    first = [ASTRA, 'xhigh', 'xhigh', False]
    assert describe(c) == first
    separate = hub.create(work)
    defaults = root / '.freehand-2/config.json'
    previous = defaults.read_bytes()
    path = next((d / '.state').glob('fh-choice-*.json'))
    assert set(json.loads(path.read_text())) == {'model', EFFORT, 'persistent'}
    assert not (Path(d) / 'config.json').exists()
    # Old chat without a choice file, opened first by the other slot.
    old = hub.create(work)
    old.agent.save_transcript()
    old.agent.save_meta()
    next((old.dir / '.state').glob('fh-choice-*.json')).unlink()
    for run in range(2):
        with subprocess.Popen([sys.executable, '-B', __file__, str(root), d.name], text=True,
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            def read(*action):
                if action:
                    print(json.dumps(action), file=proc.stdin, flush=True)
                result = proc.stdout.readline()
                assert result, 'peer exited early'
                return json.loads(result)
            if not run:
                assert read() == first
                assert read('other', old.dir.name) == first
                assert read('other', separate.dir.name) == first
                c.configure(EFFORT, 'high')
                assert read('watch', 'high') == [ASTRA, 'high', 'high', False]
                c.configure(EFFORT, 'persistent')
                assert read('watch', 'persistent') == [ASTRA, 'persistent', 'high', True]
                assert read('other', separate.dir.name) == first
                assert defaults.read_bytes() == previous, 'sync changed profile defaults'
                assert describe(separate) == first
                if 'LIMITS' in studio:
                    c.configure(EFFORT, 'persistent:30')
                    assert read('watch', 'persistent:30') == [ASTRA, 'persistent:30', 'high', True]
                    c.configure(EFFORT, 'persistent')
                c.busy = True
                c.configure(EFFORT, 'low')
                assert read('state') == [ASTRA, 'persistent', 'high', True]
                c.busy = False
                assert not c.apply_pending()
                assert read('watch', 'low') == [ASTRA, 'low', 'low', False]
                c.configure(EFFORT, 'persistent')
            else:
                assert read() == [ASTRA, 'persistent', 'low', True]
                assert read('pick', 'model', 'gpt-5.4') == ['gpt-5.4', 'low', 'low', False]
                assert describe(c) == ['gpt-5.4', 'low', 'low', False]
                assert read('pick', EFFORT, 'high') == ['gpt-5.4', 'high', 'high', False]
                assert describe(c) == ['gpt-5.4', 'high', 'high', False]
            proc.stdin.close()
            assert proc.wait(timeout=6) == 0
    assert describe(separate) == first
    assert 'persistent' not in (d / 'config.json').read_text()
    # Unknown preset: don't quietly convert a short timer to 24h or submit stale settings.
    path.write_text(json.dumps(dict(model=ASTRA,reasoning_effort='high',persistent='persistent:9999')))
    assert c.state().get('fh_choice_problem')
    try:
        c.send('Must not submit')
    except ControlError:
        pass
    else:
        raise AssertionError('Incompatible choice must block submission')
    c.configure(EFFORT, 'low')
    assert describe(c) == ['gpt-5.4', 'low', 'low', False]
    assert not c.state().get('fh_choice_problem')
    for ctl in hub.controllers.values():
        ctl.closed = True
    print('PASS: same model / effort / Persistent on the wire, live SSE, restart, migration, pending, separate chats & defaults, unsupported mode.')


if __name__ == '__main__':
    if len(sys.argv) == 3:
        peer(Path(sys.argv[1]), sys.argv[2])
    else:
        with tempfile.TemporaryDirectory(prefix='fh-choice-test-') as temp:
            main(Path(temp))
