"""One opt-in routing decision per shared chat. No account or task is migrated."""

import contextlib
import fcntl
import hashlib
import json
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
RESUME_NOTE = (
    "Продолжи текущую задачу с последнего проверенного шага по плану. "
    "Сверь уже выполненные действия, состояние файлов и процессов. Не повторяй "
    "уже выполненные команды. Если исход действия неясен, сначала проверь его "
    "или уточни у пользователя. Не меняй цель и соблюдай исходные ограничения."
)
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
        state = read(path(chat))
        # Old versions allowed an account override even when Auto was off.
        if state.get("mode") == "pin":
            return {"mode": "off", "version": state.get("version")}
        return state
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
        resets = {}
        if left is not None and state not in BAD and state != "mismatch":
            for w in windows:
                mins = w.get("minutes")
                if w.get("remaining_percent") is None:
                    continue
                if mins not in (300, 10080):
                    other.append(float(w["remaining_percent"]))
                else:
                    value = float(w["remaining_percent"])
                    if value <= by_duration.get(mins, 100):
                        by_duration[mins] = value
                        name = "five_hour" if mins == 300 else "week"
                        stamp = w.get("resets_at")
                        resets[name] = (
                            float(stamp)
                            if isinstance(stamp, (int, float))
                            and 0 < stamp < 253402300800
                            else 0
                        )
        measured = checked if state == "ok" else row.get("last_ok")
        signal = state == "ok" and left is not None and 0 <= age < 2 * EVERY
        return dict(
            n=n,
            key=key,
            left=left,
            five_hour=by_duration.get(300),
            week=by_duration.get(10080),
            resets=resets,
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
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        AttributeError,
        OverflowError,
        auth.AuthError,
    ):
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


PRIORITIES = ("auto", "five_hour", "week", "five_hour_reset", "week_reset", "manual")


def reserve_windows(p):
    # The 4% weekly admission rule differs from the 1% in-use threshold.
    windows = set(low_windows(p, switch=True))
    if p.get("week") is not None and p["week"] < WEEK_ENTER:
        windows.add("week")
    return windows


def reset_at(p, window, now):
    stamp = p.get("resets", {}).get(window) or 0
    return stamp if stamp > now else float("inf")


def eligible_after(p, now):
    # If two windows block entry, the first reset alone cannot free the slot.
    return max((reset_at(p, w, now) for w in reserve_windows(p)), default=0)


def priority(p, mode, now):
    if mode == "manual":
        return ()  # preserve explicit order
    if p.get("left") is None:
        return (1,)
    waiting_until = eligible_after(p, now)
    if waiting_until:
        return (2, waiting_until, p["n"])
    window = "week" if mode.startswith("week") else "five_hour"
    left = p.get(window)
    remaining = -(left if left is not None else -1)
    reset = reset_at(p, window, now)
    if mode == "auto":
        return (0, left != 100, reset, remaining, -p["left"], p["n"])
    return (
        0,
        *((reset, remaining) if mode.endswith("_reset") else (remaining, reset)),
        -p["left"],
        p["n"],
    )


def next_reserve(st, old):
    now = time.time()
    mode = st.get("priority", "auto")
    pool = []
    for entry in st["order"]:
        n = entry["n"]
        if n == old or n in st.get("spent", []):
            continue
        candidate = profile(n)
        if not pickable(candidate, entry):
            continue
        if mode == "manual" and candidate["left"] is not None:
            return n
        pool.append(candidate)
    return min(pool, key=lambda p: priority(p, mode, now))["n"] if pool else None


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
        for k in (
            "mode",
            "current",
            "warm",
            "reason",
            "version",
            "open_error",
            "interval",
            "priority",
            "next_check",
            "skipped",
        )
    }


