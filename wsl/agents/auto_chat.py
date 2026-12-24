"""One opt-in routing decision per shared chat. No account or task is migrated."""

import contextlib
import fcntl
import hashlib
import os
import runpy
import subprocess
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

from shared import atomic, read, shared, slot, slot_home, slots
from freehand.runtime import auth
from freehand.runtime.agent import ModelError, plan_signs

PREFETCH, SWITCH, EVERY = 10, 5, 10
WEEK_ENTER, WEEK_PREFETCH, WEEK_SWITCH = 4, 2, 1
BAD = {
    "signed_out",
    "denied",
    "throttled",
    "banned",
    "suspended",
    "deactivated",
    "subscription_expired",
}
QUOTA = {
    "subscription_sharing_usage_limit_exceeded",
    "usage_limit_reached",
    "quota_exceeded",
    "insufficient_quota",
}
BINDIR = Path.home() / ".local/bin"


def supported(cfg):
    return (
        cfg.get("provider") == "openai-responses"
        and str(cfg.get("api_base") or "").rstrip("/") == auth.RESOURCE.rstrip("/")
        and not cfg.get("accounts")
        and not cfg.get("gateway")
        and plan_signs(cfg)
    )


def path(chat):
    return chat / ".state/fh-auto.json"


def load(chat):
    try:
        return read(path(chat))
    except FileNotFoundError:
        return {}


