"""Web-only model selection for one shared chat. No shared connection config."""

import hashlib
import json
import os
import uuid

from shared import atomic, read, settings, shared

EFFORT = 'reasoning_effort'


def service(cfg):
    # An alias on a different service need not mean the same model. Never copy
    # a URL or any provider settings into the shared directory.
    route = [cfg.get('provider'), (cfg.get('api_base') or '').rstrip('/')]
    if cfg.get('gateway') or cfg.get('accounts'):
        return None  # routing may change the provider and the transcript format
    return hashlib.sha256(json.dumps(route).encode()).hexdigest()[:24]


def selection(cfg, mode=None):
    # Studio versions store either a switch or a preset name in memory.
    if mode is True:
        mode = 'persistent'
    return {'model': cfg['model'], EFFORT: cfg.get(EFFORT), 'persistent': mode or None}


class Choice:
    def __init__(self, c, route, configure):
        self.configure = configure
        self.local = c.dir / 'config.json'
        self.path = c.dir / '.state' / ('fh-choice-' + route + '.json')
        self.rev = None
        self.problem = None
        if self.path.is_file():
            return
        # An existing chat starts with the last writer's selection, not the
        # defaults of whichever browser happens to reopen it first.
        cfg = c.agent.cfg
        last = c.agent.meta.get('fh_slot')
        if type(last) is int and 1 <= last <= 500:
            try:
                old = read(settings(last, c.dir.name))
                if service(old) == route and old.get('model'):
                    cfg = old
            except (OSError, ValueError):
                pass  # old slot may have been cleared
        tmp = self.path.with_name('.choice-' + uuid.uuid4().hex)
        try:
            atomic(tmp, selection(cfg))
            try:
                os.link(tmp, self.path)  # only one initializer wins
            except FileExistsError:
                pass
        finally:
            tmp.unlink(missing_ok=True)

    def save(self, c):
        atomic(self.path, selection(c.agent.cfg, getattr(c.agent, '_fh_persistent', None)))
        self.rev = None
        self.problem = None

    def refresh(self, c):
        from freehand import session

        st = self.path.stat()
        rev = st.st_ino, st.st_mtime_ns, st.st_size
        if self.rev == rev:
            return False
        choice = read(self.path)
        model, effort, mode = choice['model'], choice[EFFORT], choice.get('persistent')
        if not isinstance(model, str) or not model or (effort is not None and not isinstance(effort, str)):
            raise ValueError('Invalid model selection')
        cfg = c.agent.cfg
        if mode and isinstance(mode,str) and mode.split(':')[0]=='persistent':
            from freehand.runtime.agent import plan_signs
            if plan_signs(cfg):
                # Old ChatGPT presets used an unavailable clock tool. Keep the saved normal effort.
                mode = None
                choice = dict(choice, persistent=None)
        changed = choice != selection(cfg, getattr(c.agent, '_fh_persistent', None))
        if changed:
            offered = session.model_efforts(cfg, model)
            if mode is not None and not (
                isinstance(mode, str) and (mode == 'persistent' or mode.startswith('persistent:'))
                and 'persistent' in offered and session.fit_effort(mode, offered) == mode
            ):
                raise ValueError('Unsupported Persistent mode')
            if effort and (effort.startswith('persistent') or (offered and effort not in offered)):
                raise ValueError('Unsupported effort')
            # Recompute the receiving slot's own context window and options.
            # Never run configure() here: it would change new-chat defaults.
            changes = {}
            if model != cfg.get('model'):
                changes.update(session.model_changes(cfg, model))
                changes['model'] = model
            if changes or effort != cfg.get(EFFORT):
                changes[EFFORT] = effort
                session._atomic_write_json(self.local, {**read(self.local), **changes})
                cfg.update(changes)
            if mode:
                self.configure(c, EFFORT, mode)  # Studio validates and installs its own timer/switch
            else:
                c.agent._fh_persistent = False
        self.rev, self.problem = rev, None
        return changed


def refresh(c, *, sending=False):
    from freehand.control import ControlError

    choice = getattr(c, '_fh_choice', None)
    if not choice or c.busy:
        return False
    with c.lock:
        if c.busy or c.closed:
            return False
        try:
            return choice.refresh(c)
        except (OSError, ValueError, KeyError, TypeError):
            choice.problem = 'Не удалось применить модель или режим этого чата. Выберите модель и режим заново.'
            if sending:
                raise ControlError(choice.problem) from None
            return False


def install(controller):
    """Use Freehand's existing watch and SSE stream, with no extra thread or history reload."""
    init, configure = controller.__init__, controller.configure
    journal_size, state = controller._journal_size, controller.state

    def start(c, *args, **kwargs):
        init(c, *args, **kwargs)
        route = service(c.agent.cfg) if shared(c.dir) else None
        if route:
            with c.lock:
                c._fh_choice = Choice(c, route, configure)
                refresh(c)

    def snapshot(c):
        changed = refresh(c)
        data = state(c)
        choice = getattr(c, '_fh_choice', None)
        if choice and choice.problem:
            data['fh_choice_problem'] = choice.problem
        if changed and c.listeners:
            c.emit({'type': 'fh_choice', 'state': data})
        return data

    def notify(c):
        if c.listeners:
            c.emit({'type': 'fh_choice', 'state': c.state()})

    def check(c):
        # Called by native watch (0.5s), also during init and mine(). Only
        # clients actually watching an idle chat need a live update.
        if c.listeners and not c.busy and refresh(c):
            notify(c)
        return journal_size(c)

    def select(c, key, value):
        choice = getattr(c, '_fh_choice', None)
        if not choice or key not in ('model', EFFORT):
            return configure(c, key, value)
        with c.lock:
            if c.busy:  # apply_pending calls this again when the turn finishes
                return configure(c, key, value)
            refresh(c)
            configure(c, key, value)
            try:
                choice.save(c)
            except OSError as exc:
                choice.rev = None
                from freehand.control import ControlError
                raise ControlError('Не удалось сохранить модель и режим чата.') from exc
            notify(c)

    controller.__init__, controller.configure = start, select
    controller._journal_size, controller.state = check, snapshot
