"""Web-only presentation and optional Responses mode for Freehand 0.1.5."""

from pathlib import Path

ASTRA = 'gpt-6.3-astra'
MODE = 'persistent'


def supported(cfg, model=None):
    from freehand.runtime.agent import plan_signs
    # A compatible API, gateway or deployment alias need not support the beta.
    return (
        (cfg.get('model') if model is None else model) == ASTRA
        and cfg.get('provider') == 'openai-responses'
        and str(cfg.get('api_base')).rstrip('/') == 'https://api.openai.com/v1'
        and not cfg.get('gateway') and not cfg.get('accounts')
        and not plan_signs(cfg)  # ChatGPT sign-in rejects the required hosted clock tool
    )


def install_persistent():
    """Use Freehand's picker, without saving a fictitious effort in config.json.

    The selection belongs to this web controller only. In particular, opening the
    same chat in the CLI or creating a new chat must not opt into a 24h budget.
    """
    from freehand import session
    from freehand.control import Controller, ControlError
    from freehand.runtime.providers import Responses

    native_levels, native_fit = session.model_efforts, session.fit_effort
    native_configure, native_state = Controller.configure, Controller.state
    native_body = Responses.body

    def levels(config, model=None):
        fixed = native_levels(config, model)
        return [*fixed, MODE] if fixed and supported(config, model) else fixed

    def fit(effort, efforts):
        # Never choose Persistent as the nearest numeric level on a model change.
        if efforts and efforts[-1] == MODE:
            if effort == MODE:
                return effort
            efforts = efforts[:-1]
        return native_fit(effort, efforts)

    def configure(self, key, value):
        if key == 'reasoning_effort' and value == MODE:
            with self.lock:
                if MODE not in levels(self.agent.cfg, self.pending.get('model')):
                    raise ControlError('Persistent requires GPT-6.3 Astra on the OpenAI Responses API.')
                if self.busy:
                    self.pending[key] = value  # handled by native apply_pending after this turn
                else:
                    self.agent._fh_persistent = True
            return
        native_configure(self, key, value)
        if key in ('reasoning_effort', 'model') and key not in self.pending:
            self.agent._fh_persistent = False

    def state(self):
        info = native_state(self)
        selected = getattr(self.agent, '_fh_persistent', None)
        if selected and MODE in info['efforts'] and 'model' not in self.pending:
            info['studio_previous_effort'] = info['reasoning_effort']
            info['reasoning_effort'] = MODE
        return info

    def body(self, agent, plan):
        request = native_body(self, agent, plan)
        # SummaryRequest delegates attribute reads to its parent, but is not a user turn.
        if not vars(agent).get('_fh_persistent'):
            return request
        if not supported(agent.cfg) or request['model'] != ASTRA:
            raise ValueError('Persistent is not supported by this model or connection.')
        # https://developers.openai.com/api/docs/guides/persistent-reasoning
        # Keep the original input (including server-issued timing items) for tool continuations.
        reasoning = request['reasoning']
        reasoning.pop('effort', None)
        reasoning['experimental'] = {'persistent': {'deadline': '24h'}}
        if not any(tool.get('type') == 'clock' for tool in request['tools']):
            request['tools'] = [*request['tools'], {'type': 'clock'}]
        return request

    session.model_efforts, session.fit_effort = levels, fit
    Controller.configure, Controller.state = configure, state
    Responses.body = body



def effort_value(body):
    """Only a wire field, never an inference from config or the selected dot."""
    if not isinstance(body, dict):
        return None
    reasoning = body.get('reasoning')
    if isinstance(reasoning, dict):
        exp = reasoning.get('experimental')
        if isinstance(exp, dict) and exp.get('persistent'):
            return 'persistent'
        value = reasoning.get('effort')
    else:
        value = body.get('reasoning_effort')
    return value if isinstance(value, str) and 0 < len(value) <= 32 and value.isascii() and value.isalnum() else None


