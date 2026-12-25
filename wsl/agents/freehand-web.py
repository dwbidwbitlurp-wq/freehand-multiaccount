"""Launcher for interactive FH Menu profiles; the installed Freehand files stay unchanged."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))


def web(pending, common):
    import threading
    import transfer
    from agents_panel import agents
    from freehand import control, server, session
    from freehand.runtime.agent import SessionBusy
    from helper_choice import auto_managed
    from shared import migrate, shared, slot, writer

    _auto_auth = threading.local()
    orig_creds_problem = session.credentials_problem

    def _creds_problem(cfg):
        if getattr(_auto_auth, "active", False):
            return None
        return orig_creds_problem(cfg)

    if common:
        session.credentials_problem = _creds_problem

    original = server.Handler.post
    send, work = control.Controller.send, control.Controller.work
    listed = server.Hub.listed_sessions
    original_state = control.Controller.state

    def state(c):
        result = original_state(c)
        if not result["busy"]:
            try:
                result["fh_action"] = transfer.action(c)
            except (OSError, ValueError):
                pass
        return result

    control.Controller.state = state
    original_row = server.Hub.row

    def row(hub, info):
        data = original_row(hub, info)
        data["fhOrigin"] = info.get("fh_origin") or (info.get("meta") or {}).get("fh_slot")
        if common and data.get('busy'):
            # Native sidebar refresh, no controller creation, quota or conversation reads.
            c = hub.controllers.get(info['id'])
            if c and shared(c.dir) and auto_chat.sidebar_auto(c.dir, c.agent.cfg):
                data['fhAutoWorking'] = True
        return data

    server.Hub.row = row

    def list_chats(hub):
        nonlocal pending
        if pending:
            pending = migrate()
        return listed(hub)

    def post(handler, parts, data):
        if len(parts) == 4 and parts[:2] == ["api", "sessions"] and parts[3] == "fh-recover":
            try:
                return transfer.handle(handler.hub.controller(parts[2]), data, guarded)
            except (OSError, ValueError, control.ControlError, SessionBusy) as exc:
                raise server.ApiError(409, str(exc)) from None
        if len(parts) == 4 and parts[:2] == ['api', 'sessions'] and parts[3] == 'fh-helper-model':
            from helper_choice import picker
            try:
                return picker(handler.hub.controller(parts[2]), data)
            except (OSError, ValueError) as exc:
                raise server.ApiError(409, str(exc)) from None
        if common and len(parts)==4 and parts[:2]==['api','sessions'] and parts[3]=='fh-auto':
            c=handler.hub.controller(parts[2])
            try:
                with c.lock:
                    cfg_copy = c.agent.cfg.copy()
                return auto_chat.options(c.dir, cfg_copy, data)
            except (OSError,ValueError,KeyError,TypeError) as exc:
                raise server.ApiError(409,str(exc) if type(exc) is ValueError else 'Не удалось прочитать очередь чата.') from None
        if parts == ["api", "fh-agents"]:
            try:
                return agents(
                    data.get("id"),
                    data.get("action", "list"),
                    data.get("name"),
                    data.get("slot"),
                    data.get("legacy", False),
                )
            except (OSError, ValueError) as exc:
                raise server.ApiError(409, str(exc)) from None
        if (
            len(parts) == 4
            and parts[:2] == ["api", "sessions"]
            and parts[3]
            in (
                "delete",
                "undo",
                "rewind",
                "branch",
                "revert-files",
                "put-back",
                "config",
                "title",
                "flag",
            )
        ):
            c = handler.hub.controller(parts[2])
            if shared(c.dir) and not (parts[3] == "config" and c.busy):
                try:
                    with writer(c.dir):
                        c.agent.sync()
                        return original(handler, parts, data)
                except (ValueError, SessionBusy) as exc:
                    raise server.ApiError(409, str(exc)) from None
        return original(handler, parts, data)

    def guarded(self, *a, _fh_expected=None, **kw):
        with self.lock:
            if _fh_expected and self.busy:
                raise ValueError(transfer.STALE)
            if not shared(self.dir):
                if _fh_expected:
                    transfer.check(self, _fh_expected)
                return send(self, *a, **kw)
            if self.busy:
                return send(self, *a, **kw)
            try:
                lease = writer(self.dir)
            except (ValueError, SessionBusy) as exc:
                raise control.ControlError(str(exc)) from None
            try:
                self.agent._fh_lease = lease
                self.agent.sync()
                self.fresh = self.fresh and not self.agent.items
                if chat_choice.refresh(self, sending=True) and self.listeners:
                    self.emit({"type": "fh_choice", "state": self.state()})
                if self.journal_size != self._journal_size():
                    self.journal_size = self._journal_size()
                    self.elsewhere = False
                    self.emit(
                        {
                            "type": "external",
                            "state": self.state(),
                            "history": control.history(self.dir),
                            "done": True,
                        }
                    )
                if _fh_expected:
                    transfer.check(self, _fh_expected)
                _auto_auth.active = auto_managed(self.agent.cfg, self.dir)
                try:
                    result = send(self, *a, **kw)
                finally:
                    _auto_auth.active = False
            except BaseException:
                self.agent._fh_lease = None
                lease.close()
                raise
            if not self.busy and self.agent._fh_lease is lease:
                self.agent._fh_lease = None
                lease.close()
            return result

    def protected(self, *a, **kw):
        lease = getattr(self.agent, "_fh_lease", None)
        handoff = transfer.start(self) if lease else None
        try:
            return work(self, *a, **kw)
        finally:
            if lease:
                with self.lock:
                    if handoff:
                        handoff.finish()
                    if self.agent._fh_lease is lease:
                        self.agent._fh_lease = None
                    lease.close()

    if common:
        import chat_choice

        chat_choice.install(control.Controller)
        import auto_chat
        auto_chat.install(control.Controller)
        control.Controller.send = guarded
        control.Controller.work = protected
    server.Handler.post = post
    server.Hub.listed_sessions = list_chats

    def inject(js, old, new):
        if js.count(old) != 1:
            raise RuntimeError("Freehand: изменился интерфейс " + old[:26])
        return js.replace(old, new)

    files = server.STATIC
    app = files["/app.js"][0].decode()
    panels = files["/panels.js"][0].decode()
    if common:
        app = inject(app, '    case "flags":', '''    case "fh_choice":
      if (!view.replaying && ev.state?.id === view.session) {
        const quick = document.querySelector(".studio-fast");
        const changed = ev.state.model !== view.state?.model ||
          ev.state.reasoning_effort !== view.state?.reasoning_effort;
        setState(ev.state);
        if (changed && quick && quick.isConnected && typeof studioEffort === "function") {
          closeMenus(); studioEffort();
        }
      }
      break;
    case "flags":''')
        app = inject(app, "function setState(state) {", "function setState(state) {\n  if (state?.fh_choice_problem) notice(state.fh_choice_problem);")
    marker = '    ["Rename", () => renameSession(id, title)],'
    app = inject(app, marker, '    ["Субагенты", () => fhAgentsFrom(id)],\n' + marker)
    if common:
        app = inject(
            app,
            '["Delete", () => deleteSession(id, title), "danger"]',
            '["Удалить из всех профилей…", () => deleteSession(id, title), "danger"]',
        )
        app = inject(
            app,
            'confirmDialog("Delete this session?"',
            'confirmDialog("Удалить чат из всех профилей FH Menu?"',
        )
    app = inject(
        app, "function drawSessionLists() {", "function drawSessionLists() {\n  fhTitleLabels();"
    )
    app = inject(
        app,
        '  if (s.pinned) {\n    const pin = icon("pin");',
        '  fhDecorateName(name, s);\n  if (s.pinned) {\n    const pin = icon("pin");',
    )
    app = inject(
        app,
        "for (const s of sessions.slice(0, count)) box.append(sessionRow(s, when(s.updated)));",
        "for (const s of sessions.slice(0, count)) if (!s.pinned || !view.overview?.pinned?.some(p=>p.id===s.id)) box.append(sessionRow(s, when(s.updated)));",
    )
    # Reuse the native answer clock. Historical stops and live turn endings
    # are rendered by different branches in Freehand 0.1.5.
    marker = '      mine.dataset.at = view.clock;'
    app = inject(app, marker, marker + '\n      fhEventTime(mine.querySelector(".acts"), ev);')
    app = inject(
        app,
        '      add(el("div", "receipt", "Stopped"));',
        '      fhEventTime(add(el("div", "receipt", "Stopped")), ev);',
    )
    marker = '        if (ev.status === "error" && view.asked) {'
    app = inject(app, marker, '        fhEventTime(receipt, ev);\n' + marker)
    app += "\n" + (ROOT / "panel.js").read_text().replace("FH_ACTIVE_SLOT", str(slot())).replace(
        "FH_CHAT_LABEL", "Общие" if common else "Личные"
    )
    marker = '  send.setAttribute("aria-label", stop ? (stopping ? "Stopping…" : "Stop") : "Send");'
    app = inject(app, marker, marker + "\n  fhDrawRecovery(send, typed);")
    marker = 'async function send(mode = "steer") {'
    app = inject(app, marker, marker + "\n  if (fhInterceptFollow()) return;")
    app += "\n" + (ROOT / "transfer.js").read_text()
    if common:
        app += "\n" + (ROOT / "auto_chat.js").read_text().replace('FH_ACTIVE_SLOT',str(slot()))
        marker = '    dot.title = s.busy ? "working" : "finished since you last looked";'
        app = inject(app, marker, marker + """
    if (s.busy && s.fhAutoWorking) {
      dot.classList.add('fh-auto-running');
      dot.title = 'Авто · в работе';
    }""")
    app = inject(
        app, "function show(ev) {", "function show(ev) {\n  if (!view.replaying) fhPulseEvent(ev);"
    )
    app += "\n" + (ROOT / "pulse.js").read_text()
    panels = inject(
        panels,
        '$("more").after(workspaceButton, panelToggle);',
        '$("more").after(workspaceButton, panelToggle); fhMount(panelToggle);',
    )
    panels = inject(
        panels, 'const TABS = [["changes",', 'const TABS = [["agents", "Агенты", "Агенты"], ["changes",'
    )
    panels = inject(
        panels,
        '    keep("freehand.panelTab", key);',
        '    keep("freehand.panelTab", key);\n    if (key === "agents") return fhAgents();',
    )
    panels = inject(panels, "const shows = { changes:", "const shows = { agents: Boolean(sid), changes:")
    # Use the native menu's focus, sizing and keyboard navigation.
    marker = '    ], "workspace-overview");'
    panels = inject(
        panels, marker,
        '      ...(view.session ? ["-", "Агенты", fhOverviewRow()] : []),\n' + marker
        + '\n    if (document.querySelector(".fh-overview-agents")) void fhUpdate();',
    )
    for key, text in [("/app.js", app), ("/panels.js", panels)]:
        files[key] = (text.encode(), files[key][1])
    files["/panels.css"] = (
        files["/panels.css"][0]
        + b"\n"
        + (ROOT / "panel.css").read_bytes()
        + b"\n"
        + (ROOT / "pulse.css").read_bytes()
        + b"\n"
        + (ROOT / "transfer.css").read_bytes(),
        files["/panels.css"][1],
    )

    # Apply last, after the native UI and FH controls. If upstream markers
    # change, keep the normal renderer rather than blocking the web server.
    import fast_history
    from freehand import export

    fast_history.optimize_reader(export)
    fast_history.optimize_sidebar(server)
    fast_history.limit_history_response(server.Handler)
    fast_history.limit_replay(control.Controller)
    try:
        fast_history.install()
    except (KeyError, ValueError, RuntimeError) as err:
        print("FH Menu: using the original history renderer:", err, file=sys.stderr)

    if common:
        import seen_sync

        try:
            seen_sync.install(server)
        except (KeyError, ValueError, RuntimeError) as err:
            print("FH Menu: using local read markers:", err, file=sys.stderr)


    import web_language
    web_language.localize(server)


def enable(browser=True):
    import shared

    common = os.environ.get("FH_CHAT_MODE") == "Shared"
    pending = shared.enable() if common else shared.enable_agents_only()
    if browser:
        try:
            web(pending, common)
        except RuntimeError as err:
            print("Панель недоступна:", err, file=sys.stderr)


if __name__ == "__main__":
    from freehand import __version__, cli

    if __version__ != "0.1.5":
        print(
            "FH Menu extension disabled: this Freehand version is unsupported. Opening private slot history.",
            file=sys.stderr,
        )
        sys.exit(cli.main())
    os.environ["FH_AGENT_HOST"] = str(os.getpid())
    args = sys.argv[1:]
    browser = args[:1] == ["web"]
    # Non-interactive automation and login commands remain local to the slot.
    if browser or not (
        any(x in args for x in ("-p", "--print", "--help", "--version"))
        or args[:1]
        and args[0]
        in ("login", "logout", "models", "mcp", "update", "doctor", "check", "skills", "gc", "status")
    ):
        enable(browser)
    sys.exit(cli.main())
