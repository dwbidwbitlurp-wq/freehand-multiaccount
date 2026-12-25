"""Offline Studio checks. Run in a separate process with Freehand 0.1.5."""
import json
import os
import runpy
import shutil
import subprocess
import tempfile
from pathlib import Path

plugin = Path(__file__).resolve().parents[1] / 'wsl' / 'studio.py'

with tempfile.TemporaryDirectory(prefix='fh-studio-test-') as tmp:
    work = Path(tmp) / 'demo'
    work.mkdir()
    home = Path(tmp) / '.freehand-1'
    home.mkdir()
    os.environ.update(HOME=tmp, FREEHAND_HOME=str(home), XDG_CONFIG_HOME=tmp)
    cfg = dict(model='gpt-6.3-astra', provider='openai-responses', auth='none',
               api_base='https://api.openai.com/v1', reasoning_effort='xhigh', auto_titles=False)
    config = home / 'config.json'
    config.write_text(json.dumps(cfg))
    from freehand import server, session
    from freehand.control import Controller, ControlError
    from freehand.runtime.compaction import SummaryRequest
    from freehand.runtime.providers import Responses

    plugin_env = runpy.run_path(str(plugin))
    original_turn = Controller.turn
    plugin_env['install']()
    plugin_env['install']()
    assert server.STATIC['/panels.css'][0].count(b'/* Freehand Studio') == 1
    assert b'/splash.js' not in server.STATIC['/'][0]
    assert b'studio-palette' in server.STATIC['/workbench.js'][0]
    script = server.STATIC['/app.js'][0]
    assert script.count(b'function studioEffort()') == 1
    assert b'addEventListener("click", studioEffort)' in script
    assert b'studio-limits' not in script and b'studio-search' not in script
    assert b'studio-back' in script and b'studio-reset' in script
    assert Controller.turn is original_turn
    quick = script.split(b'function studioEffort()', 1)[1].split(b'function pickModelAndEffort()', 1)[0]
    assert b'prefetchModels(' not in quick and b'fetchModels(' not in quick
    assert b'["/model"' in script and b'["/effort", "reasoning effort", studioEffort]' in script

    # Use a fake clock and the installed JS. Never contact a plan or start Codex.
    node = shutil.which('node') or shutil.which('node.exe')
    if node:
        quota = script[script.index(b'let studioQuotaTimer;'):script.index(b'function drawModel() {')]
        checks = r"""
const assert = require('node:assert/strict');
let now = 100000, alarm, calls = [];
Date.now = () => now;
const setTimeout = (fn, ms) => { assert(!alarm); alarm = {fn, ms}; return alarm; };
const clearTimeout = id => { if (alarm === id) alarm = null; };
const serviceLimits = {name: null};
const paintService = () => {};
const plan = 'ChatGPT plan', item = {slot:2,state:'ok',windows:[{used_percent:25}]};
const view={session:'a',state:{}},window={addEventListener(){}},document={hidden:false,addEventListener(){}};
let hold;
const api = async (url,data) => {assert.equal(url,'/api/fh-plan-cache');calls.push(data.id);return hold || item};
(async () => {
  await drawService('OpenAI API');assert(!alarm);assert.equal(calls.length,0);
  await drawService(plan);assert.equal(alarm.ms, 10000);
  now+=9999;await drawService(plan,true);assert.equal(calls.length,1);
  now++;await Promise.all([alarm.fn(),drawService(plan,true)]);assert.equal(calls.length,2);
  assert.equal(alarm.ms,10000);
  let release;hold=new Promise(r=>release=r);now+=10000;
  const delayed=drawService(plan);view.session='b';await drawService(plan);
  assert.equal(serviceLimits.item,null);hold=null;release({slot:9});await delayed;
  await new Promise(r=>setImmediate(r));assert.equal(serviceLimits.item.slot,2);assert.equal(calls.at(-1),'b');
  await drawService('');assert(!alarm);
})().catch(e => { console.error(e); process.exitCode = 1; });
"""
        mocks, main = checks.split('(async () =>', 1)
        program = mocks.encode() + quota + b'(async () =>' + main.encode()
        subprocess.run([node, '-'], input=program, check=True, timeout=10)
        print('PASS: Plan meter: 10s cache only, no overlap, stale chat reply ignored.')

    d = session.create(work, interactive=True, web=True)
    c = Controller(d, work)
    agent = c.agent
    api = Responses()
    key = 'reasoning_effort'
    assert c.state()['efforts'][-1] == 'persistent'
    assert c.state()[key] == 'xhigh'
    original = api.body(agent, False)
    saved = [path.read_bytes() for path in (config, d / 'config.json')]
    try:
        c.configure(key, 'persistent:15')
    except ControlError:
        pass
    else:
        raise AssertionError('Retired preset enabled')
    c.configure(key, 'persistent')
    assert c.state()[key] == 'persistent'
    assert c.state()['studio_previous_effort'] == 'xhigh'
    for plan in (True, False):
        body = api.body(agent, plan)
        assert 'effort' not in body['reasoning']
        assert body['reasoning']['experimental'] == {'persistent': {'deadline': '24h'}}
        assert body['tools'].count({'type': 'clock'}) == 1
    assert saved == [path.read_bytes() for path in (config, d / 'config.json')]
    assert 'experimental' not in api.body(SummaryRequest(agent), False)['reasoning']
    issued = [{'type': name, 'id': f'i{i}', 'call_id': 'c'} for i, name in enumerate(
        ('reasoning_deadline', 'clock_call', 'clock_call_output'))]
    agent.items, _, _ = api.digest({'output': issued})
    assert api.body(agent, False)['input'] == issued
    agent.items = []
    c.configure(key, 'xhigh')
    assert api.body(agent, False) == original
    c.busy = True
    c.configure(key, 'persistent')
    assert api.body(agent, False) == original and c.pending[key] == 'persistent'
    c.busy = False
    assert not c.apply_pending() and c.state()[key] == 'persistent'
    c.configure('model', 'gpt-5.4')
    assert 'persistent' not in c.state()['efforts']
    assert 'experimental' not in api.body(agent, False)['reasoning']
    for different in [dict(api_base='https://example.invalid/v1'), dict(provider='openai-chat'),
                      dict(model='gpt-5.4'), dict(gateway={'api_base': 'https://example.invalid'})]:
        agent.cfg.update(cfg | different)
        assert 'persistent' not in session.model_efforts(agent.cfg)
        try:
            c.configure(key, 'persistent')
        except ControlError:
            pass
        else:
            raise AssertionError(different)
    c.closed = True
    print('PASS: Studio templates, Responses clock + deadline, continuations, no local timer, profile isolation, pending and unsupported models.')