def install_live_effort():
    """Read main web-controller requests only. No polling, prompt changes or stored payloads."""
    import contextlib
    import json
    from freehand.control import Controller

    init, state, size = Controller.__init__, Controller.state, Controller._journal_size

    def start(c, *args, **kwargs):
        c._studio_wire = None
        c._studio_seen = None
        init(c, *args, **kwargs)
        agent = c.agent
        sending, attempt, stream = agent.sending, agent._send_once, agent._on_stream

        def publish(data):
            with c.lock:
                if c._studio_wire == data:
                    return
                c._studio_wire = data
                relay = getattr(c, '_studio_relay', None)
                if relay:
                    with contextlib.suppress(OSError):
                        relay(data)
                c.emit({'type':'studio_wire', 'id':c.dir.name, 'wire':data})

        def request(body, *args, **kwargs):
            result = sending(body, *args, **kwargs)
            if c.busy and not agent._compacting and isinstance(body, dict):
                model = body.get('model')
                wire = {'model': model[:160] if isinstance(model, str) else '',
                        'sent':effort_value(body), 'live':True}
                # The actual attempt can still be in flight when Auto switches.
                # Use its local credential slot, never the next planned route.
                n = getattr(agent, '_fh_api_slot', None)
                if type(n) is int and n > 0 and agent.meta.get('auth') == 'chatgpt':
                    wire['api_slot'] = n
                publish(wire)
            return result

        def receive(kind, data):
            if (kind in ('response.created', 'response.in_progress') and c._studio_wire
                    and c._studio_wire.get('live') and not agent._compacting):
                value = effort_value(data.get('response')) if isinstance(data, dict) else None
                if value:
                    publish({**c._studio_wire, 'reported':value})
            return stream(kind, data)

        def once(*args, **kwargs):
            try:
                return attempt(*args, **kwargs)
            finally:
                if c._studio_wire and c._studio_wire.get('live'):
                    publish({**c._studio_wire, 'live':False})

        agent.sending, agent._on_stream, agent._send_once = request, receive, once

    def remote(c):
        # Follow the existing shared-turn receipt, never an old request log or an idle profile.
        try:
            data = json.loads((c.dir / '.state/fh-turn.json').read_bytes())
            if data.get('active') and isinstance(data.get('wire'), dict) and c.locked_elsewhere():
                return data['wire']
        except (OSError,ValueError,AttributeError):
            pass
        return None

    def snapshot(c):
        info = state(c)
        if not c.busy:
            c._studio_wire = None
        info['studio_wire'] = remote(c) if info.get('elsewhere') else c._studio_wire
        return info

    def check(c):
        if getattr(c, 'elsewhere', False) and c.listeners and not c.busy:
            try:
                st = (c.dir / '.state/fh-turn.json').stat()
                stamp = (st.st_ino, st.st_mtime_ns)
            except OSError:
                stamp = None
            if c._studio_seen != stamp:
                c._studio_seen = stamp
                with c.lock:
                    if not c.busy and c.elsewhere:
                        c.emit({'type':'studio_wire', 'id':c.dir.name, 'wire':remote(c)})
        return size(c)

    Controller.__init__, Controller.state, Controller._journal_size = start, snapshot, check
    return remote


def install_meter(server, remote_wire):
    import os, sys, runpy
    from functools import lru_cache
    original = server.Handler.post

    @lru_cache(maxsize=1)
    def cache_reader():
        return runpy.run_path(str(Path.home()/'.local/bin/fh-slots-json'))['read_cached_limits']

    def meter(hub, sid):
        home = int(os.environ.get('FH_SLOT', '0'))
        if not 1 <= home <= 500:
            return {}
        target, expected = home, None
        controller = hub.controllers.get(sid) if isinstance(sid, str) else None
        auto = sys.modules.get('auto_chat')
        if controller and auto and auto.shared(controller.dir) and auto.supported(controller.agent.cfg):
            st = auto._raw_load(controller.dir)
            if st.get('mode') == 'auto':
                wire = (controller._studio_wire if controller.busy else remote_wire(controller)) or {}
                target = (wire.get('api_slot') if wire.get('live') else None) or st.get('current')
                expected = next((e.get('key') for e in st.get('order',[]) if e.get('n')==target),None)
                if not expected:
                    return {}
        if type(target) is not int or not 1 <= target <= 500:
            return {}
        response = dict(slot=target,plan='#'+str(target),state='missing',windows=[])
        if auto:
            p = auto.profile(target)
            if (not p or (expected and p.get('key') != expected) or p.get('status')!='ok'
                    or p.get('stale') or (expected and not (p.get('signal') or auto.usable_meter(p)))):
                return response
            windows=[(mins,p.get(k),p.get('resets',{}).get(k)) for mins,k in [(300,'five_hour'),(10080,'week')]]
        else:
            folder = Path.home()/f'.freehand-{home}'
            if folder.is_symlink():return response
            row = cache_reader()(folder)
            if row.get('state')!='ok' or row.get('stale'):return response
            windows=[(w.get('minutes'),w.get('remaining_percent'),w.get('resets_at')) for w in row.get('windows',[])]
        response['windows'] = [dict(minutes=m,used_percent=100-x,resets_at=r) for m,x,r in windows
                               if m in (300,10080) and isinstance(x,(int,float)) and 0<=x<=100]
        if response['windows']:response['state']='ok'
        return response

    def post(handler,parts,data):
        if parts==['api','fh-plan-cache']:
            try:return meter(handler.hub,data.get('id'))
            except (OSError,ValueError,TypeError,AttributeError,KeyError):return {}
        return original(handler,parts,data)
    server.Handler.post=post


