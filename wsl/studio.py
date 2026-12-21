"""Web-only presentation and optional Responses mode for Freehand 0.1.5."""

from pathlib import Path

ASTRA = 'gpt-6.3-astra'
MODE = 'persistent'


def supported(cfg, model=None):
    # A compatible API, gateway or deployment alias need not support the beta.
    return (
        (cfg.get('model') if model is None else model) == ASTRA
        and cfg.get('provider') == 'openai-responses'
        and str(cfg.get('api_base')).rstrip('/') == 'https://api.openai.com/v1'
        and not cfg.get('gateway') and not cfg.get('accounts')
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
    # Small independent patches keep the changing links out of the scrollable log.
    page = replace(page, b'<main>', None, b'''<main>
    <div class="studio-sky" aria-hidden="true">
      <svg viewBox="0 0 180 152">
        <path d="M14 100 61 77 83 19 147 48 166 104"/>
        <path class="join" d="M61 77 147 48 132 135 61 77"/>
        <path class="join alt" d="M14 100 83 19 132 135 166 104"/>
        <path class="stars" d="M14 100h0M61 77h0M83 19h0M147 48h0M166 104h0M132 135h0"/>
      </svg>
      <svg viewBox="0 0 200 234">
        <path d="M183 12 159 80 78 131 93 210 21 164"/>
        <path class="join" d="M159 80 43 41 78 131 21 164"/>
        <path class="join alt" d="M43 41 21 164M78 131 168 168 93 210"/>
        <path class="stars" d="M183 12h0M159 80h0M78 131h0M93 210h0M21 164h0M43 41h0M168 168h0"/>
      </svg>
      <svg viewBox="0 0 254 168">
        <path d="M13 22 74 65 108 143M172 101 222 14 244 87"/>
        <path class="join" d="M74 65 172 101 108 143M172 101 244 87"/>
        <path class="join alt" d="M13 22 108 143 222 14M74 65 142 31 172 101"/>
        <path class="stars" d="M13 22h0M74 65h0M108 143h0M172 101h0M222 14h0M244 87h0M142 31h0"/>
      </svg>
    </div>''')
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
        card("Winter lights", "Auto: Dec 1 - Jan 14", seg(
          [["auto", "Auto"], ["on", "On"], ["off", "Off"]], prefs.winter || "auto",
          v => { change("winter", v); open("appearance"); })),
''' + anchor)

    # Reuse the plan reader (GET, fresh=1 bypasses its 60s cache). The timer
    # exists only for a plan that actually returned quota windows.
    script = replace(script, b'async function drawService(', b'function drawModel() {', b'''
let studioQuotaTimer;
async function drawService(name, fresh = false) {
  const changed = name !== serviceLimits.name;
  if (changed) {
    clearTimeout(studioQuotaTimer);
    Object.assign(serviceLimits, { name, item: null, at: 0 });
  }
  paintService();
  if (!name || serviceLimits.asking || !(changed || (fresh && Date.now() - serviceLimits.at >= 30000))) return;
  clearTimeout(studioQuotaTimer);
  serviceLimits.asking = true;
  serviceLimits.at = Date.now();
  try {
    const found = await api("/api/workbench/limits" + (fresh ? "?fresh=1" : ""));
    if (name !== serviceLimits.name) return;
    serviceLimits.item = (found.items || []).find(item => item.service === name) || null;
    paintService();
  } catch { /* retain the last confirmed value across a connection hiccup */ }
  finally {
    serviceLimits.asking = false;
    const {name: current, item, at} = serviceLimits;
    if (name !== current) {
      if (current) void drawService(current, true);
    } else if (name === "ChatGPT plan" && item?.state === "ok" && item.windows?.length) {
      studioQuotaTimer = setTimeout(() => drawService(name, true), Math.max(1000, 30000 - (Date.now() - at)));
    }
  }
}

''')
    # Keep the two status messages, not the always-on keyboard cheat sheet.
    script = replace(script, b'  const left = stopping ?', b'\n}', b'''  const left = stopping ? "Stopping..."
    : !busy && view.state?.elsewhere ? "Working in another Freehand window or terminal: followed here as it goes" : "";
  $("hint").hidden = !left;
  $("hint").textContent = left;''')

    # Don't silently upgrade an old, time-limited draft to a full Persistent turn.
    anchor = b'view.next = recall("next", null);'
    script = replace(script, anchor, None, anchor + b'''
if (String(view.next?.reasoning_effort).startsWith("persistent:")) {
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

    install_persistent()
    files['/'] = (page, html_type)
    files['/app.js'] = (script, js_type)
    files['/workbench.js'] = (workbench, wb_type)
    files['/panels.css'] = (panels + b'\n' + css, css_type)
    server._fh_studio = True