@contextlib.contextmanager
def edit(chat):
    if not shared(chat) or not (chat / "session.json").is_file():
        raise ValueError("Нужен существующий общий чат.")
    with (chat / ".state/fh-auto.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = load(chat)
        before = state.copy()
        yield state
        if before != state:
            atomic(path(chat), state)


def identity(n):
    d = slot_home(n)
    if d.is_symlink() or (d / "auth.json").is_symlink():
        return "", ""
    acct = auth.Store(d).active() or {}
    subject = acct.get("subject") or acct.get("email")
    if not subject or not acct.get("refresh_token"):
        return "", ""
    stamp = str(acct.get("issuer", "")) + "\0" + str(subject)
    return hashlib.sha256(stamp.encode()).hexdigest(), str(
        acct.get("email") or ""
    ).strip().casefold()


@lru_cache(maxsize=1)
def limits():
    # Use FH Menu's exact query, error classification, backoff and cache format.
    return runpy.run_path(str(BINDIR / "fh-slots-json"))


def profile(n):
    try:
        key, email = identity(n)
        if not key:
            return None
        row = limits()["read_cached_limits"](slot_home(n))
        state = row["state"]
        checked = float(row.get("checked") or 0)
        age = time.time() - checked
        actual = str(row.get("codex_email") or "").strip().casefold()
        if actual and email and actual != email:
            state = "mismatch"
        windows = row.get("windows") or []
        values = [
            float(w["remaining_percent"])
            for w in windows
            if w.get("remaining_percent") is not None
        ]
        left = min(values) if values and all(0 <= f <= 100 for f in values) else None
        # Classify by duration, not position. A missing window is not 0%.
        by_duration = {}
        other = []
        if left is not None and state not in BAD and state != "mismatch":
            for w in windows:
                mins = w.get("minutes")
                if w.get("remaining_percent") is None:
                    continue
                if mins not in (300, 10080):
                    other.append(float(w["remaining_percent"]))
                else:
                    by_duration[mins] = min(
                        by_duration.get(mins, 100), float(w["remaining_percent"])
                    )
        measured = checked if state == "ok" else row.get("last_ok")
        signal = state == "ok" and left is not None and 0 <= age < 2 * EVERY
        return dict(
            n=n,
            key=key,
            left=left,
            five_hour=by_duration.get(300),
            week=by_duration.get(10080),
            other=min(other, default=None),
            stale=bool(row.get("stale")),
            measured=measured,
            age=max(0, int(time.time() - measured))
            if isinstance(measured, (int, float))
            else None,
            signal=signal,
            checked=checked,
            status=state,
            linked=state not in ("unlinked", "missing"),
            blocked=state in BAD or state == "mismatch",
        )
    except (ValueError, KeyError, TypeError, OSError, AttributeError):
        return None


def low_windows(p, *, switch=False):
    short = SWITCH if switch else PREFETCH
    weekly = WEEK_SWITCH if switch else WEEK_PREFETCH
    return [
        name
        for name, threshold in (
            ("five_hour", short),
            ("week", weekly),
            ("other", short),
        )
        if p.get(name) is not None and p[name] <= threshold
    ]


def pickable(p, entry, *, entering=True):
    if not p or p["blocked"] or p["key"] != entry["key"]:
        return False
    if low_windows(p, switch=True):
        return False
    if entering and p.get("week") is not None and p["week"] < WEEK_ENTER:
        return False
    return (
        p["signal"] or entry.get("unknown") or (p["linked"] and p["left"] is not None)
    )


def inspect_state(st):
    return {
        k: st.get(k)
        for k in ("mode", "current", "warm", "reason", "version", "open_error")
    }


def options(chat, cfg, body):
    if not shared(chat) or not isinstance(body, dict):
        raise ValueError("Нужен общий чат.")
    if body.get("action") == "save":
        mode = body.get("mode")
        if mode not in ("auto", "pin", "off"):
            raise ValueError("Нет такого режима.")
        chosen = []
        if mode != "off":
            if not supported(cfg):
                raise ValueError(
                    "Нужен прямой вход ChatGPT в Freehand через OpenAI Responses."
                )
            allowed = slots()
            requested = body.get("order")
            # New web clients send the primary separately. Sorting or selecting
            # reserves cannot silently make one of them the initial account.
            if mode == "auto" and "primary" in body:
                if not isinstance(requested, list) or not requested:
                    raise ValueError("Выберите хотя бы один резервный профиль.")
                requested = [body["primary"], *requested]
            if not isinstance(requested, list) or not 1 <= len(requested) <= len(
                allowed
            ):
                raise ValueError("Выберите профили для этого чата.")
            seen = set()
            for item in requested:
                n = item.get("n") if isinstance(item, dict) else None
                if type(n) is not int or n not in allowed:
                    raise ValueError("Нет такого профиля.")
                p = profile(n)
                if (
                    not p
                    or p["key"] != item.get("key")
                    or p["blocked"]
                    or p["key"] in seen
                ):
                    raise ValueError(
                        f"Профиль #{n} недоступен, дублируется или был заменён. Обновите список."
                    )
                seen.add(p["key"])
                chosen.append(
                    dict(n=n, key=p["key"], unknown=item.get("unknown") is True)
                )
            if mode == "pin" and (len(chosen) != 1 or chosen[0]["n"] != slot()):
                raise ValueError("Перейти можно только в выбранный профиль.")
        with edit(chat) as st:
            if st.get("version") != body.get("version"):
                raise ValueError(
                    "Настройки уже изменились в другом окне. Откройте их ещё раз."
                )
            previous = st.get("current") or slot()
            if mode == "auto" and "primary" in body:
                # Threshold-driven changes do not change the edit version. Check
                # the active account too, under the same lock as step().
                if (
                    st.get("current") != body.get("expected_current")
                    or chosen[0]["n"] != previous
                ):
                    raise ValueError(
                        "Основной профиль сменился. Снова откройте «Авто»."
                    )
                if st.get("current") and not any(
                    old["n"] == previous and old["key"] == chosen[0]["key"]
                    for old in st["order"]
                ):
                    raise ValueError(
                        "В основном профиле сменился аккаунт. Проверьте вход."
                    )
                # This is the explicitly displayed primary, not an unselected reserve.
                # A missing meter must not silently replace it on first activation.
                chosen[0]["unknown"] = True
            # Editing a queue must not launch a second copy of the preloaded tab.
            keep_warm = (
                mode == "auto"
                and "primary" in body
                and st.get("warm")
                and not st.get("open_error")
                and any(i["n"] == st["warm"] and i in st["order"] for i in chosen[1:])
            )
            warm = st.get("warm") if keep_warm else None
            watched = st.get("warm_windows", []) if keep_warm else []
            st.clear()
            if chosen:
                st.update(
                    mode=mode,
                    order=chosen,
                    version=uuid.uuid4().hex,
                    reason="selected",
                    current=chosen[0]["n"],
                    entering=chosen[0]["n"] != previous,
                    warm=warm,
                    warm_windows=watched,
                    spent=[],
                )
            else:
                st.update(mode="off", version=uuid.uuid4().hex)
        if mode == "auto":
            step(chat)
    st = load(chat)
    res = dict(inspect_state(st), local=slot(), supported=supported(cfg))
    if body.get("action") == "get":
        available = {n: p for n in slots() if (p := profile(n))}
        selected = {i["n"]: i for i in st.get("order", [])}
        out = []
        for n in dict.fromkeys([*selected, slot(), *available]):
            if n not in available:
                continue
            item = selected.get(n, {})
            p = available[n]
            out.append(
                dict(
                    p,
                    reserve_low=bool(
                        low_windows(p, switch=True)
                        or (p.get("week") is not None and p["week"] < WEEK_ENTER)
                    ),
                    selected=item.get("key") == p["key"],
                    unknown=bool(item.get("unknown")),
                    spent=n in st.get("spent", []),
                )
            )
        res["rows"] = out
    return res


def preopen(chat, n):
    # Only the destination process builds its own authenticated local URL.
    # Neither a bearer token nor a browser address crosses the slot boundary.
    allow = {
        "HOME",
        "PATH",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "SHELL",
        "XDG_CONFIG_HOME",
        "WSL_DISTRO_NAME",
        "WSL_INTEROP",
        "WSLENV",
        "DISPLAY",
        "WAYLAND_DISPLAY",
        "XDG_RUNTIME_DIR",
        "TERM",
        "TZ",
    }
    env = {k: v for k, v in os.environ.items() if k in allow}
    env["FH_OPEN_CHAT"] = chat.name
    dev = subprocess.DEVNULL
    child = subprocess.Popen(
        [BINDIR / "fh-slot", str(n), "web"],
        env=env,
        cwd=Path.home(),
        stdin=dev,
        stdout=dev,
        stderr=dev,
        start_new_session=True,
    )

    # Reap short-lived requests for already running servers (and report launch errors).
    def check_open():
        try:
            rc = child.wait(timeout=4)
        except subprocess.TimeoutExpired:
            return  # New, long-lived server, not a one-shot reopen.
        if rc:
            with contextlib.suppress(OSError, ValueError), edit(chat) as st:
                if n in (st.get("warm"), st.get("current")):
                    st["open_error"] = True

    threading.Thread(target=check_open, daemon=True, name="fh-open").start()
    return child


def step(chat, failed=None, version=None):
    """Advance exactly once, including when several workers exhaust the same slot."""
    launch = None
    with edit(chat) as st:
        if st.get("mode") != "auto":
            return st
        order, old = st["order"], st["current"]
        if failed is not None and (failed != old or version != st["version"]):
            return st
        if old is None:
            return st
        entry = next(i for i in order if i["n"] == old)
        p = profile(old)
        ready = st.get("warm")
        reason = None
        watched = st.get("warm_windows", [])
        entering = st.pop("entering", False)
        if failed is not None:
            reason = "quota"
        elif not p or p["key"] != entry["key"] or p["blocked"]:
            # Never mistake an authentication or access failure for quota.
            st["reason"] = "blocked"
            return st
        elif entering and p.get("week") is not None and p["week"] < WEEK_ENTER:
            reason = "skip_week"
        elif ready and (not p["signal"] or any(p.get(w) is None for w in watched)):
            reason = "signal"
        elif not p["signal"] and p["linked"] and p["status"] in ("ok", "pending"):
            # Stale on first open is not the same as losing a live, low signal.
            # Let the first fresh sample decide, rather than consuming the queue.
            st["reason"] = "checking"
            return st
        elif exhausted := low_windows(p, switch=True):
            reason = "week" if "week" in exhausted else "five"
        elif not p["signal"] and p["status"] == "error":
            # No low-water warning: a transient outage alone does not move a live chat.
            st["reason"] = "checking"
            return st
        elif not pickable(p, entry, entering=False):
            reason = "unknown"
        elif p["signal"] and not low_windows(p):
            st["warm"] = None
            st.pop("warm_windows", None)
            if st.get("reason") in ("blocked", "low", "reserve", "checking"):
                st["reason"] = "active"
            return st
        elif not p["signal"]:
            st["reason"] = "unmetered"
            return st
        spent = st["spent"]
        upcoming = next(
            (
                i["n"]
                for i in order
                if i["n"] != old
                and i["n"] not in spent
                and pickable(profile(i["n"]), i)
            ),
            None,
        )
        if reason:
            st.update(current=upcoming, reason=reason, warm=None, spent=[*spent, old])
            st.pop("warm_windows", None)
            launch = upcoming if ready != upcoming or st.get("open_error") else None
        else:
            # Keep the running account until 5% short or 1% weekly. An already
            # opened reserve is rechecked by pickable() on every transition.
            st["warm_windows"] = low_windows(p) if upcoming else []
            st.update(warm=upcoming, reason="low" if upcoming else "reserve")
            launch = upcoming if ready != upcoming else None
        if launch:
            st["open_error"] = False
    if launch:
        try:
            preopen(chat, launch)
        except OSError:
            with edit(chat) as current:
                if current.get("version") == st["version"]:
                    current["open_error"] = True
    return st


# Shared across the browser, workers and other slots: a single limit lookup
# per active account per 10 s. Use FH Menu's lock so manual refresh cannot race.
def refresh(n, key):
    api = limits()
    root = api["CONFIG_ENV"].parent
    folder = slot_home(n)
    with (
        (root / "refresh.lock").open("a") as menu,
        (folder / ".fh-auto-check").open("a+") as stamp,
    ):
        try:
            fcntl.flock(menu, fcntl.LOCK_SH | fcntl.LOCK_NB)
            fcntl.flock(stamp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if identity(n)[0] != key:
            return
        row = api["read_cached_limits"](folder)
        now = time.time()
        if row.get("state") in BAD and not api["auto_due"](row, now):
            return
        stamp.seek(0)
        last = max(
            float(stamp.read() or 0),
            float(row.get("batch_started") or row.get("checked") or 0),
        )
        if 0 <= now - last < EVERY:
            return
        stamp.seek(0)
        stamp.truncate()
        stamp.write(str(now))
        stamp.flush()
        if row.get("state") not in ("pending", "ok", "error"):
            return
        api["fetch_codex_limits"](
            folder,
            fresh=True,
            automatic=True,
            deadline=time.monotonic() + 1,
            batch_started=now,
        )


_pending = set()
_lock = threading.Lock()


def pulse(chat):
    """Called by existing UI watch / worker stop loop. Only active Auto chats do I/O."""
    if not shared(chat) or not path(chat).is_file():
        return
    try:
        st = load(chat)
        if st.get("mode") != "auto" or not st.get("current"):
            return
        st = step(chat)
        if st.get("reason") == "blocked":
            return
        for entry in st.get("order", []):
            n = entry["n"]
            if n not in (st.get("current"), st.get("warm")):
                continue
            d = slot_home(n)
            if not (d / "codex/auth.json").is_file():
                continue
            try:
                if 0 <= time.time() - (d / ".fh-auto-check").stat().st_mtime < EVERY:
                    continue
            except FileNotFoundError:
                pass
            with _lock:
                if n in _pending:
                    continue
                _pending.add(n)

            def run(n=n, key=entry["key"]):
                try:
                    refresh(n, key)
                    step(chat)
                except (OSError, ValueError, KeyError, AttributeError):
                    pass
                finally:
                    with _lock:
                        _pending.discard(n)

            threading.Thread(target=run, daemon=True, name="fh-usage").start()
    except (OSError, ValueError, KeyError, AttributeError):
        return


@contextlib.contextmanager
def profile_lease(n):
    p = Path.home() / ".config/freehand-multi" / f"slot-{n}.lock"
    with p.open("a") as file:
        try:
            fcntl.flock(file, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ModelError(0, "Сейчас выполняется очистка профиля.") from None
        yield


def attach(agent, chat):
    """Keep the original live agent, tools, stream and transcript. Switch only between calls."""
    if not shared(chat) or getattr(agent, "_fh_routed", False):
        return
    home = slot()
    native, credentials, observe = agent.call_model, agent.credentials, agent._on_stream
    started = False
    target = None

    def stream(kind, data):
        nonlocal started
        # Never replay a partial answer, tool invocation, accepted steer or completed WS segment.
        if target and kind not in (
            "response.created",
            "response.in_progress",
            "response.failed",
            "error",
            "response.queued",
            "rate_limits.updated",
        ):
            started = True
        return observe(kind, data)

    def auth_for_request(force_refresh=False):
        if not target:
            return credentials(force_refresh)
        n = target["n"]
        if not supported(agent.cfg) or identity(n)[0] != target["key"]:
            raise ModelError(0, "Подключение изменилось. Проверьте очередь чата.")
        store = auth.Store(slot_home(n))
        token = store.access_token(force_refresh)
        if identity(n)[0] != target["key"]:
            raise ModelError(0, "В профиле сменился аккаунт.")
        return token, "chatgpt"

    def call():
        nonlocal started, target
        attempted = set()
        problem = None
        version = None
        try:
            while True:
                agent._check_cancel()
                try:
                    st = load(chat)
                    if st.get("mode") == "auto":
                        st = step(chat)
                except (OSError, ValueError, TypeError, KeyError):
                    raise ModelError(
                        0, "Невозможно прочитать очередь этого чата."
                    ) from None
                active = st.get("mode") in ("auto", "pin")
                n = st.get("current") if active else home
                if (
                    not n
                    or n in attempted
                    or (problem and st.get("version") != version)
                ):
                    if problem:
                        raise problem
                    raise ModelError(
                        0,
                        "Очередь «Авто» исчерпана. Проверьте лимиты и выберите профили заново.",
                    )
                version = st.get("version")
                attempted.add(n)
                target = None
                if active:
                    target = next((x for x in st["order"] if x["n"] == n), None)
                    p = profile(n)
                    if (
                        not target
                        or not p
                        or p["blocked"]
                        or p["key"] != target["key"]
                        or not supported(agent.cfg)
                    ):
                        raise ModelError(
                            0,
                            f"Проверьте вход и доступ профиля #{n}. Запрос не отправлен.",
                        )
                previous = agent.meta.get("fh_api_slot", home)
                agent._fh_api_slot = n
                if n != previous or (
                    active
                    and agent.meta.get("fh_api_identity") not in (None, target["key"])
                ):
                    # Encrypted reasoning and raw response IDs belong to one account only.
                    # Preserve every message, attachment, clock, tool call_id and output.
                    agent.items = [
                        {k: v for k, v in x.items() if k != "id"} if "id" in x else x
                        for x in agent.items
                        if x.get("type") != "reasoning"
                    ]
                    agent.meta["session_id"] = uuid.uuid4().hex
                    agent.saved_len = len(agent.items)
                if active or "fh_api_slot" in agent.meta:
                    agent.meta["fh_api_slot"] = n
                    agent.meta["fh_api_identity"] = target["key"] if active else None
                started = False
                try:
                    if not active:
                        return native()
                    # Respect the profile cleanup lock for the entire call, not just token lookup.
                    with profile_lease(n):
                        return native()
                except ModelError as exc:
                    if (
                        started
                        or st.get("mode") != "auto"
                        or exc.code not in QUOTA
                        or exc.status not in (200, 429)
                    ):
                        raise
                    agent._check_cancel()
                    new = step(chat, failed=n, version=version)
                    if (
                        new.get("version") != version
                        or not new.get("current")
                        or new["current"] in attempted
                    ):
                        raise
                    problem = exc
        finally:
            target = None

    agent.call_model = call
    agent.credentials = auth_for_request
    agent._on_stream = stream
    agent._fh_routed = True


def install(controller):
    init = controller.__init__
    state = controller.state
    size = controller._journal_size

    def start(c, *args, **kwargs):
        init(c, *args, **kwargs)
        if shared(c.dir):
            attach(c.agent, c.dir)

    def snapshot(c):
        result = state(c)
        if shared(c.dir):
            try:
                result["fh_auto"] = dict(inspect_state(load(c.dir)), local=slot())
            except (OSError, ValueError):
                result["fh_auto"] = {"reason": "error"}
        return result

    def check(c):
        if c.listeners and not c.busy and shared(c.dir):
            tick(c)
        return size(c)

    controller.__init__ = start
    controller.state = snapshot
    controller._journal_size = check


def tick(c):
    now = time.monotonic()
    if now < getattr(c, "_fh_next_tick", 0):
        return
    c._fh_next_tick = now + 0.9
    pulse(c.dir)
    try:
        stamp = path(c.dir).stat().st_mtime_ns
    except OSError:
        return
    if stamp != getattr(c, "_fh_auto_stamp", None) and c.listeners:
        c._fh_auto_stamp = stamp
        with c.lock:
            c.emit({"type": "fh_choice", "state": c.state()})