def install():
    from freehand import __version__, server

    if __version__ != '0.1.5' or getattr(server, '_fh_studio', False):
        return
    files = server.STATIC
    page, html_type = files['/']
    script, js_type = files['/app.js']
    panels, css_type = files['/panels.css']
    workbench, wb_type = files['/workbench.js']
    css = Path(__file__).with_name('studio.css').read_bytes()
    quick = Path(__file__).with_name('studio.js').read_bytes()

    # Change only the static templates, once at startup. No observer, new JS
    # bundle, or work on history replay / incoming Markdown frames.
    def replace(source, start, end, replacement):
        if source.count(start) != 1:
            raise ValueError(f'Unexpected Freehand template: {start!r}')
        a = source.index(start)
        b = source.index(end, a + len(start)) if end else a + len(start)
        return source[:a] + replacement + source[b:]

    page = replace(page, b'<script src="/pen.js">', b'<div id="app">', b'')
    page = replace(page, b'<span class="logo">', b'<span class="brand-tools">',
                   b'<span class="logo">Freehand</span>\n      ')
    script = replace(script, b'  const brand = el("div", "welcome-brand");', b'  const ready = !view.overview',
                     b'  box.append(el("div", "welcome-brand"));\n')
    script = replace(script, b'  const title = el("h2", "welcome-title welcome-tagline");', b'  if (view.overview)',
                     b'  box.append(el("h2", "welcome-title welcome-tagline", "What should we build?"));\n')
    # Reuse the browser's existing appearance preferences and keyboard controls.
    anchor = b'    document.documentElement.dataset.density = prefs.density;'
    workbench = replace(workbench, anchor, None, anchor + b'''
    document.documentElement.dataset.studio = prefs.studio || "graphite";
    const today = new Date();
    const winter = today.getMonth() === 11 || (today.getMonth() === 0 && today.getDate() <= 14);
    document.documentElement.toggleAttribute("data-winter", prefs.winter === "on" ||
      ((prefs.winter || "auto") === "auto" && winter));''')
    anchor = b'        card(tr("Density",'
    workbench = replace(workbench, anchor, None, b'''        card("Freehand Studio", "Palette", Object.assign(seg(
          [["graphite", "Graphite"], ["glacier", "Glacier"], ["dusk", "Dusk"]], prefs.studio || "graphite",
          v => { change("studio", v); open("appearance"); }), {className: "seg studio-palette"})),
        card("Snowflakes", "Auto: Dec 1 - Jan 14", seg(
          [["auto", "Auto"], ["on", "On"], ["off", "Off"]], prefs.winter || "auto",
          v => { change("winter", v); open("appearance"); })),
''' + anchor)

    # Only local, identity-checked readings, never a provider request on hover.
    script = replace(script, b'async function drawService(', b'function drawModel() {', b'''
let studioQuotaTimer;
function meterKey(){
  const s=view.state, a=s?.fh_auto, wire=s?.studio_wire;
  return JSON.stringify([view.session,a?.mode,a?.current,(s?.busy||s?.elsewhere)&&wire?.live?wire.api_slot:null]);
}
function redrawMeter(){
  if(serviceLimits.name==='ChatGPT plan') void drawService(serviceLimits.name);
}
async function drawService(name) {
  const key=name==='ChatGPT plan'?meterKey():name;
  const changed=serviceLimits.key!==key;
  if(changed){
    clearTimeout(studioQuotaTimer);
    Object.assign(serviceLimits,{name,key,item:null,at:0,drawn:''});
    paintService();
  }
  if(name!=='ChatGPT plan'||document.hidden||serviceLimits.asking)return;
  const later=()=>{clearTimeout(studioQuotaTimer);studioQuotaTimer=setTimeout(redrawMeter,Math.max(1,10000-(Date.now()-serviceLimits.at)));};
  if(!changed&&Date.now()-serviceLimits.at<10000){later();return;}
  serviceLimits.asking=true;
  serviceLimits.at=Date.now();
  try {
    const found=await api('/api/fh-plan-cache',{id:view.session||null});
    if(serviceLimits.key===key)serviceLimits.item=found;
  } catch { if(serviceLimits.key===key)serviceLimits.item=null; }
  finally {
    serviceLimits.asking=false;
    if(key!==serviceLimits.key||meterKey()!==key){redrawMeter();}
    else {paintService();if(!document.hidden)later();}
  }
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearTimeout(studioQuotaTimer);else redrawMeter();});
window.addEventListener('freehand-state',redrawMeter);

''')
    script = script.replace(b'[name, windows.map(left)]',b'[name,item?.slot,windows.map(left)]')
    script = script.replace(b'if (first) node.prepend(ring(left(first)));', b'''if(first){
      const mark=ring(left(first));mark.dataset.slot=item.slot;
      mark.setAttribute('aria-label',`#${item.slot}: ${left(first)}%`);node.prepend(mark);
    }else if(name==='ChatGPT plan'){
      const mark=el('span','quota-ring');mark.style.cssText='opacity:.42;background:currentColor';
      node.title=(item?.slot?'#'+item.slot+' - ':'')+'No current reading';node.prepend(mark);
    }''')
    # Keep the two status messages, not the always-on keyboard cheat sheet.
    script = replace(script, b'  const left = stopping ?', b'\n}', b'''  const left = stopping ? "Stopping..."
    : !busy && view.state?.elsewhere ? "Working in another Freehand window or terminal: followed here as it goes" : "";
  $("hint").hidden = !left;
  $("hint").textContent = left;''')

    # Don't silently upgrade an old, time-limited draft to a full Persistent turn.
    anchor = b'view.next = recall("next", null);'
    script = replace(script, anchor, None, anchor + b'''
if (String(view.next?.reasoning_effort).startsWith("persistent")) {
  delete view.next.reasoning_effort;
  keep("next", view.next);
}
''')
    anchor = b'  chip.replaceChildren(modelName(model, modelLabel(model)));'
    script = replace(script, anchor, None, anchor + b'\n  chip.classList.toggle("studio-active", effort === "persistent");')
    anchor = b'function fitEffort(effort, offered) {'
    script = replace(script, anchor, None, anchor + b'''
  if (offered?.includes("persistent")) {
    if (effort === "persistent") return effort;
    offered = offered.filter(e => e !== "persistent");
  }''')
    # The native focus() closes the popover before the active rail can render.
    anchor = b'const setEffort = guard(async (effort) => {'
    script = replace(script, anchor, None, b'const setEffort = guard(async (effort, focusInput = true) => {')
    anchor = b'  input.focus();\n});\nconst effortNow = '
    script = replace(script, anchor, None, b'  if (focusInput) input.focus();\n});\nconst effortNow = ')
    # The quick view reuses setEffort; /model still opens the full native list.
    anchor = b'function pickModelAndEffort() {'
    script = replace(script, anchor, None, quick + b'\n' + anchor)
    script = replace(script, b'$("model").addEventListener("click", () => pickModelAndEffort());', None,
                     b'$("model").addEventListener("click", studioEffort);')
    script = replace(script, b'() => pickEffort($("model"))', None, b'studioEffort')
    script = replace(script, b'if (document.querySelector(".pop.models")) closeMenus();', None,
                     b'if (document.querySelector(".pop.models, .studio-fast")) closeMenus();')
    script = replace(script, b'  const efforts = el("div", "efforts");', b'  const place = () => {', b'''
  const efforts = el("button", "studio-back");
  efforts.type = "button";
  efforts.append(icon("back"), el("span", "name", modelLabel(modelNow())));
  const levels = effortsFor(modelNow());
  if (levels.length) efforts.append(el("span", "effort", effortName(effortNow(), levels)));
  efforts.addEventListener("click", () => { closeMenus(); if (levels.length) studioEffort(); else input.focus(); });
  pop.append(search, list, efforts);
''')
    # Keep the filtered list attached to the composer instead of leaving a gap.
    anchor = b'    lastQuery = q;\n    mark();\n  };\n  search.addEventListener("input", draw);'
    script = replace(script, anchor, None, anchor.replace(b', draw);', b', () => { draw(); place(); });'))

    anchor = b'function show(ev) {'
    script = replace(script, anchor, None, anchor + b'''
  if (ev.type === "studio_wire") {
    if (!view.replaying && ev.id === view.session && view.state?.id === ev.id) {
      view.state.studio_wire = ev.wire;
      studioPaintWire();redrawMeter();
      if (typeof fhRenderAuto === 'function') fhRenderAuto();
    }
    return;
  }''')
    install_persistent()
    remote_wire = install_live_effort()
    install_meter(server, remote_wire)
    files['/'] = (page, html_type)
    files['/app.js'] = (script, js_type)
    files['/workbench.js'] = (workbench, wb_type)
    files['/panels.css'] = (panels + b'\n' + css, css_type)
    # In Isolated mode no agent extension is loaded to finish the UI.
    import os, runpy
    languages = Path(__file__).with_name('web_language.py')
    if os.getenv('FH_CHAT_MODE') not in ('Agents','Shared') and languages.is_file():
        runpy.run_path(str(languages))['localize'](server)
    server._fh_studio = True
