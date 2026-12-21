"""Exercise the appended browser script without a server, audio device or profile."""

import shutil
import subprocess
import unittest
from pathlib import Path

NODE = shutil.which("node") or shutil.which("node.exe")
ROOT = Path(__file__).resolve().parents[1] / "wsl" / "agents"

HARNESS = r"""
'use strict';
const assert = require('node:assert/strict');
const events = {}, nodes = {}, notes = [], tasks = new Map();
let now = 100000, serial = 0, calls = 0, jobs = [], fhLast;
Date.now = () => now;
function setTimeout(fn, delay) { tasks.set(++serial, {fn, at:now+delay}); return serial; }
function clearTimeout(id) { tasks.delete(id); }
async function tick(ms = 0) {
  const end = now + ms;
  await Promise.resolve();
  while (tasks.size) {
    const [id,t] = [...tasks].sort((a,b) => a[1].at - b[1].at)[0];
    if (t.at > end) break;
    tasks.delete(id); now = t.at; await t.fn();
    assert.ok(serial < 100, 'unexpected polling loop');
  }
  now = end;
}
function el(tag, cls, text) {
  return nodes[cls] = {children:[], dataset:{}, textContent:text,
    style:{setProperty(k,v){this[k]=v}}, setAttribute(k,v){this[k]=v},
    append(...children){this.children.push(...children)}, prepend(){}, replaceChildren(){}};
}
const addEventListener = (event,fn) => events[event]=fn;
const document = {addEventListener, createElementNS:()=>el(), querySelector:q=>q.includes('#head')?el():null};
const window = {AudioContext:class {
  state='running'; currentTime=0; resume(){return Promise.resolve()} close(){return Promise.resolve()}
  createOscillator(){return {frequency:{},connect:g=>g,start(){notes.push(this.frequency.value)},stop(){}}}
  createGain(){return {connect(){},gain:{setValueAtTime(){},linearRampToValueAtTime(){},exponentialRampToValueAtTime(){}}}}
}};
const localStorage = {getItem(){return JSON.stringify({enabled:false})},setItem(k,v){this.prefs=JSON.parse(v)}};
const view = {session:'A', state:{id:'A',context_tokens:120,context_window:200}};
const atWork = st => st && (st.busy || st.elsewhere);
const fhJobs = async sid => { assert.equal(sid,view.session); calls++; return {agents:jobs}; };
const fhButton = (cls,text,onclick) => Object.assign(el('button',cls,text), {onclick});
let shown, closed = false;
const fhNum = String, openDialog = (build,cls) => new Promise(resolve=>{
  shown = el('dialog',cls); build(shown,()=>{ closed=true; resolve(); });
});
"""

SCENARIO = r"""
(async () => {
  const state = events['freehand-state'], ring = nodes['fh-context'];
  const toggle = nodes['icon fh-sound'].onclick;
  assert.equal(ring.style['--load'],'60%');
  assert.match(ring.title,/120 .*200/);
  ring.onclick();
  assert.equal(shown['aria-label'],'Контекст чата');
  assert.equal(nodes['fh-percent'].textContent,'60%');
  assert.equal(nodes['fh-token-counts'].children.at(-1).textContent,'80');
  assert.ok(!nodes['fh-pulse-line']);
  view.state.id = 'old'; state(); assert.equal(ring.dataset.level,'unknown');
  assert.equal(nodes['fh-percent'].textContent,'—');
  view.state.id = 'A';
  view.state.context_window = 0; state(); assert.equal(ring.dataset.level,'unknown');
  view.state.context_window = 100; state(); assert.equal(ring.style['--load'],'100%');
  view.state.busy = true; state(); await tick(10000); assert.equal(calls,0);
  view.state.busy = false; state();
  assert.equal(nodes['fh-token-counts'].children.at(-1).textContent,'0');
  view.session = 'B'; state(); assert.ok(closed); view.session='A'; state();
  nodes['icon fh-sound-options'].onclick();
  assert.equal(shown['aria-label'],'Настройки звука');
  assert.ok(!nodes['fh-demos']);
  toggle(); await tick(60000); assert.equal(calls,0); assert.equal(tasks.size,0);
  assert.equal(localStorage.prefs.enabled,true); assert.equal(notes.length,0);
  fhPulseEvent({type:'turn_end',status:'done',state:{id:'old'}}); await tick(500); assert.equal(notes.length,0);
  const end = (status,seq)=>fhPulseEvent({type:'turn_end',status,seq});
  view.replaying = true; end('error',1); view.replaying = false;
  end('interrupted',2); fhPulseEvent({type:'retry'}); await tick(5000); assert.equal(notes.length,0);
  end('done',3); end('error',4); await tick(5000); assert.deepEqual(notes.splice(0),[349,277]);
  end('error',4); await tick(5000); assert.equal(notes.length,0);
  end('context_full',5); await tick(5000); assert.deepEqual(notes.splice(0),[523,698,587]);
  end('replied',6); await tick(5000); assert.deepEqual(notes.splice(0),[440,659]);
  assert.equal(localStorage.prefs.volume,80); assert.equal(localStorage.prefs.helpers,false);
  view.state.busy = true; state(); await tick(4000); assert.equal(calls,0);
  view.state.busy = false; state();
  const helpers = shown.children[2].children[0];
  assert.equal(helpers.checked,false); helpers.onchange(); assert.equal(localStorage.prefs.helpers,true);
  const job = {name:'test',slot:1,started:123,status:'running'};
  jobs = [job,{...job,name:'old',status:'done'}];
  view.state.busy = true; state(); state(); await tick(); assert.equal(calls,1);
  view.state.busy = false; state(); await tick(4000); assert.equal(notes.length,0);
  jobs = [{...job,status:'done'}]; await tick(60000);
  assert.deepEqual(notes.splice(0),[550,823.75]); assert.equal(tasks.size,0);
  assert.equal(calls,3);
  jobs = [job]; view.state.busy = true; state(); await tick();
  jobs = [{...job,status:'stopped_usage_limit'}]; await tick(4500);
  assert.equal(notes.splice(0).length,3);
  end('done',7); view.session='B'; view.state=null; state(); await tick(30000);
  assert.equal(notes.length,0); assert.equal(tasks.size,0);
  end('error',8); toggle(); await tick(30000);
  assert.equal(notes.length,0); assert.equal(tasks.size,0);
})().catch(err=>{ console.error(err); process.exitCode=1; });
"""


class PulseTest(unittest.TestCase):
    @unittest.skipUnless(NODE, "Node.js required")
    def test_synthetic_events(self):
        script = HARNESS + (ROOT / "pulse.js").read_text(encoding="utf-8") + SCENARIO
        subprocess.run([NODE, "-"], input=script.encode(), check=True, timeout=10)


if __name__ == "__main__":
    unittest.main()