def options(chat, cfg, body):
    if not shared(chat) or not isinstance(body, dict):
        raise ValueError("Нужен общий чат.")
    if body.get("action") == "save":
        mode = body.get("mode")
        if mode not in ("auto", "off"):
            raise ValueError("Нет такого режима.")
        interval = body.get("interval", 0) if mode == "auto" else 0
        if type(interval) is not int or interval not in (0, 5, 10):
            raise ValueError("Выберите один проход или проверку раз в 5 или 10 минут.")
        ordering = body.get("priority", "auto")
        if ordering not in PRIORITIES:
            raise ValueError("Неизвестный порядок профилей.")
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
                if not isinstance(requested, list) or (not requested and not interval):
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
                    interval=interval,
                    priority=ordering,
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
        seen_keys = set()
        for n in dict.fromkeys([*selected, slot(), *available]):
            if n not in available:
                continue
            item = selected.get(n, {})
            p = available[n]
            if p["key"] in seen_keys:
                p = dict(p, blocked=True, status="duplicate")
            elif not p["blocked"]:
                seen_keys.add(p["key"])
            out.append(
                dict(
                    p,
                    reserve_low=bool(reserve_windows(p)),
                    waiting_for=sorted(reserve_windows(p)),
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


def official_reset(exc):
    # Only use a timestamp explicitly supplied with the quota error. Never
    # derive it from a generic 429, network error or local window estimate.
    try:
        obj = json.loads(exc.body)
        err = obj.get("error", obj)
        stamp = err.get("resets_at")
        if isinstance(stamp, (float, int)) and time.time() < stamp < 253402300800:
            return stamp
    except (ValueError, TypeError, AttributeError):
        pass
    return None


def step(chat, failed=None, version=None, failure="quota", deadline=None):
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
            reason = failure
        elif not p or p["key"] != entry["key"] or p["blocked"]:
            # Never send to a replacement identity. Skip an unavailable local
            # slot before sending; do not treat a server-side 403 as a quota.
            reason = "unavailable"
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
        upcoming = next_reserve(st, old)
        if reason:
            if reason in ("unavailable", "login"):
                st["skipped"] = list(dict.fromkeys([*st.get("skipped", []), old]))
            if st.get("interval"):
                hold = {
                    "since": time.time(),
                    "windows": low_windows(p, switch=True) if p else [],
                }
                if reason == "login":
                    hold["denied"] = True
                if reason == "signal":
                    hold["windows"] = watched
                if reason == "quota" and deadline:
                    hold["until"] = deadline
                if reason == "quota" and p and p.get("left") is not None:
                    hold["quota"] = {
                        k: p[k] for k in ("five_hour", "week") if p.get(k) is not None
                    }
                    hold["reset"] = p.get("resets", {})
                st["holds"] = {**st.get("holds", {}), str(old): hold}
                if upcoming is None:
                    st["reset_priority"] = {}
                    for entry in order:
                        meter = profile(entry["n"])
                        if meter and meter["key"] == entry["key"]:
                            at = eligible_after(meter, time.time())
                            if at and at != float("inf"):
                                st["reset_priority"][str(entry["n"])] = at
                        deadline = st["holds"].get(str(entry["n"]), {}).get("until")
                        if deadline:
                            st["reset_priority"][str(entry["n"])] = max(
                                deadline, st["reset_priority"].get(str(entry["n"]), 0)
                            )
                    st["waiting_since"] = time.time()
                    st["next_check"] = st["waiting_since"] + st["interval"] * 60
                    reason = "waiting"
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
        _launch(chat, launch, st["version"])
    return st


def _launch(chat, launch, version):
    try:
        preopen(chat, launch)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        with edit(chat) as current:
            if current.get("version") == version:
                current["open_error"] = True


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
        if row.get("state") not in ("pending", "ok", "error", "throttled"):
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


# No model calls to probe availability. A live turn waits on Freehand's existing
# cancellation event. Multiple web/worker processes share one scan per chat.
def waiting(st):
    return (
        st.get("mode") == "auto"
        and not st.get("current")
        and st.get("interval") in (5, 10)
        and bool(st.get("next_check"))
    )


def _unchanged(snapshot, current):
    return waiting(current) and all(
        current.get(k) == snapshot.get(k) for k in ("version", "next_check")
    )


def _ready_after_reset(p, entry, st):
    if not p or not p["signal"] or not p["linked"] or not pickable(p, entry):
        return False
    if p["checked"] <= st["waiting_since"]:
        return False
    # A missing window is not a reset. If an API quota rejection contradicted
    # the meters, require evidence of a reset, not the same cached balance.
    old = st.get("holds", {}).get(str(entry["n"]), {})
    if any(p.get(w) is None for w in old.get("windows", [])):
        return False
    if old.get("denied"):
        return False  # invalid credentials need explicit re-selection
    if old.get("until"):
        return p["checked"] >= old["until"]
    if old.get("quota"):
        for k, prev in old["quota"].items():
            if p.get(k) is not None and (
                p[k] > prev or 0 < old.get("reset", {}).get(k, 0) <= p["checked"]
            ):
                return True
        return False
    return True


def _scan(chat, snapshot):
    # The scan lock is separate from the settings lock: stopping and editing a
    # chat must work even when a meter is slow. No waiting on another scanner.
    with (chat / ".state/fh-reset.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if not _unchanged(snapshot, load(chat)) or time.time() < snapshot["next_check"]:
            return
        allowed = slots()
        ready = []
        checked = {}
        for e in snapshot["order"]:
            if not _unchanged(snapshot, load(chat)):
                return
            n = e["n"]
            if n not in allowed:
                continue
            try:
                p = profile(n)
                if not p or p["key"] != e["key"] or p["status"] == "mismatch":
                    continue
                if not p["linked"]:
                    # No meter: only a service-supplied reset time can rearm a
                    # spent account. There is no synthetic 'ping' model request.
                    until = snapshot.get("holds", {}).get(str(n), {}).get("until")
                    if e.get("unknown") and until and time.time() >= until:
                        ready.append(n)
                    continue
                if p["blocked"] and p["status"] != "throttled":
                    continue
                with profile_lease(n):
                    refresh(n, e["key"])
                p = profile(n)
                if _ready_after_reset(p, e, snapshot):
                    checked[n] = p
                    ready.append(n)
            except (
                OSError,
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                RuntimeError,
                ModelError,
                auth.AuthError,
                subprocess.SubprocessError,
            ):
                continue  # isolate a malformed cache, expired login or failed CLI
        launch = None
        with edit(chat) as st:
            if not _unchanged(snapshot, st):
                return
            if not ready:
                st["next_check"] = time.time() + 60 * st["interval"]
                return
            # Only verified entries are eligible in this round. Retain the
            # original, user-approved order for the next official reset.
            ordering = st.get("priority", "auto")
            now = time.time()

            def renewed(n):
                if n not in checked:
                    return (1,)
                if ordering == "manual":
                    return (0,)
                due = st.get("reset_priority", {}).get(str(n), float("inf"))
                return (0, due, priority(checked[n], ordering, now))

            launch = min(ready, key=renewed)
            st["reserve_check"] = time.time() + 60 * st["interval"]
            st.pop("reset_priority", None)
            st.update(
                current=launch,
                reason="reset",
                warm=None,
                open_error=False,
                spent=[e["n"] for e in st["order"] if e["n"] not in ready],
                holds={
                    k: v for k, v in st.get("holds", {}).items() if int(k) not in ready
                },
            )
            st.pop("waiting_since", None)
            st.pop("next_check", None)
        _launch(chat, launch, snapshot["version"])


def schedule_scan(chat, st):
    if not waiting(st) or time.time() < st["next_check"]:
        return
    with _lock:
        if chat in _pending:
            return
        _pending.add(chat)

    def run():
        try:
            _scan(chat, st)
        except (OSError, ValueError, KeyError, TypeError, RuntimeError):
            with contextlib.suppress(OSError, ValueError), edit(chat) as live:
                if _unchanged(st, live):
                    live["next_check"] = time.time() + 60 * live["interval"]
        finally:
            with _lock:
                _pending.discard(chat)

    threading.Thread(target=run, daemon=True, name="fh-reset").start()


def wait_for_reset(agent, chat, st):
    while waiting(st):
        agent._check_cancel()
        schedule_scan(chat, st)
        agent._sleep(1.0)  # cancel() wakes this immediately, even with no browser
        st = load(chat)
    agent._check_cancel()
    if st.get("mode") != "auto" or not st.get("current"):
        raise ModelError(0, "Ожидание сброса остановлено. Запрос не отправлен.")


def _refresh_reserves(chat, snapshot):
    """Recheck cyclic reserves independently of the current task. Never change its owner."""
    interval = snapshot.get("interval")
    if not interval or not snapshot.get("current"):
        return
    now = time.time()
    with edit(chat) as st:
        if (
            st.get("version") != snapshot.get("version")
            or not st.get("current")
            or now < st.get("reserve_check", 0)
        ):
            return
        st["reserve_check"] = now + interval * 60
    for e in snapshot["order"]:
        n = e["n"]
        if n in (snapshot["current"], snapshot.get("warm")):
            continue
        try:
            live = load(chat)
            if live.get("version") != snapshot["version"] or not live.get("current"):
                return
            if n in (live["current"], live.get("warm")):
                continue
            p = profile(n)
            if not p or p["key"] != e["key"] or p["blocked"] or not p["linked"]:
                continue
            with profile_lease(n):
                refresh(n, e["key"])
            if n not in live["spent"]:
                continue  # never spent: next_reserve will use the fresh reading
            p = profile(n)
            with edit(chat) as st:
                if (
                    st.get("version") != snapshot["version"]
                    or not st.get("current")
                    or n not in st["spent"]
                ):
                    continue
                hold = st.get("holds", {}).get(str(n), {})
                if not _ready_after_reset(
                    p, e, dict(st, waiting_since=hold.get("since", now - interval * 60))
                ):
                    continue
                st["spent"] = [v for v in st["spent"] if v != n]
                st["holds"] = {
                    k: v for k, v in st.get("holds", {}).items() if k != str(n)
                }
        except (
            OSError,
            ValueError,
            TypeError,
            KeyError,
            AttributeError,
            RuntimeError,
            ModelError,
            auth.AuthError,
            subprocess.SubprocessError,
        ):
            continue


def _schedule_reserves(chat, st):
    if (
        not st.get("interval")
        or not st.get("current")
        or time.time() < st.get("reserve_check", 0)
    ):
        return
    key = ("reserve", chat)
    with _lock:
        if key in _pending:
            return
        _pending.add(key)

    def run():
        try:
            _refresh_reserves(chat, st)
        except (OSError, ValueError):
            pass
        finally:
            with _lock:
                _pending.discard(key)

    threading.Thread(target=run, daemon=True, name="fh-reserve").start()


def pulse(chat):
    """Called by existing UI watch / worker stop loop. Only active Auto chats do I/O."""
    if not shared(chat) or not path(chat).is_file():
        return
    try:
        st = load(chat)
        if waiting(st):
            schedule_scan(chat, st)
            return
        if st.get("mode") != "auto" or not st.get("current"):
            return
        st = step(chat)
        _schedule_reserves(chat, st)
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


# Local recovery copy only, never a shared global slot or an auto-rollback.
# Write directly from the live list, not the lagging sidebar or chat title.
def checkpoint(agent):
    import tempfile

    dest = agent.state_dir / "fh-handoff.json"
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=dest.parent,
            prefix=".fh-handoff-",
            delete=False,
        ) as out:
            tmp = Path(out.name)
            json.dump(
                {"items": agent.items}, out, ensure_ascii=False, separators=(",", ":")
            )
            out.flush()
            os.fsync(out.fileno())
        os.replace(tmp, dest)
        tmp = None
        fd = os.open(dest.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    except (OSError, ValueError, TypeError) as exc:
        raise ModelError(
            0, "Не удалось сохранить точку восстановления. Переход отменён."
        ) from exc
    finally:
        if tmp is not None:
            with contextlib.suppress(OSError):
                tmp.unlink()


def preserve_text(agent, text):
    """Only a public text fragment; never promote partial tool JSON to an action."""
    from freehand.ui import said_item

    item = said_item(agent.provider.name, text)
    if not item:
        raise ModelError(0, "Формат фрагмента не поддерживается. Проверьте ответ.")
    try:
        agent.load_transcript_if_edited(when="before handoff")
        agent.items.append(item)
        checkpoint(agent)
        agent.save_transcript()
        agent.save_meta()
        agent.journal("assistant", text=text, partial=True)
        # End the partial block in the native UI. No task, turn or tool restart.
        agent.observe("model_call", turn=agent.meta["turn"])
    except (OSError, ValueError, TypeError) as exc:
        raise ModelError(
            0, "Не удалось записать фрагмент ответа. Проверьте историю."
        ) from exc


# Restrict mid-stream recovery to the plain Responses text path. Unknown events,
# tool items, refusal, steers and completed segments can have separate semantics.
TEXT_EVENTS = {
    "response.created",
    "response.in_progress",
    "response.failed",
    "error",
    "response.queued",
    "rate_limits.updated",
    "codex.rate_limits",
    "response.rate_limits.updated",
    "response.metadata",
    "response.status",
    "ping",
    "keepalive",
    "response.in_progress.updated",
    "response.output_item.added",
    "response.output_item.done",
    "response.content_part.added",
    "response.content_part.done",
    "response.output_text.delta",
    "response.output_text.done",
    "response.output_text.annotation.added",
}


def attach(agent, chat):
    """Keep the original live agent, tools, stream and transcript. Switch only between calls."""
    if not shared(chat) or getattr(agent, "_fh_routed", False):
        return
    home = slot()
    native, credentials, observe = agent.call_model, agent.credentials, agent._on_stream
    unsafe = False
    target = None
    draft = []

    def stream(kind, data):
        nonlocal unsafe
        if target and isinstance(data, dict):
            if kind not in TEXT_EVENTS and not kind.startswith(
                ("response.reasoning_summary_", "response.reasoning_text.")
            ):
                unsafe = True
            if kind == "response.created":
                draft.clear()
            elif kind in ("response.output_item.added", "response.output_item.done"):
                item = data.get("item") or {}
                typ = item.get("type")
                if typ not in ("message", "reasoning") or (
                    typ == "message" and item.get("role") != "assistant"
                ):
                    unsafe = True
                if any(c.get("type") == "refusal" for c in item.get("content") or []):
                    unsafe = True
            elif (
                kind.startswith("response.content_part.")
                and (data.get("part") or {}).get("type") != "output_text"
            ):
                unsafe = True
            elif kind == "response.output_text.delta" and isinstance(
                data.get("delta"), str
            ):
                draft.append(data["delta"])
            elif (
                kind == "response.output_text.done"
                and not draft
                and isinstance(data.get("text"), str)
            ):
                draft.append(data["text"])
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

    def attempt_with_note(resume):
        if not resume or getattr(agent, "_summary_request", None) is not None:
            return native()
        # Temporary request input only, not a second user turn or a permanent
        # system prompt. Freehand commits results and tool calls after return.
        original = agent.items
        note = agent.provider.user([dict(type="input_text", text=RESUME_NOTE)])
        agent.items = [*original, note]
        try:
            return native()
        finally:
            agent.items = original

    def call():
        nonlocal unsafe, target
        attempted = set()
        saved = False
        resume = False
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
                if waiting(st):
                    if not saved:
                        checkpoint(agent)
                        saved = True
                    problem = None
                    target = None
                    wait_for_reset(agent, chat, st)
                    # Wait can be long. Do not ignore a deliberate concurrent edit.
                    if agent.transcript_sha:
                        agent.load_transcript_if_edited(when="after quota reset")
                    resume = True
                    attempted.clear()
                    continue
                active = st.get("mode") == "auto"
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
                    if not saved:
                        checkpoint(agent)
                        saved = True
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
                unsafe = False
                draft.clear()
                try:
                    if not active:
                        return native()
                    # Respect the profile cleanup lock for the entire call, not just token lookup.
                    with profile_lease(n):
                        return attempt_with_note(resume)
                except (auth.NeedLogin, ModelError) as exc:
                    if st.get("mode") != "auto" or getattr(agent, "_compacting", False):
                        raise
                    if isinstance(exc, auth.NeedLogin) or exc.status == 401:
                        failure = "login"
                    elif exc.status in (200, 429) and exc.code in QUOTA:
                        failure = "quota"
                    else:
                        raise
                    agent._check_cancel()
                    if unsafe or agent.provider.open_calls(agent.items):
                        # A tool may be in flight. Never replay it. Retire a
                        # confirmed exhausted slot so manual resume cannot loop.
                        checkpoint(agent)
                        if failure == "quota":
                            step(
                                chat,
                                failed=n,
                                version=version,
                                deadline=official_reset(exc),
                            )
                        raise
                    fragment = "".join(draft)
                    if fragment.strip():
                        if failure != "quota":
                            raise
                        preserve_text(agent, fragment)
                        saved = True
                    elif not saved:
                        checkpoint(agent)
                        saved = True
                    resume = True
                    new = step(
                        chat,
                        failed=n,
                        version=version,
                        failure=failure,
                        deadline=official_reset(exc) if failure == "quota" else None,
                    )
                    if new.get("version") != version:
                        raise
                    if waiting(new):
                        # Drop the old exception (including HTTP stack) before a long wait.
                        problem = None
                        continue
                    if not new.get("current") or new["current"] in attempted:
                        raise
                    problem = exc
        finally:
            target = None
            draft.clear()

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
