"""One opt-in routing decision per shared chat. No account or task is migrated."""

import contextlib
from concurrent.futures import ThreadPoolExecutor
import fcntl
import hashlib
import json
import os
import runpy
import subprocess
import stat
import threading
import time
import uuid
from functools import lru_cache
from pathlib import Path

import auto_settings as settings
from shared import atomic, read, shared, slot, slot_home, slots
from freehand.runtime import auth
from freehand.runtime.agent import ModelError, plan_signs, NON_RETRYABLE_CODES, USAGE_LIMIT_CODE
from freehand.runtime.providers import HTTPStatusError, StreamFailure

PREFETCH, SWITCH, EVERY, CACHE_TTL = 10, 2, 10, 60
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
# Only retry a failing meter after the existing provider backoff. An
# identity mismatch or a disabled account is not a fallback credential.
TEMP_METER = {"signed_out", "throttled", "denied"}
QUOTA = {
    "usage_limit_reached",
    "quota_exceeded",
    USAGE_LIMIT_CODE,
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


def _raw_load(chat):
    if any(p.is_symlink() for p in (chat,chat/'.state',path(chat))):
        raise ValueError("Недопустимый путь к настройкам чата.")
    try:
        state = read(path(chat))
        # Old versions allowed an account override even when Auto was off.
        if state.get("mode") == "pin":
            return {"mode": "off", "version": state.get("version")}
        return state
    except FileNotFoundError:
        return {}


def sidebar_auto(chat, cfg):
    """A read-only badge: never reconcile accounts or modify a waiting chat."""
    try:
        if not supported(cfg):
            return False
        state = _raw_load(chat)
        if state and state.get('source') != 'global':
            return state.get('mode') == 'auto'
        return settings.read_defaults()['enabled']
    except (OSError, ValueError, TypeError, AttributeError):
        return False


def enabled_slot(n):
    # Older installs have no helper. Existing slots remain enabled unless
    # explicitly marked; unreadable/unsafe states must not dispatch.
    try:
        helper = BINDIR / 'fh-profile'
        if helper.is_file():
            return bool(profile_tools(str(helper))['is_enabled'](n))
        folder = slot_home(n)
        if folder.is_symlink(): return False
        try: (folder/'.fh-disabled').lstat()
        except FileNotFoundError: return True
        return False
    except (OSError, ValueError, TypeError, KeyError):
        return False


@lru_cache(maxsize=1)
def profile_tools(helper):
    return runpy.run_path(helper)


def chat_origin(chat, st):
    if st.get('current'): return st['current']
    if st.get('order'): return st['order'][0]['n']
    try: return slot()
    except (TypeError,ValueError): return None


def global_version(st,policy):
    # A list operation must not write to every chat or re-read every meter.
    # Derive the same revision that the next supported live request will use.
    epoch=st.get('inherit_epoch') if st.get('source')=='global' else st.get('version')
    return "g:"+str(policy.get('version') or 'off')+":"+str(epoch or 'initial')


def apply_policy(st, policy, anchor, source, *, verified_only=True):
    order=[dict(n=e['n'],key=e['key'],unknown=False,verified_only=True) if
           verified_only or e.get('verified_only') else
           dict(n=e['n'],key=e['key'],unknown=e.get('unknown',False))
           for e in policy['order']]
    old=st.copy()
    # Retain holds/deadlines by identity even through disable/re-enable,
    # deselection, order edits and local/global mode changes.
    held=dict(old.get('retained_holds',{}))
    for e in old.get('order',[]):
        hold=old.get('holds',{}).get(str(e['n']))
        if hold: held[e['key']]=hold
        elif old.get('mode')=='auto': held.pop(e['key'],None)
    holds={str(e['n']):held[e['key']] for e in order if e['key'] in held}
    st.clear()
    st.update(source=source,mode='auto' if policy['enabled'] else 'off',order=order,
              interval=policy['interval'],priority=policy['priority'],current=None,
              version=uuid.uuid4().hex, retained_holds=held)
    if source=='global':
        st.update(policy_version=policy['version'],version=global_version(old,policy),
                  inherit_epoch=old.get('inherit_epoch') if old.get('source')=='global' else old.get('version'))
    if old.get('manual_until',0)>time.time(): st['manual_until']=old['manual_until']
    if old.get('service_pause') and not old['service_pause'].get('plan_limit'):
        st['service_pause']=old['service_pause']
    if not policy['enabled']: return
    if not policy['interval']:
        # A manual re-enable is still just a new finite pass. Re-admit only
        # held profiles for which a cached, verified post-rejection reset is
        # already available; never start background polling for one-pass.
        for e in order:
            n=e['n']; hold=holds.get(str(n))
            if hold and _ready_after_reset(profile(n),e,{
                'waiting_since':hold.get('since',time.time()),'holds':holds,'spent':[n]
            }):
                holds.pop(str(n),None)
                held.pop(e['key'],None)
    spent={int(n) for n in holds}
    st.update(holds=holds,spent=sorted(spent),generation=old.get('generation',0)+1,warm=None)
    if st.get('service_pause'):
        # Preserve an active network-outage pause if the slot is still selected;
        # if the user removed that slot, release the pause instead of bricking the chat.
        paused=st['service_pause']['slot']
        bound=st['service_pause'].get('key') or next((o['key'] for o in old.get('order',[]) if o['n']==paused),None)
        if any(e['n']==paused and e['key']==bound for e in order):
            st['current']=paused
        else:
            st.pop('service_pause',None)
    if not st.get('current'):
        for e in order:
            if e['n']==anchor and e['n'] not in spent and pickable(profile(e['n']),e,entering=(e['n']!=old.get('current'))):
                st['current']=anchor; break
    if not st['current']: st['current']=next_reserve(st,None)
    if st['current']: st['reason']='selected'
    elif st['interval']:
        now=time.time(); st.update(reason='waiting',waiting_since=now,next_check=now)
    else: st['reason']='unavailable'


def _needs_policy(st, cfg, eligible):
    return ((not st and eligible and (cfg['version'] is not None or cfg['enabled'])) or
            (st.get('source')=='global' and st.get('policy_version')!=cfg['version']))


def load(chat, *, eligible=False):
    st=_raw_load(chat)
    if st and st.get('source')!='global': return st
    if not eligible and not st: return st
    if _needs_policy(st,settings.effective_defaults(),eligible):
        with edit(chat,eligible=eligible) as current: return current.copy()
    return st


@contextlib.contextmanager
def edit(chat, *, eligible=False):
    if not shared(chat) or not (chat / "session.json").is_file():
        raise ValueError("Нужен существующий общий чат.")
    if any(p.is_symlink() for p in (chat,chat/'.state',chat/'session.json')):
        raise ValueError("Недопустимый путь к настройкам чата.")
    fd=os.open(chat/'.state/fh-auto.lock',os.O_WRONLY|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        state = _raw_load(chat)
        before = state.copy()
        if (not state and eligible) or state.get('source')=='global':
            cfg=settings.effective_defaults()
            if _needs_policy(state,cfg,eligible):
                apply_policy(state,cfg,chat_origin(chat,state),'global')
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
        state = row["state"] if enabled_slot(n) else "disabled"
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
                    val = float(w["remaining_percent"])
                    other.append(val)
                    stamp = w.get("resets_at")
                    if (
                        val <= SWITCH
                        and isinstance(stamp, (int, float))
                        and 0 < stamp < 253402300800
                    ):
                        resets["other"] = max(resets.get("other", 0), float(stamp))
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
            blocked=state in BAD or state in ("disabled","mismatch"),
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
        if mode == "manual":
            return n
        pool.append(candidate)
    return min(pool, key=lambda p: priority(p, mode, now))["n"] if pool else None


def no_meter(p):
    """No linked Codex reader, not a negative reading or a failed check."""
    return bool(p and p.get('status') in ('unlinked', 'missing') and
                not p.get('blocked') and not p.get('linked') and p.get('left') is None)


def usable_meter(p):
    """Confirmed 'ok' quota reading within the cache TTL, not stale or blocked."""
    if not (
        p
        and p.get("status") == "ok"
        and p.get("linked")
        and p.get("left") is not None
        and not p.get("stale")
        and not p.get("blocked")
    ):
        return False
    checked = p.get("checked")
    if isinstance(checked, (int, float)) and checked > 0 and checked > time.time():
        return False
    return True


def pickable(p, entry, *, entering=True):
    if not p or p["blocked"] or p["key"] != entry["key"]:
        return False
    if low_windows(p, switch=True):
        return False
    if entering and p.get("week") is not None and p["week"] < WEEK_ENTER:
        return False
    if entry.get('verified_only'):
        return no_meter(p) or bool((p['signal'] or usable_meter(p)) and not p.get('stale'))
    return (
        p["signal"] or entry.get("unknown") or (p["linked"] and p["left"] is not None)
    )


def primary_slot(st):
    # While paused there is no active account. Do not silently add the slot
    # of a different window when that window edits the waiting queue.
    return st.get("current") or (st.get("order") or [{}])[0].get("n") or slot()


def inspect_state(st):
    public = {
        k: st.get(k)
        for k in (
            "mode",
            "current",
            "warm",
            "reason",
            "version",
            "interval",
            "priority",
            "next_check",
            "manual_until",
            "service_pause",
            "skipped",
            "trial",
        )
    }
    if not st:
        public.update(mode='off',interval=5,priority='auto')
    public['source']=st.get('source','chat' if st else 'global')
    if st.get("order"):
        public["primary"] = primary_slot(st)
    return public


def options(chat, cfg, body):
    if not shared(chat) or not isinstance(body, dict):
        raise ValueError("Нужен общий чат.")
    eligible=supported(cfg)
    if not eligible:
        if body.get("action") not in ("get",None):
            raise ValueError("Авторежим недоступен для текущего подключения.")
        return dict(mode="off", source="unavailable", availability="unsupported_provider",supported=False,
                    local=slot(), current=None, rows=[], retryable=[],version=None)
    previous_state=load(chat,eligible=True)
    if body.get('action')=='inherit':
        with edit(chat,eligible=eligible) as st:
            if 'version' not in body or body['version']!=st.get('version'):
                raise ValueError('Настройки изменились. Обновите список.')
            apply_policy(st,settings.read_defaults(),chat_origin(chat,st),'global')
    if body.get("action") == "check_now":
        if not supported(cfg):
            raise ValueError("Проверьте подключение.")
        # Shared lock, not a per-window cooldown. Check the displayed round
        # as well as the version so a stale click cannot force a new pass.
        with edit(chat) as st:
            now = time.time()
            if not waiting(st) or st.get("version") != body.get("version"):
                raise ValueError("Очередь уже изменилась. Обновите окно «Авто».")
            if st.get("manual_until", 0) > now:
                raise ValueError("Проверить вручную можно раз в минуту.")
            if st["next_check"] <= now or st["next_check"] != body.get("next_check"):
                raise ValueError("Проверка уже запущена или завершилась.")
            st.update(scheduled_check=st["next_check"], next_check=now,
                      manual_at=now, manual_until=now + 60)
        schedule_scan(chat, st)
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
                old=next((e for e in previous_state.get('order',[]) if e['n']==n and e['key']==item.get('key')),None)
                if old and (not p or p['blocked'] or p['key']!=old['key']):
                    if old['key'] in seen: raise ValueError('Профиль выбран дважды.')
                    chosen.append(dict(old)); seen.add(old['key']); continue
                if (
                    not p
                    or p["key"] != item.get("key")
                    or (p["blocked"] and p["status"] not in TEMP_METER)
                    or p["key"] in seen
                ):
                    raise ValueError(
                        f"Профиль #{n} недоступен, дублируется или был заменён. Обновите список."
                    )
                seen.add(p["key"])
                chosen.append(
                    dict(n=n, key=p["key"], unknown=item.get("unknown") is True)
                )
        with edit(chat, eligible=eligible) as st:
            if st.get("version") != body.get("version"):
                raise ValueError(
                    "Настройки уже изменились в другом окне. Откройте их ещё раз."
                )
            manual_until = st.get("manual_until", 0)
            previous = primary_slot(st)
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
                if st.get("order") and not any(
                    old["n"] == previous and old["key"] == chosen[0]["key"]
                    for old in st["order"]
                ):
                    raise ValueError(
                        "В основном профиле сменился аккаунт. Проверьте вход."
                    )
                # This is the explicitly displayed primary, not an unselected reserve.
                # A missing meter must not silently replace it on first activation.
                chosen[0]["unknown"] = True
            if body.get('verified_only') is True:
                for selected in chosen:
                    selected.update(verified_only=True,unknown=False)
            # Keep the low-signal guard for a reserve that is still selected.
            keep_warm = (
                mode == "auto"
                and "primary" in body
                and st.get("warm")
                and any(i["n"] == st["warm"] and i in st["order"] for i in chosen[1:])
            )
            warm = st.get("warm") if keep_warm else None
            watched = st.get("warm_windows", []) if keep_warm else []
            # Saving an order is not a reset. Preserve spent slots and holds
            # while cycling, including the service deadline, across arrow edits.
            strict = (body.get('verified_only') is True or st.get('source')=='global'
                      or any(e.get('verified_only') for e in st.get('order',[])))
            if mode=='off' and (st.get('order') or st.get('holds') or
                                st.get('retained_holds') or st.get('service_pause')):
                # The quick OFF action changes only mode. Settings and
                # confirmed denial evidence must survive the toggle.
                apply_policy(st,dict(order=st.get('order',[]),
                                     priority=st.get('priority','auto'),
                                     interval=st.get('interval',5),enabled=False),
                             previous,'chat',verified_only=strict)
            elif strict or (mode=='auto' and st.get('mode')=='off' and
                            (st.get('retained_holds') or st.get('service_pause'))):
                apply_policy(st,dict(order=chosen,priority=ordering,interval=interval,enabled=mode=='auto'),
                             previous,'chat',verified_only=strict)
            elif chosen and interval and "primary" in body and st.get("interval"):
                kept = {
                    i["n"]
                    for i in chosen
                    if any(
                        old["n"] == i["n"] and old["key"] == i["key"]
                        for old in st["order"]
                    )
                }
                st.update(
                    order=chosen,
                    priority=ordering,
                    interval=interval,
                    warm=warm,
                    warm_windows=watched,
                    version=uuid.uuid4().hex,
                )
                for name in ("spent", "skipped", "trial"):
                    if name in st:
                        st[name] = [n for n in st[name] if n in kept]
                for name in ("holds", "reset_priority"):
                    if name in st:
                        st[name] = {k: v for k, v in st[name].items() if int(k) in kept}
                if waiting(st):
                    # Newly authorized profiles may be checked now. Existing
                    # holds still have their original per-account not-before.
                    if len(kept) != len(chosen):
                        st["next_check"] = time.time()
                    else:
                        st["next_check"] = min(
                            st["next_check"], time.time() + 60 * interval
                        )
            elif chosen:
                st.clear()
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
                st.clear()
                st.update(mode="off", version=uuid.uuid4().hex)
            st['source']='chat'
            st.pop('policy_version',None)
            if manual_until > time.time():
                st["manual_until"] = manual_until
        if mode == "auto":
            step(chat)
    st = load(chat,eligible=eligible)
    res = dict(
        inspect_state(st),
        local=slot(),
        supported=supported(cfg),
    )
    if body.get("action") == "get":
        available = {n: p for n in slots() if (p := profile(n))}
        selected = {i["n"]: i for i in st.get("order", [])}
        out = []
        seen_keys = set()
        for n in dict.fromkeys([*selected, slot(), *available]):
            item = selected.get(n, {})
            p = available.get(n)
            if not p:
                if not item:
                    continue
                p = dict(
                    n=n,
                    key="",
                    left=None,
                    signal=False,
                    blocked=True,
                    status="signed_out",
                )
            elif item and item["key"] != p["key"]:
                p = dict(p, blocked=True, status="mismatch")
            elif p["key"] in seen_keys:
                p = dict(p, blocked=True, status="duplicate")
            else:
                seen_keys.add(p["key"])
            hold=st.get("holds",{}).get(str(n),{})
            if st.get("mode")=="off":
                hold=hold or st.get("retained_holds",{}).get(item.get("key"),{})
            retained_pause=st.get("service_pause") or {}
            service_paused=bool(retained_pause.get("slot")==n and
                                retained_pause.get("key",item.get("key"))==item.get("key"))
            out.append(
                dict(
                    p,
                    available=bool(p["key"])
                    and (not p["blocked"] or p["status"] in TEMP_METER),
                    ready=bool(not hold and not service_paused and p.get('key') and
                               pickable(p,dict(key=item.get('key',p['key']),verified_only=True))),
                    needs_login=not login_ready(n,hold),
                    hold_until=hold.get("until"),
                    hold_reason=hold.get("reason"),
                    service_paused=service_paused,
                    reserve_low=bool(reserve_windows(p)),
                    waiting_for=sorted(reserve_windows(p)),
                    selected=item.get("key") == p["key"],
                    unmetered=no_meter(p),
                    unknown=bool(item.get("unknown") or no_meter(p)),
                    spent=n in st.get("spent", []) or bool(hold) or service_paused,
                )
            )
        res["rows"] = out
        res["retryable"] = [
            p["n"]
            for p in out
            if st.get("interval")
            and p["selected"]
            and p["unknown"]
            and not p["blocked"]
            and p["left"] is None
            and ((hold := st.get("holds",{}).get(str(p["n"]),{})).get("until") or not hold or
                 hold.get("reason") in ("temporary","login","unavailable","unknown") or
                 _can_retry_unmetered(p, hold))
            and (p["spent"] or waiting(st))
        ]
    return res


def _can_retry_unmetered(p, hold):
    # Retry only a known quota response to a task on a meterless login.
    # Detaching a reader must not erase a rejection with a known balance.
    since = hold.get("since")
    return (no_meter(p) and hold.get("reason") == "quota" and not hold.get("until")
            and "quota" not in hold and not hold.get("windows")
            and type(since) in (float, int) and since > 0)


def official_reset(exc, retry_at=0):
    """Use the longest explicit service deadline; never invent a reset."""
    now = time.time()
    stamps = [retry_at]
    try:
        obj = json.loads(exc.body)
        err = obj.get("error", obj)
        stamps.append(err.get("resets_at"))
        delay = err.get("resets_in_seconds")
        if type(delay) in (int, float) and 0 < delay < 253402300800 - now:
            stamps.append(now + delay)
    except (ValueError, TypeError, AttributeError):
        pass
    return max((stamp for stamp in stamps if type(stamp) in (float, int)
                and now < stamp < 253402300800), default=None)


def _has_checkable_reserve(st, old, now):
    """True if another selected slot could become ready on an immediate scan."""
    holds = st.get("holds", {})
    spent = set(st.get("spent", []))
    interval_s = (st.get("interval") or 5) * 60
    for item in st.get("order", []):
        n = item["n"]
        if n == old:
            continue
        hold = holds.get(str(n), {})
        if hold.get("until", 0) > now:
            continue
        if not login_ready(n, hold):
            continue
        p = profile(n)
        if not p or p["key"] != item["key"]:
            continue
        if p["status"] == "mismatch" or (p["blocked"] and p["status"] not in TEMP_METER):
            continue
        fresh_ok = bool(p.get("signal") or usable_meter(p))
        if n in spent or str(n) in holds:
            if not hold:
                # Bare spent marker (e.g. from _scan reserve_windows): check if stale or reset passed.
                if not fresh_ok and not no_meter(p):
                    return True
                for w in reserve_windows(p):
                    stamp = p.get("resets", {}).get(w) or 0
                    if isinstance(stamp, (int, float)) and 0 < stamp <= now:
                        return True
                continue
            if hold.get("reason") in ("unknown", "temporary", "unavailable", "login", "signal"):
                return True
            if hold.get("plan_limit"):
                if now >= hold.get("since", 0) + interval_s:
                    return True
                continue
            if hold.get("reason") == "skip_week":
                since = hold.get("since", 0)
                stamp = p.get("resets", {}).get("week") or 0
                if (isinstance(stamp, (int, float)) and since < stamp <= now) or not fresh_ok:
                    return True
                continue
            if _can_retry_unmetered(p, hold):
                if now >= hold.get("since", 0) + interval_s:
                    return True
                continue
            if hold.get("quota") or hold.get("windows"):
                since = hold.get("since", 0)
                reset_map = hold.get("reset") or p.get("resets") or {}
                has_future = False
                for stamp in reset_map.values():
                    if not isinstance(stamp, (int, float)) or stamp <= 0:
                        continue
                    if since < stamp <= now:
                        return True
                    if stamp > now:
                        has_future = True
                if not has_future and not fresh_ok and not no_meter(p):
                    return True
            continue
        if not pickable(p, item):
            if not fresh_ok and not no_meter(p):
                return True
            for w in reserve_windows(p):
                stamp = p.get("resets", {}).get(w) or 0
                if isinstance(stamp, (int, float)) and 0 < stamp <= now:
                    return True
    return False


def step(
    chat, failed=None, version=None, failure="quota", deadline=None, generation=None, *, live_request=False, plan_limit=False
):
    """Advance exactly once, including when several workers exhaust the same slot."""
    with edit(chat) as st:
        if st.get("mode") != "auto":
            return st
        order, old = st["order"], st["current"]
        if failed is not None and (failed != old or version != st["version"]):
            return st
        if generation is not None and generation != st.get("generation", 0):
            return st  # a late response from a previous cycle
        if old is None:
            # Older Studio policies parked even the very first turn when the
            # only usable logins had no Codex reader. Only a genuine pending
            # request may recover such a snapshot before its first poll.
            if (live_request and failed is None and not st.get('spent') and
                    not st.get('holds') and not st.get('service_pause') and
                    st.get('reason') in ('waiting','unavailable') and
                    any(e.get('verified_only') for e in order)):
                n = next_reserve(st, None)
                if n is not None:
                    st.update(current=n,reason='selected',warm=None)
                    st.pop('waiting_since',None)
                    st.pop('next_check',None)
                    st.pop('manual_at',None)
                    st.pop('scheduled_check',None)
            return st
        if st.get("service_pause"):
            # A meter tick cannot override an active network-outage pause.
            if failed is None or _paused(st):
                return st
            st.pop("service_pause", None)
        entry = next((i for i in order if i["n"] == old), None)
        if entry is None:
            upcoming = next_reserve(st, old)
            st.update(
                current=upcoming,
                reason="unavailable" if upcoming else ("waiting" if st.get("interval") else "unavailable"),
                warm=None,
            )
            st.pop("warm_windows", None)
            if upcoming is None and st.get("interval"):
                now = time.time()
                st.update(waiting_since=now, next_check=now)
            return st
        p = profile(old)
        ready = st.get("warm")
        reason = None
        watched = st.get("warm_windows", [])
        entering = st.pop("entering", False)
        fresh_ok = p is not None and (p["signal"] or usable_meter(p))
        if failed is not None:
            reason = failure
        elif not p or p["key"] != entry["key"] or p["blocked"]:
            # Never send to a replacement identity. Skip an unavailable local
            # slot before sending; do not treat a server-side 403 as a quota.
            reason = "unavailable"
        elif entering and p.get("week") is not None and p["week"] < WEEK_ENTER:
            reason = "skip_week"
        elif fresh_ok and not low_windows(p) and (
            not ready or not any(p.get(w) is None for w in watched)
        ):
            st["warm"] = None
            st.pop("warm_windows", None)
            st.pop("warm_live", None)
            if st.get("reason") in ("blocked", "low", "reserve", "checking"):
                st["reason"] = "active"
            return st
        elif ready and (
            (not p["signal"] if st.get("warm_live", True) else not fresh_ok)
            or any(p.get(w) is None for w in watched)
        ):
            reason = "signal"
        elif exhausted := low_windows(p, switch=True):
            reason = "week" if "week" in exhausted else "five"
        elif not fresh_ok and p["linked"] and p["status"] == "ok" and p["left"] is not None:
            # Previously confirmed healthy balance whose cache aged past TTL
            # (e.g. long tool call or lock contention). Let pulse()/preflight
            # refresh it instead of evicting a healthy account.
            st["reason"] = "checking"
            return st
        elif not fresh_ok and p["linked"] and p["status"] == "error" and (
            not entry.get("verified_only") or p["left"] is not None
        ):
            # No low-water warning: a transient meter blip on an already-known
            # healthy account does not immediately evict it; preflight rechecks.
            st["reason"] = "checking"
            return st
        elif entry.get('verified_only') and not pickable(p, entry, entering=entering):
            reason = "unknown" if not fresh_ok else "unavailable"
        elif not fresh_ok and p["linked"] and p["status"] in ("ok", "pending"):
            # Stale on first open is not the same as losing a live, low signal.
            # Let the first fresh sample decide, rather than consuming the queue.
            st["reason"] = "checking"
            return st
        elif not pickable(p, entry, entering=False):
            reason = "unknown"
        elif not fresh_ok:
            st["reason"] = "unmetered"
            return st
        if st.get("interval") and st.get("spent"):
            # Zero-I/O cache revival: if Studio or another worker already wrote
            # a fresh post-hold reading for a previously spent metered slot,
            # make it eligible before falling through to unmetered slots or wait.
            now_rev = time.time()
            revived_any = False
            for item in order:
                rn = item["n"]
                if rn == old or rn not in st["spent"]:
                    continue
                hold = st.get("holds", {}).get(str(rn), {})
                if hold.get("until", 0) > now_rev:
                    continue
                rp = profile(rn)
                if not rp or not rp.get("linked"):
                    continue
                probe_st = dict(
                    st,
                    waiting_since=hold.get(
                        "since",
                        st.get("waiting_since", now_rev - st["interval"] * 60),
                    ),
                )
                if _ready_after_reset(rp, item, probe_st):
                    st["spent"] = [v for v in st["spent"] if v != rn]
                    st["skipped"] = [v for v in st.get("skipped", []) if v != rn]
                    st["holds"] = {
                        k: v for k, v in st.get("holds", {}).items() if k != str(rn)
                    }
                    revived_any = True
            if revived_any:
                st["revived"] = st.get("revived", 0) + 1
        spent = st["spent"]
        upcoming = next_reserve(st, old)
        if reason:
            now = time.time()
            # Only run an immediate full scan when no reserve is already ready.
            immediate = (
                upcoming is None
                and bool(st.get("interval"))
                and (
                    (
                        reason in ("quota", "unknown", "unavailable", "temporary", "login")
                        and any(e.get("verified_only") for e in order)
                    )
                    or _has_checkable_reserve(st, old, now)
                )
            )
            if old in st.get("trial", []):
                st["trial"] = [n for n in st["trial"] if n != old]
            if reason in ("unavailable", "login", "temporary"):
                st["skipped"] = list(dict.fromkeys([*st.get("skipped", []), old]))
            if st.get("interval") or reason in ("quota", "login", "temporary", "unavailable"):
                hold = {
                    "reason": reason,
                    "since": now,
                    "windows": low_windows(p, switch=True) if p else [],
                }
                if reason == "login":
                    hold["denied"] = True
                    hold["auth_stamp"] = auth_stamp(old)
                if reason == "signal":
                    hold["windows"] = watched
                if reason == "quota":
                    if plan_limit:
                        hold["plan_limit"] = True
                        cooldown = st["interval"] * 60 if st.get("interval") else 0
                        until = max(now + cooldown if cooldown else 0, deadline or 0)
                        if until > now:
                            hold["until"] = until
                    else:
                        if deadline:
                            hold["until"] = deadline
                        if p and p.get("left") is not None:
                            hold["quota"] = {
                                k: p[k] for k in ("five_hour", "week") if p.get(k) is not None
                            }
                            hold["reset"] = p.get("resets", {})
                elif reason in ("temporary", "unavailable"):
                    cooldown = st["interval"] * 60 if st.get("interval") else 0
                    until = max(now + cooldown if cooldown else 0, deadline or 0)
                    if until > now:
                        hold["until"] = until
                st["holds"] = {**st.get("holds", {}), str(old): hold}
                if upcoming is None and st.get("interval"):
                    st["reset_priority"] = {}
                    for item in order:
                        meter = profile(item["n"])
                        if meter and meter["key"] == item["key"]:
                            at = eligible_after(meter, now)
                            if at and at != float("inf"):
                                st["reset_priority"][str(item["n"])] = at
                        item_deadline = st["holds"].get(str(item["n"]), {}).get("until")
                        if item_deadline:
                            st["reset_priority"][str(item["n"])] = max(
                                item_deadline, st["reset_priority"].get(str(item["n"]), 0)
                            )
                    st.pop("trial", None)
                    st["waiting_since"] = now
                    st["next_check"] = now + (0 if immediate else st["interval"] * 60)
                    reason = "waiting"
            st.update(current=upcoming, reason=reason, warm=None, spent=[*spent, old])
            st.pop("warm_windows", None)
            st.pop("warm_live", None)
        else:
            # Keep the running account until 2% short or 1% weekly. An already
            # opened reserve is rechecked by pickable() on every transition.
            st["warm_windows"] = low_windows(p) if upcoming else []
            if upcoming:
                st["warm_live"] = bool(p["signal"]) or (
                    ready == upcoming and bool(st.get("warm_live", False))
                )
            else:
                st.pop("warm_live", None)
            st.update(warm=upcoming, reason="low" if upcoming else "reserve")
    # The original web server owns the turn. No UI navigation, shell launch or
    # second browser server is required, even if a different slot is selected.
    return st


# Shared across the browser, workers and other slots: a single limit lookup
# per active account per 10 s. Use FH Menu's lock so manual refresh cannot race.
@contextlib.contextmanager
def regular_lock(path):
    # Open without following symlinks and without blocking on a malformed
    # named pipe/device. Only local regular files can carry our lock/stamp.
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            raise OSError("Invalid Auto lock file")
        with os.fdopen(fd, "r+", closefd=False) as handle:
            yield handle
    finally:
        os.close(fd)


_refresh_tl = threading.local()


@contextlib.contextmanager
def _refresh_wait(seconds, cancel=None):
    prev = getattr(_refresh_tl, "wait", 0.0)
    prev_cancel = getattr(_refresh_tl, "cancel", None)
    _refresh_tl.wait = seconds
    _refresh_tl.cancel = cancel
    _refresh_tl.lock_busy = False
    try:
        yield
    finally:
        _refresh_tl.wait = prev
        _refresh_tl.cancel = prev_cancel


def _flock_wait(handle, flags, deadline, folder=None, api=None, cancel=None):
    initial_checked = (
        float(api["read_cached_limits"](folder).get("checked") or 0)
        if (deadline and folder is not None and api is not None)
        else 0.0
    )
    while True:
        if cancel is not None and cancel.is_set():
            return False
        try:
            fcntl.flock(handle, flags | fcntl.LOCK_NB)
            return True
        except BlockingIOError:
            if not deadline or time.monotonic() >= deadline:
                _refresh_tl.lock_busy = True
                return False
            if folder is not None and api is not None:
                row = api["read_cached_limits"](folder)
                checked = float(row.get("checked") or 0)
                if (
                    row.get("state") == "ok"
                    and not row.get("stale")
                    and (
                        checked > initial_checked
                        or 0 <= time.time() - checked < EVERY
                    )
                ):
                    return False
            step_s = min(0.15, max(0.0, deadline - time.monotonic()))
            if cancel is not None:
                if cancel.wait(step_s):
                    return False
            else:
                time.sleep(step_s)


def refresh(n, key):
    _refresh_tl.lock_busy = False
    api = limits()
    root = api["CONFIG_ENV"].parent
    folder = slot_home(n)
    try:
        with (
            regular_lock(root / "refresh.lock") as menu,
            regular_lock(folder / ".fh-auto-check") as stamp,
        ):
            _refresh_locked(n, key, api, folder, menu, stamp)
    except (OSError, ValueError, subprocess.SubprocessError):
        # A timed-out meter, unsafe lock or damaged local timestamp is not a quota signal.
        return


def _refresh_locked(n, key, api, folder, menu, stamp):
    wait = getattr(_refresh_tl, "wait", 0.0)
    cancel = getattr(_refresh_tl, "cancel", None)
    if cancel is not None and cancel.is_set():
        return
    if not enabled_slot(n) or identity(n)[0] != key:
        return
    # Fast path before taking locks: skip already-fresh caches and backoff/unlinked
    # slots so we never contend with Studio's batch refresh unnecessarily.
    pre = api["read_cached_limits"](folder)
    pre_now = time.time()
    pre_last = max(float(pre.get("checked") or 0), float(pre.get("batch_started") or 0))
    if pre.get("state") == "ok" and not pre.get("stale") and 0 <= pre_now - pre_last < EVERY:
        return
    if api["retry_paused"](pre, pre_now) or (
        (
            pre.get("state") in BAD
            or (pre.get("state") == "error" and (pre.get("failures") or 0) >= 2)
        )
        and not api["auto_due"](pre, pre_now)
    ):
        return
    if pre.get("state") not in {"pending", "ok", "error", *TEMP_METER}:
        return
    deadline = time.monotonic() + wait if wait > 0 else 0.0
    # Acquire per-slot stamp and wait on any per-slot .limits-link.lock BEFORE
    # shared refresh.lock so waiting on another auto_chat worker, fh-slot limits,
    # or fh-slots-json --fresh never holds refresh.lock against Studio or fh-reset.
    if not _flock_wait(stamp, fcntl.LOCK_EX, deadline, folder, api, cancel):
        return
    with regular_lock(folder / ".limits-link.lock") as link:
        if not _flock_wait(link, fcntl.LOCK_SH, deadline, folder, api, cancel):
            return
    if not _flock_wait(menu, fcntl.LOCK_SH, deadline, folder, api, cancel):
        return
    if not enabled_slot(n) or identity(n)[0] != key:
        return
    row = api["read_cached_limits"](folder)
    now = time.time()
    if api["retry_paused"](row, now) or (
        (
            row.get("state") in BAD
            or (row.get("state") == "error" and (row.get("failures") or 0) >= 2)
        )
        and not api["auto_due"](row, now)
    ):
        return
    if row.get("state") not in {"pending", "ok", "error", *TEMP_METER}:
        return
    stamp.seek(0)
    stamp_ts, recorded_sig = _parse_stamp_text(stamp.read(256))
    last = max(
        stamp_ts,
        float(row.get("checked") or 0),
        float(row.get("batch_started") or 0),
    )
    auth_changed = row.get("state") == "pending" and _auth_changed_since_stamp(
        folder, stamp_ts, recorded_sig, now
    )
    if 0 <= now - last < EVERY and not auth_changed:
        return
    before_checked = float(row.get("checked") or 0)
    before_state = row.get("state")
    res = api["fetch_codex_limits"](
        folder,
        fresh=True,
        automatic=True,
        deadline=time.monotonic() + 3.5,
        batch_started=now,
    )
    # Only record the 10s throttle stamp when a real probe ran (not when
    # fetch_codex_limits skipped due to a concurrent .limits-link.lock hold).
    if (
        res is None
        or not isinstance(res, dict)
        or float(res.get("checked") or 0) != before_checked
        or res.get("state") != before_state
    ):
        after_sig = _codex_auth_stamp(folder)
        stamp.seek(0)
        stamp.truncate()
        stamp.write(f"{now}\n{after_sig}" if after_sig else str(now))
        stamp.flush()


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
    fresh_ok = bool(p and (p["signal"] or usable_meter(p)))
    if not fresh_ok or not p["linked"] or not pickable(p, entry):
        return False
    old = st.get("holds", {}).get(str(entry["n"]), {})
    cutoff = old.get("since", st["waiting_since"]) if (old or entry["n"] in st.get("spent", [])) else st["waiting_since"]
    if p["checked"] <= st["waiting_since"] and not (
        entry.get("verified_only") and fresh_ok and p["checked"] > cutoff
    ) and (
        not entry.get("verified_only") or entry["n"] in st.get("spent",[]) or
        str(entry["n"]) in st.get("holds",{})):
        return False
    # A missing window is not a reset. If an API quota rejection contradicted
    # the meters, require evidence of a reset, not the same cached balance.
    if any(p.get(w) is None for w in old.get("windows", [])):
        return False
    if not login_ready(entry["n"], old):
        return False
    if old.get("until"):
        now = time.time()
        if old.get("plan_limit") or old.get("reason") in ("temporary", "unavailable", "unknown"):
            return now >= old["until"]
        return p["checked"] >= old["until"]
    if old.get("plan_limit"):
        interval = st.get("interval") or 5
        return time.time() >= old.get("since", st["waiting_since"]) + interval * 60
    if old.get("quota"):
        has_future_reset = False
        for k, prev in old["quota"].items():
            reported=old.get("reset", {}).get(k, 0)
            if reported > old.get("since", st["waiting_since"]):
                has_future_reset = True
            # A cached timestamp predating the actual rejection does not
            # prove that the quota rejection has since recovered. Both old
            # and Studio queues require a genuine post-rejection rollover.
            rolled=old.get("since",st["waiting_since"]) < reported <= p["checked"] and (
                p.get("resets",{}).get(k,0)>p["checked"]
            )
            if p.get(k) is not None and (p[k] > prev or rolled):
                return True
        if not has_future_reset and any(prev >= 100 for prev in old["quota"].values()):
            interval = st.get("interval") or 5
            return time.time() >= old.get("since", st["waiting_since"]) + interval * 60
        return False
    return True


def auth_stamp(n):
    try:
        return (slot_home(n) / "auth.json").stat().st_mtime_ns
    except OSError:
        return 0


def login_ready(n, hold):
    if not hold.get("denied"):
        return True
    stamp = auth_stamp(n)
    return bool(
        stamp
        and stamp != hold.get("auth_stamp")
        and stamp / 1e9 >= hold.get("since", 0)
    )


def _check_entry(chat, snapshot, entry):
    """One cached/meter read, never a provider inference. Isolate broken slots."""
    n = entry["n"]
    try:
        if not _unchanged(snapshot, load(chat)):
            return None
        p = profile(n)
        hold = snapshot.get("holds", {}).get(str(n), {})
        if not p or p["key"] != entry["key"] or not login_ready(n, hold):
            return None
        if p["status"] == "mismatch" or (
            p["blocked"] and p["status"] not in TEMP_METER
        ):
            return None
        if hold.get('until',0)>time.time(): return None
        if not no_meter(p) and (p["linked"] or entry.get('verified_only')):
            with profile_lease(n), _refresh_wait(60.0):
                refresh(n, entry["key"])
            p = profile(n)
            if not p or p["key"] != entry["key"] or p["blocked"]:
                return None
            if _ready_after_reset(p, entry, snapshot):
                return p
            if p["left"] is not None or p["status"] == "error":
                return None
        # No meter. A missing reset date does not mean permanent exhaustion.
        # Only a real pending turn can try this account after a full interval.
        manual = snapshot.get("manual_at") == snapshot["next_check"]
        retry_quota = _can_retry_unmetered(p, hold)
        due = hold.get("until") or (
            0 if manual and not retry_quota else hold.get("since", 0) + snapshot["interval"] * 60
        )
        if (
            (no_meter(p) if entry.get('verified_only') else entry.get('unknown'))
            # Neither a manual check nor a settings change removes the wait
            # following an explicit quota rejection. This only admits a trial;
            # it never sends a probe or starts an idle conversation.
            and (not hold or hold.get("until") or retry_quota or
                 hold.get("reason") in ("temporary","login","unavailable","unknown"))
            and not p["blocked"]
            and not hold.get("windows")
            and not hold.get("quota")
            and time.time() >= due
        ):
            return p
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
        pass
    return None


def _reschedule(st):
    # An unsuccessful manual check must not restart the periodic timer.
    now = time.time()
    scheduled = st.pop("scheduled_check", None)
    st.pop("manual_at", None)
    due = now + 60 * st["interval"]
    st["next_check"] = min(due, max(now, scheduled)) if scheduled else due


def _apply_scan_winner(st, ready, checked, now):
    st.pop("manual_at", None)
    st.pop("scheduled_check", None)
    # Retain the user-approved order. Missing readers are not quota signals.
    ordering = st.get("priority", "auto")
    prior_spent = set(st.get("spent", []))
    prior_holds = set(st.get("holds", {}).keys())

    def renewed(n):
        if ordering == "manual":
            return (0,)
        if n not in checked:
            return (1,)
        rp = st.get("reset_priority", {})
        if str(n) in rp:
            due = rp[str(n)]
        elif n not in prior_spent and str(n) not in prior_holds:
            due = 0
        else:
            due = float("inf")
        return (0, due, priority(checked[n], ordering, now))

    next_slot = min(ready, key=renewed)
    st["reserve_check"] = now + 60 * st["interval"]
    st.pop("reset_priority", None)
    next_spent = []
    for e in st["order"]:
        en = e["n"]
        if en in ready:
            continue
        if en in prior_spent or str(en) in prior_holds:
            next_spent.append(en)
            continue
        mp = profile(en)
        if not mp or mp["blocked"] or bool(reserve_windows(mp)):
            next_spent.append(en)
    st.update(
        current=next_slot,
        reason="reset" if next_slot in checked else "unmetered",
        generation=st.get("generation", 0) + 1,
        skipped=[n for n in st.get("skipped", []) if n not in ready],
        trial=[
            n for n in ready
            if n not in checked and (n in prior_spent or str(n) in prior_holds)
        ],
        warm=None,
        spent=next_spent,
        holds={
            k: v for k, v in st.get("holds", {}).items() if int(k) not in ready
        },
    )
    st.pop("waiting_since", None)
    st.pop("next_check", None)


def _codex_auth_stamp(folder):
    """Metadata-only (dev:ino:mtime_ns:size) of codex/auth.json, or None."""
    try:
        d = folder / "codex"
        if folder.is_symlink() or d.is_symlink():
            return None
        st = (d / "auth.json").lstat()
        if stat.S_ISREG(st.st_mode):
            return f"{st.st_dev}:{st.st_ino}:{st.st_mtime_ns}:{st.st_size}"
    except OSError:
        pass
    return None


def _parse_stamp_text(raw):
    text = (raw or "").strip()
    if not text:
        return 0.0, None
    lines = text.splitlines()
    try:
        val = float(lines[0].strip())
    except ValueError:
        return 0.0, None
    ts = val if val == val and abs(val) != float("inf") else 0.0
    sig = lines[1].strip() if len(lines) > 1 and lines[1].strip() else None
    return ts, sig


def _read_stamp_info(folder):
    """Safely read (timestamp, codex_auth_stamp) from .fh-auto-check without following symlinks or blocking."""
    try:
        if folder.is_symlink():
            return 0.0, None
        fd = os.open(
            folder / ".fh-auto-check",
            os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
        )
        try:
            if not stat.S_ISREG(os.fstat(fd).st_mode):
                return 0.0, None
            raw = os.read(fd, 256).decode("utf-8", errors="ignore")
            return _parse_stamp_text(raw)
        finally:
            os.close(fd)
    except OSError:
        return 0.0, None


def _read_stamp(folder):
    return _read_stamp_info(folder)[0]


def _auth_changed_since_stamp(folder, stamp_ts, recorded_sig, now):
    """True when codex/auth.json changed since the last refresh stamp (immune to coarse mtime & clock skew)."""
    cur_sig = _codex_auth_stamp(folder)
    if cur_sig is None:
        return False
    if recorded_sig is not None:
        return cur_sig != recorded_sig
    # Legacy 1-line stamp without recorded_sig: allow 50ms coarse-clock tolerance and cap future skew.
    try:
        mt = (folder / "codex/auth.json").lstat().st_mtime
        return mt >= stamp_ts - 0.05 and mt <= now + 5.0
    except OSError:
        return False


def _stamp_is_recent(folder, p, now):
    stamp_ts, recorded_sig = _read_stamp_info(folder)
    if not (0 <= now - stamp_ts < EVERY):
        return False
    if p and p.get("status") == "pending" and _auth_changed_since_stamp(folder, stamp_ts, recorded_sig, now):
        return False
    return True


def _cur_needs_refresh(st, cur=None):
    """Return (cur_entry, cur_p) if active linked slot would be evicted only for unverified/aged meter state."""
    if cur is None:
        cur = st.get("current")
    if not cur:
        return None, None
    cur_entry = next((e for e in st.get("order", []) if e["n"] == cur), None)
    cur_p = profile(cur) if cur_entry else None
    if (
        not cur_entry
        or not cur_p
        or cur_p["key"] != cur_entry["key"]
        or not cur_p["linked"]
        or no_meter(cur_p)
        or cur_p["blocked"]
        or low_windows(cur_p, switch=True)
    ):
        return None, None
    fresh_ok = bool(cur_p["signal"] or usable_meter(cur_p))
    if st.get("warm"):
        watched = st.get("warm_windows", [])
        if not (
            fresh_ok
            and not low_windows(cur_p)
            and not any(cur_p.get(w) is None for w in watched)
        ):
            if (not cur_p["signal"]) if st.get("warm_live", True) else (not fresh_ok):
                return cur_entry, cur_p
    if cur_entry.get("verified_only") and not pickable(cur_p, cur_entry, entering=False):
        return cur_entry, cur_p
    return None, None


def _needs_short_retry(st, now):
    """True at most once when an immediate scan only hit the 10s EVERY throttle on an unknown/signal hold."""
    if not (0 <= now - st.get("waiting_since", 0) < EVERY):
        return False
    if st.get("manual_at") == st.get("next_check"):
        return False
    api = limits()
    allowed = slots()
    for e in st.get("order", []):
        n = e["n"]
        if n not in allowed:
            continue
        hold = st.get("holds", {}).get(str(n), {})
        if hold.get("reason") not in ("unknown", "signal") or hold.get("until", 0) > now:
            continue
        p = profile(n)
        if not p or p["key"] != e["key"] or not p["linked"] or no_meter(p) or p["blocked"]:
            continue
        folder = slot_home(n)
        row = api["read_cached_limits"](folder)
        if row.get("state") == "error" and (row.get("failures") or 0) >= 2:
            continue
        last = max(
            float(row.get("checked") or 0),
            float(row.get("batch_started") or 0),
            _read_stamp(folder),
        )
        if 0 <= now - last < EVERY:
            return True
    return False


def _revive_waiting_from_cache(chat, snapshot):
    """Zero-I/O wake-up while waiting when a metered slot already has a verified post-hold cache."""
    if not waiting(snapshot):
        return False
    now = time.time()
    if now >= snapshot["next_check"]:
        return False
    allowed = slots()
    has_ready = False
    for e in snapshot.get("order", []):
        n = e["n"]
        if n not in allowed:
            continue
        hold = snapshot.get("holds", {}).get(str(n), {})
        if hold.get("until", 0) > now:
            continue
        p = profile(n)
        if p and p["linked"] and not no_meter(p) and _ready_after_reset(p, e, snapshot):
            has_ready = True
            break
    if not has_ready:
        return False
    with edit(chat) as st:
        if not _unchanged(snapshot, st):
            return False
        now = time.time()
        if now >= st["next_check"]:
            return False
        allowed = slots()
        ready = []
        checked = {}
        for e in st.get("order", []):
            n = e["n"]
            if n not in allowed:
                continue
            hold = st.get("holds", {}).get(str(n), {})
            if hold.get("until", 0) > now:
                continue
            p = profile(n)
            if p and p["linked"] and not no_meter(p) and _ready_after_reset(p, e, st):
                checked[n] = p
                ready.append(n)
        if not ready:
            return False
        _apply_scan_winner(st, ready, checked, now)
        return True


def _scan(chat, snapshot):
    # The scan lock is separate from the settings lock: stopping and editing a
    # chat must work even when a meter is slow. No waiting on another scanner.
    with regular_lock(chat / ".state/fh-reset.lock") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        if not _unchanged(snapshot, load(chat)) or time.time() < snapshot["next_check"]:
            return
        allowed = slots()
        ready = []
        checked = {}
        entries = [e for e in snapshot["order"] if e["n"] in allowed]

        # Only two meter I/O jobs at most. Preserve selection order regardless
        # of when the checks finish. Small queues need no extra threads.
        def check(e):
            return _check_entry(chat, snapshot, e)

        if len(entries) > 2:
            with ThreadPoolExecutor(
                max_workers=2, thread_name_prefix="fh-meters"
            ) as pool:
                results = list(pool.map(check, entries))
        else:
            results = list(map(check, entries))
        # A long batch can outlive the cache TTL. Never admit a stale first
        # result just because the last meter timed out. Prefer a still-current
        # result; if all expired, revalidate up to 4 best entries.
        expired = []
        now = time.time()
        for entry, p in zip(entries, results):
            if p and entry.get('verified_only') and not no_meter(p) and now - p['checked'] >= CACHE_TTL:
                expired.append((entry, p))
                continue
            if p:
                if p["signal"] or usable_meter(p):
                    checked[p["n"]] = p
                ready.append(p["n"])
        if not ready and expired:
            ordering = snapshot.get('priority', 'auto')
            for entry, _ in sorted(expired, key=lambda pair: priority(pair[1], ordering, now))[:4]:
                fresh = check(entry)
                if fresh:
                    if fresh["signal"] or usable_meter(fresh):
                        checked[fresh['n']] = fresh
                    ready.append(fresh['n'])
                    break
        with edit(chat) as st:
            if not _unchanged(snapshot, st):
                return
            now = time.time()
            if not ready:
                if _needs_short_retry(st, now):
                    st.pop("manual_at", None)
                    st["next_check"] = now + EVERY
                    return
                _reschedule(st)
                return
            _apply_scan_winner(st, ready, checked, now)


def _launch(key, name, run):
    try:
        threading.Thread(target=run, daemon=True, name=name).start()
        return True
    except RuntimeError:
        # A temporary lack of resources must not leave the chat permanently busy.
        with _lock:
            _pending.discard(key)
        return False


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
                    _reschedule(live)
        finally:
            with _lock:
                _pending.discard(chat)

    _launch(chat, "fh-reset", run)


def wait_for_reset(agent, chat, st):
    agent._fh_waiting = True
    try:
        while waiting(st):
            agent._check_cancel()
            if _revive_waiting_from_cache(chat, st):
                st = load(chat)
                continue
            schedule_scan(chat, st)
            agent._sleep(1.0)  # cancel() wakes this immediately, even with no browser
            st = load(chat)
        agent._check_cancel()
    finally:
        agent._fh_waiting = False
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
            if (
                not p
                or p["key"] != e["key"]
                or not p["linked"]
                or (p["blocked"] and p["status"] not in TEMP_METER)
            ):
                continue
            with profile_lease(n), _refresh_wait(10.0):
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
                st["skipped"] = [v for v in st.get("skipped", []) if v != n]
                st["holds"] = {
                    k: v for k, v in st.get("holds", {}).items() if k != str(n)
                }
                st["revived"] = st.get("revived", 0) + 1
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

    _launch(key, "fh-reserve", run)


def pulse(chat):
    """Called by existing UI watch / worker stop loop. Only active Auto chats do I/O."""
    if not shared(chat) or not path(chat).is_file():
        return
    try:
        st = load(chat)
        if waiting(st):
            if not _revive_waiting_from_cache(chat, st):
                schedule_scan(chat, st)
            return
        if st.get("mode") != "auto" or not st.get("current") or _paused(st):
            return
        # If the active linked slot would be evicted solely because its cache is
        # temporarily unverified (e.g. pending during codex/auth.json refresh,
        # transient error, stale >60s, or aged low-water signal), refresh/wait
        # for Studio BEFORE step() decides whether to evict it.
        cur = st.get("current")
        defer_step = False
        cur_entry, cur_p = _cur_needs_refresh(st, cur)
        cur_key = ("usage", chat, cur)
        if cur_entry and _codex_auth_stamp(slot_home(cur)) is not None:
            with _lock:
                in_flight = cur_key in _pending
            if in_flight:
                defer_step = True
            elif not _stamp_is_recent(slot_home(cur), cur_p, time.time()):
                defer_step = True
        if not defer_step:
            st = step(chat)
            cur = st.get("current")
            cur_key = ("usage", chat, cur)
        _schedule_reserves(chat, st)
        if not defer_step and st.get("reason") == "blocked":
            return
        cur_covered = False
        for entry in st.get("order", []):
            n = entry["n"]
            if n not in (st.get("current"), st.get("warm")):
                continue
            d = slot_home(n)
            if _codex_auth_stamp(d) is None:
                continue
            if _stamp_is_recent(d, profile(n), time.time()):
                continue
            pkey = ("usage", chat, n)
            with _lock:
                if pkey in _pending:
                    if n == cur:
                        cur_covered = True
                    continue
                _pending.add(pkey)

            def run(n=n, key=entry["key"], pkey=pkey):
                try:
                    with _refresh_wait(60.0):
                        refresh(n, key)
                        lock_busy = getattr(_refresh_tl, "lock_busy", False)
                    live = load(chat)
                    live_cur = live.get("current")
                    if live_cur and n == live_cur and lock_busy and _cur_needs_refresh(live, live_cur)[0]:
                        # Studio / fh-usage-stats still holds refresh.lock; do not
                        # falsely evict a healthy account on lock contention.
                        return
                    if live_cur and n != live_cur:
                        with _lock:
                            cur_busy = ("usage", chat, live_cur) in _pending
                        if cur_busy:
                            return
                        ce, cp = _cur_needs_refresh(live, live_cur)
                        if (
                            ce
                            and _codex_auth_stamp(slot_home(live_cur)) is not None
                            and not _stamp_is_recent(slot_home(live_cur), cp, time.time())
                        ):
                            return
                    step(chat)
                except (OSError, ValueError, KeyError, AttributeError):
                    pass
                finally:
                    with _lock:
                        _pending.discard(pkey)

            if _launch(pkey, "fh-usage", run) and n == cur:
                cur_covered = True
        if defer_step and not cur_covered:
            with _lock:
                still_in_flight = cur_key in _pending
            if not still_in_flight:
                step(chat)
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


# Freehand executes local tools only after a complete model response. A provider
# can add control envelopes without changing the state of any action. Classify
# actual output, not the mere absence of an event name from an allow-list.
def blocks_retry(kind, data):
    if kind in ("response.completed", "response.incomplete"):
        return True
    if any(
        t in kind
        for t in ("call", "tool", "refusal", "steer", "action", "computer", "execution")
    ):
        return True
    item = data.get("item")
    if item is not None or kind.startswith("response.output_item."):
        if not isinstance(item, dict):
            return True
        typ = item.get("type")
        if typ not in ("message", "reasoning") or (
            typ == "message" and item.get("role") != "assistant"
        ):
            return True
        if any(
            not isinstance(c, dict) or c.get("type") == "refusal"
            for c in item.get("content") or []
        ):
            return True
    part = data.get("part")
    if kind.startswith("response.content_part.") and (
        not isinstance(part, dict) or part.get("type") != "output_text"
    ):
        return True
    response = data.get("response")
    if isinstance(response, dict) and (
        response.get("output") or response.get("required_action")
    ):
        return True
    if kind.startswith(
        (
            "response.output_text.",
            "response.reasoning_summary_",
            "response.reasoning_text.",
        )
    ):
        return False
    return (
        kind.startswith("response.output_")
        and not kind.startswith("response.output_item.")
        or any(
            k in data
            for k in (
                "call_id",
                "arguments",
                "tool_calls",
                "required_action",
                "delta",
                "output",
                "command",
                "action",
                "function_call",
            )
        )
    )


def _stamp(agent):
    try:
        stat = (agent.h / "transcript.json").stat()
        return stat.st_ino, stat.st_mtime_ns, stat.st_ctime_ns, stat.st_size
    except (OSError, AttributeError):
        return None


@contextlib.contextmanager
def _retry_hint(agent, enabled):
    """Freehand converts transport errors to ModelError without Retry-After."""
    hint = [0.0]
    if not hasattr(agent, "_send_request"):
        yield hint
        return
    send = agent._send_request
    shadowed = "_send_request" in vars(agent)

    def wrapped(*args, **kwargs):
        hint[0] = 0.0
        try:
            return send(*args, **kwargs)
        except (HTTPStatusError, StreamFailure) as exc:
            # Upstream 0.1.5 normally refreshes any 401 before inspecting
            # its code. Preserve bare StreamFailure codes and short-circuit
            # explicit policy/account refusals (excluding expired-token codes
            # so native 401 refresh still runs first).
            body = exc.body
            rewritten = False
            if isinstance(exc, StreamFailure) and exc.code:
                parsed = ModelError(200, body)
                if not parsed.code:
                    body = json.dumps({"error": {"code": exc.code, "message": body or exc.code}})
                    rewritten = True
            error = ModelError(exc.status if isinstance(exc, HTTPStatusError) else 200, body)
            if _hard_denial(error) or error.code in EARLY_ACCOUNT_DENIAL_CODES:
                raise error from None
            delay = exc.retry_after
            if (
                isinstance(delay, (int, float))
                and 0 < delay < 253402300800 - time.time()
            ):
                hint[0] = time.time() + delay
            if rewritten:
                raise StreamFailure(exc.code, body, exc.retry_after) from None
            raise

    agent._send_request = wrapped
    try:
        yield hint
    finally:
        if shadowed:
            agent._send_request = send
        else:
            del agent._send_request


ACCOUNT_ERROR_CODES = {
    "account_banned",
    "account_deactivated",
    "account_suspended",
    "account_disabled",
    "subscription_expired",
    "subscription_sharing_user_not_eligible",
    "subscription_sharing_invalid_user",
    "chatpass_v2_scope_not_authorized",
    "chatpass_v2_invalid_authorization_context",
    "insufficient_quota",
    "billing_hard_limit_reached",
    "access_denied",
    "permission_denied",
    "permission_error",
    "forbidden",
    "authentication_error",
    "invalid_api_key",
    "unsupported_country_region_territory",
}
EARLY_ACCOUNT_DENIAL_CODES = ACCOUNT_ERROR_CODES - {"authentication_error", "invalid_api_key"}
TRANSIENT_STREAM_CODES = {
    "server_overloaded",
    "policy_capacity_unavailable",
    "rate_limit_exceeded",
    "rate_limit_error",
    "server_error",
    "internal_server_error",
    "service_unavailable",
    "temporarily_unavailable",
    "gateway_timeout",
    "upstream_timeout",
    "slow_down",
    "capacity_exceeded",
    "overloaded",
}


def _paused(st):
    pause = st.get("service_pause")
    return bool(pause and not pause.get("plan_limit") and pause["until"] > time.time())


def _hard_denial(exc):
    # Prompt, request, or content/safety policy rejections apply to the request
    # itself and must never be sprayed across other accounts.
    return exc.code in {
        "policy_violation",
        "safety_violation",
        "content_policy_violation",
        "invalid_request_error",
        "context_length_exceeded",
        "model_not_found",
        "subscription_sharing_unsupported_capability",
        "subscription_sharing_route_not_supported",
    }


def _quota_error(exc):
    return exc.status in (200, 403, 429) and exc.code in QUOTA


def _service_error(exc, hint):
    # Only global network/endpoint outages stay on the same account; per-account
    # HTTP/stream/access errors rotate immediately to the next profile in the queue.
    if _hard_denial(exc) or _quota_error(exc):
        return False
    return exc.status == 0 and exc.body.startswith((
        "the connection was cut before the reply was finished",
        "the service's address could not be found (DNS)",
        "the connection was refused (is the service running at that address?)",
    ))


def _pause_service(chat, snapshot, exc, hint):
    now = time.time()
    # Do not keep exception objects, input or credential data in the shared file.
    with edit(chat) as st:
        if not st.get("interval") or any(
            st.get(k) != snapshot.get(k) for k in ("current", "version", "generation")
        ):
            return False
        prev = st.get("service_pause", {})
        prev_until = prev.get("until", 0) if prev.get("slot") == st["current"] else 0
        delay = 300 if exc.status == 403 else st["interval"] * 60
        until = max(now + delay, hint, official_reset(exc) or 0, prev_until)
        st["service_pause"] = dict(slot=st["current"], status=exc.status, until=until,
                                   key=next((e["key"] for e in st["order"] if e["n"]==st["current"]),None))
    return True


def _wait_service(agent, chat, st):
    # Sleep outside the profile lease and trial lock. Other chats are independent.
    agent._fh_waiting = True
    try:
        while _paused(st):
            agent._check_cancel()
            agent._sleep(min(1.0, max(0, st["service_pause"]["until"] - time.time())))
            st = load(chat)
            if st.get("mode") != "auto" or not st.get("interval"):
                raise ModelError(0, "Ожидание отключено. Запрос не повторён.")
        agent._check_cancel()
    finally:
        agent._fh_waiting = False


def _temporary(exc):
    # Per-account API, redirect, capacity, access, or transport errors before
    # output: skip this account until the next cycle and try the next profile.
    if _hard_denial(exc) or _quota_error(exc):
        return False
    if exc.code in ACCOUNT_ERROR_CODES:
        return True
    return (
        exc.status in (301, 302, 303, 307, 308, 402, 403, 408, 429)
        or 500 <= exc.status < 600
        or (
            exc.status == 200
            and (
                exc.code in TRANSIENT_STREAM_CODES
                or exc.body.startswith("the API returned a response that could not be parsed")
            )
        )
        or (
            exc.status == 0
            and exc.body.startswith(
                (
                    "the service did not answer in time",
                    "the connection failed",
                    "could not reach the service:",
                    "no answer",
                    "Сейчас выполняется очистка профиля.",
                    "Профиль отключён.",
                    "Подключение изменилось.",
                    "В профиле сменился аккаунт.",
                )
            )
        )
    )


def attach(agent, chat):
    """Keep the original live agent, tools, stream and transcript. Switch only between calls."""
    if not shared(chat) or getattr(agent, "_fh_routed", False):
        return
    home = slot()
    native, credentials, observe = agent.call_model, agent.credentials, agent._on_stream
    unsafe = False
    target = None
    draft = []
    auth_failed = False

    def stream(kind, data):
        nonlocal unsafe
        if target and isinstance(data, dict):
            if blocks_retry(kind, data):
                unsafe = True
            if kind == "response.created":
                if draft:
                    unsafe = True
                draft.clear()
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
        nonlocal auth_failed
        auth_failed = False
        if not target:
            if not enabled_slot(home): raise ModelError(0,"Профиль отключён. Запрос не отправлен.")
            return credentials(force_refresh)
        n = target["n"]
        if not enabled_slot(n) or not supported(agent.cfg) or identity(n)[0] != target["key"]:
            raise ModelError(0, "Подключение изменилось. Проверьте очередь чата.")
        store = auth.Store(slot_home(n))
        try:
            token = store.access_token(force_refresh)
        except auth.NeedLogin:
            raise
        except auth.AuthError:
            auth_failed = True
            raise
        if not enabled_slot(n) or identity(n)[0] != target["key"]:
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
        nonlocal unsafe, target, auth_failed
        attempted = set()
        saved = False
        resume = False
        problem = None
        version = None
        generation = 0
        revived = 0
        guard_cm = None
        try:
            while True:
                if guard_cm is not None:
                    guard_cm.__exit__(None, None, None)
                    guard_cm = None
                agent._check_cancel()
                compacting = bool(getattr(agent, "_compacting", False))
                if not supported(agent.cfg):
                    if not enabled_slot(home): raise ModelError(0,"Профиль отключён. Запрос не отправлен.")
                    return native()
                refreshed_cur = None
                try:
                    st = load(chat,eligible=True)
                    if st.get("mode") == "auto":
                        cur = st.get("current")
                        cur_entry, _ = (
                            _cur_needs_refresh(st, cur)
                            if not _paused(st)
                            else (None, None)
                        )
                        if cur_entry:
                            cancel_ev = getattr(agent, "_cancel", None)
                            agent._fh_waiting = True
                            try:
                                with contextlib.suppress(ModelError, OSError, ValueError):
                                    with profile_lease(cur), _refresh_wait(60.0, cancel=cancel_ev):
                                        refresh(cur, cur_entry["key"])
                                refreshed_cur = cur
                            finally:
                                agent._fh_waiting = False
                            agent._check_cancel()
                        st = step(chat, live_request=True)
                except (OSError, ValueError, TypeError, KeyError):
                    raise ModelError(
                        0, "Невозможно прочитать очередь этого чата."
                    ) from None
                if st.get('mode')=='auto' and st.get('reason')=='recovery_profile_removed':
                    raise ModelError(0,"Восстановление ждёт исходный профиль. Запрос не отправлен.")
                if st.get('mode')=='auto' and _paused(st):
                    if not saved and not compacting:
                        checkpoint(agent)
                        saved = True
                    problem = target = None
                    draft.clear()
                    before = _stamp(agent)
                    _wait_service(agent, chat, st)
                    if not compacting and agent.transcript_sha and (
                        before is None or before != _stamp(agent)
                    ):
                        agent.load_transcript_if_edited(when="after service pause")
                    attempted.clear()
                    continue
                if waiting(st):
                    if not saved and not compacting:
                        checkpoint(agent)
                        saved = True
                    problem = None
                    target = None
                    draft.clear()
                    before = _stamp(agent)
                    wait_for_reset(agent, chat, st)
                    # Do not read the full transcript on every failed round.
                    if not compacting and agent.transcript_sha and (
                        before is None or before != _stamp(agent)
                    ):
                        agent.load_transcript_if_edited(when="after quota reset")
                    if not compacting:
                        resume = True
                    attempted.clear()
                    continue
                active = st.get("mode") == "auto"
                n = st.get("current") if active else home
                if (
                    st.get("generation", 0) != generation
                    or st.get("revived", 0) != revived
                ):
                    generation = st.get("generation", 0)
                    revived = st.get("revived", 0)
                    attempted.clear()
                if problem and st.get("version") != version:
                    if active and n:
                        version = st.get("version")
                        generation = st.get("generation", 0)
                        revived = st.get("revived", 0)
                        attempted.clear()
                        problem = None
                    else:
                        raise problem
                if not n or n in attempted:
                    if problem:
                        raise problem
                    raise ModelError(
                        0,
                        "Очередь «Авто» исчерпана. Проверьте лимиты и выберите профили заново.",
                    )
                version = st.get("version")
                # Before acquiring fh-trial.lock or dispatching to an unlinked slot
                # after rotating from a spent account (non-manual, no active/expired
                # service_pause, and not already running on this unlinked slot),
                # check/refresh unspent metered slots so Studio's mid-refresh pending
                # or stale cache never causes skipping a healthy 70% metered slot.
                if (
                    active
                    and st.get("priority", "auto") != "manual"
                    and not st.get("service_pause")
                    and agent.meta.get("fh_api_slot") != n
                    and supported(agent.cfg)
                ):
                    pre_target = next((x for x in st["order"] if x["n"] == n), None)
                    pre_p = profile(n) if pre_target else None
                    unlinked_fallback = bool(st.get("spent")) or (
                        bool(pre_target and pre_target.get("verified_only"))
                        and n != home
                        and n != st["order"][0]["n"]
                    )
                    if unlinked_fallback and pre_target and pre_p and no_meter(pre_p):
                        spent_set = set(st.get("spent", []))
                        holds_map = st.get("holds", {})
                        now_m = time.time()
                        api_m = limits()
                        already_ready = False
                        stale_metered = []
                        for entry_m in st.get("order", []):
                            mn = entry_m["n"]
                            if mn == n or mn in spent_set or str(mn) in holds_map:
                                continue
                            mp = profile(mn)
                            if (
                                not mp
                                or mp["key"] != entry_m["key"]
                                or not mp["linked"]
                                or no_meter(mp)
                                or mp["blocked"]
                            ):
                                continue
                            if pickable(mp, entry_m, entering=True):
                                already_ready = True
                                continue
                            raw_m = api_m["read_cached_limits"](slot_home(mn))
                            if api_m["retry_paused"](raw_m, now_m) or (
                                raw_m.get("state") == "error"
                                and (raw_m.get("failures") or 0) >= 2
                                and not api_m["auto_due"](raw_m, now_m)
                            ):
                                continue
                            blocking_w = reserve_windows(mp)
                            reset_passed = bool(blocking_w) and all(
                                isinstance(mp.get("resets", {}).get(w), (int, float))
                                and 0 < mp["resets"][w] <= now_m
                                for w in blocking_w
                            )
                            if not blocking_w or reset_passed:
                                stale_metered.append(entry_m)
                        if stale_metered and not already_ready:
                            cancel_ev = getattr(agent, "_cancel", None)
                            agent._fh_waiting = True
                            wait_until = time.monotonic() + 60.0
                            try:
                                for entry_m in stale_metered:
                                    agent._check_cancel()
                                    rem = wait_until - time.monotonic()
                                    if rem <= 0:
                                        break
                                    with contextlib.suppress(ModelError, OSError, ValueError):
                                        with profile_lease(entry_m["n"]), _refresh_wait(rem, cancel=cancel_ev):
                                            refresh(entry_m["n"], entry_m["key"])
                                    mp_after = profile(entry_m["n"])
                                    if mp_after and pickable(mp_after, entry_m, entering=True):
                                        break
                            finally:
                                agent._fh_waiting = False
                            agent._check_cancel()
                        if already_ready or stale_metered:
                            recheck = False
                            try:
                                with edit(chat) as live:
                                    if (
                                        live.get("mode") != "auto"
                                        or live.get("current") != n
                                        or live.get("version") != version
                                        or live.get("generation", 0) != generation
                                        or _paused(live)
                                    ):
                                        recheck = True
                                    else:
                                        better = next_reserve(live, n)
                                        bp = profile(better) if better else None
                                        if better and bp and bp["linked"] and not no_meter(bp):
                                            live.update(current=better, reason="selected", warm=None)
                                            live.pop("warm_windows", None)
                                            live.pop("warm_live", None)
                                            recheck = True
                            except (OSError, ValueError, TypeError, KeyError):
                                raise ModelError(
                                    0, "Невозможно прочитать очередь этого чата."
                                ) from None
                            if recheck:
                                attempted.discard(n)
                                continue
                if active and (n in st.get("trial", []) or st.get("service_pause")):
                    # One pending call tests recovery. The other agents keep
                    # their own context until that call has succeeded.
                    cm = regular_lock(chat / ".state/fh-trial.lock")
                    guard = cm.__enter__()
                    try:
                        fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    except BlockingIOError:
                        cm.__exit__(None, None, None)
                        agent._fh_waiting = True
                        try:
                            agent._sleep(0.5)
                        finally:
                            agent._fh_waiting = False
                        continue
                    except BaseException:
                        cm.__exit__(None, None, None)
                        raise
                    guard_cm = cm
                    fresh = load(chat)
                    if any(
                        fresh.get(k) != st.get(k)
                        for k in (
                            "current",
                            "generation",
                            "version",
                            "trial",
                            "service_pause",
                        )
                    ):
                        continue
                attempted.add(n)
                target = None
                if active:
                    target = next((x for x in st["order"] if x["n"] == n), None)
                    p = profile(n)
                    # Refresh a stale/unverified meter once only when preflight
                    # would otherwise reject a verified_only profile (e.g. after
                    # >60s idle/tool or a 5m network pause). Never block or
                    # clobber an already-valid in-TTL reading; honor Stop immediately.
                    if (
                        target
                        and p
                        and n != refreshed_cur
                        and not p["blocked"]
                        and p["key"] == target["key"]
                        and p["linked"]
                        and not p["signal"]
                        and target.get("verified_only")
                        and not pickable(p, target, entering=False)
                        and supported(agent.cfg)
                    ):
                        cancel_ev = getattr(agent, "_cancel", None)
                        agent._fh_waiting = True
                        try:
                            with contextlib.suppress(ModelError, OSError, ValueError):
                                with profile_lease(n), _refresh_wait(60.0, cancel=cancel_ev):
                                    refresh(n, target["key"])
                        finally:
                            agent._fh_waiting = False
                        agent._check_cancel()
                        try:
                            fresh_after = load(chat)
                        except (OSError, ValueError, TypeError, KeyError):
                            raise ModelError(
                                0, "Невозможно прочитать очередь этого чата."
                            ) from None
                        if (
                            fresh_after.get("mode") != "auto"
                            or fresh_after.get("current") != n
                            or fresh_after.get("version") != version
                            or fresh_after.get("generation", 0) != generation
                            or _paused(fresh_after)
                        ):
                            attempted.discard(n)
                            continue
                        p = profile(n)
                    if (
                        not target
                        or not p
                        or p["blocked"]
                        or p["key"] != target["key"]
                        or (target.get('verified_only') and not pickable(p,target,entering=False))
                        or not supported(agent.cfg)
                    ):
                        # No inference has started; retire/skip this slot cleanly
                        # instead of crashing the live turn or subagent.
                        if target and supported(agent.cfg):
                            exhausted = (
                                low_windows(p, switch=True)
                                if (p and (p.get("signal") or usable_meter(p)))
                                else []
                            )
                            if not p or p["blocked"] or p["key"] != target["key"]:
                                fail_kind = "unavailable"
                            elif exhausted:
                                fail_kind = "week" if "week" in exhausted else "five"
                            else:
                                fail_kind = "unknown"
                            target = None
                            new_st = step(
                                chat,
                                failed=n,
                                version=version,
                                generation=generation,
                                failure=fail_kind,
                            )
                            if (
                                waiting(new_st)
                                or (new_st.get("current") and new_st.get("current") not in attempted)
                                or new_st.get("version") != version
                                or new_st.get("generation", 0) != generation
                                or new_st.get("revived", 0) != revived
                            ):
                                continue
                        raise ModelError(
                            0,
                            f"Проверьте вход и доступ профиля #{n}. Запрос не отправлен.",
                        )
                previous = agent.meta.get("fh_api_slot", home)
                agent._fh_api_slot = n
                if not compacting:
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
                auth_failed = False
                draft.clear()
                try:
                    if not enabled_slot(n):
                        raise ModelError(0,"Профиль отключён. Запрос не отправлен.")
                    if not active:
                        return native()
                    # Respect the profile cleanup lock for the entire call, not just token lookup.
                    hint = [0.0]
                    with (
                        profile_lease(n),
                        _retry_hint(agent, bool(st.get("interval"))) as hint,
                    ):
                        reply = attempt_with_note(resume)
                    if guard_cm is not None:
                        with edit(chat) as cur:
                            if (
                                cur.get("version") == version
                                and cur.get("generation", 0) == generation
                            ):
                                if cur.get("service_pause") == st.get("service_pause"):
                                    cur.pop("service_pause", None)
                                cur["trial"] = [
                                    v for v in cur.get("trial", []) if v != n
                                ]
                    return reply
                except (auth.NeedLogin, auth.AuthError, ModelError) as exc:
                    if st.get("mode") != "auto":
                        raise
                    if isinstance(exc, ModelError) and _hard_denial(exc):
                        raise
                    is_plan_limit = isinstance(exc, ModelError) and exc.code == USAGE_LIMIT_CODE
                    if isinstance(exc, auth.NeedLogin):
                        failure = "login"
                    elif isinstance(exc, ModelError) and _quota_error(exc):
                        failure = "quota"
                    elif isinstance(exc, ModelError) and not draft and exc.code in ACCOUNT_ERROR_CODES:
                        failure = "unavailable"
                    elif not draft and (
                        auth_failed or isinstance(exc, auth.AuthError) or exc.status == 401
                    ):
                        failure = "temporary"
                    elif (
                        st.get("interval")
                        and not draft
                        and _service_error(exc, hint[0])
                    ):
                        agent._check_cancel()
                        if unsafe or (not compacting and agent.provider.open_calls(agent.items)):
                            raise
                        if not saved and not compacting:
                            checkpoint(agent)
                            saved = True
                        if not _pause_service(chat, st, exc, hint[0]):
                            live = load(chat)
                            if live.get("mode") == "auto" and any(
                                live.get(k) != st.get(k) for k in ("current", "version", "generation")
                            ):
                                version = live.get("version")
                                generation = live.get("generation", 0)
                                revived = live.get("revived", 0)
                                attempted.clear()
                                problem = None
                                continue
                            raise
                        attempted.discard(n)
                        problem = None
                        continue
                    elif not draft and _temporary(exc):
                        failure = (
                            "unavailable"
                            if exc.code in ACCOUNT_ERROR_CODES
                            or (
                                exc.status == 0
                                and exc.body.startswith(
                                    (
                                        "Профиль отключён.",
                                        "Подключение изменилось.",
                                        "В профиле сменился аккаунт.",
                                    )
                                )
                            )
                            else "temporary"
                        )
                    else:
                        raise
                    agent._check_cancel()
                    deadline_ts = official_reset(exc, hint[0]) if isinstance(exc, ModelError) else None
                    if unsafe or (not compacting and agent.provider.open_calls(agent.items)):
                        # A tool may be in flight. Never replay it. Retire a
                        # confirmed exhausted slot so manual resume cannot loop.
                        if not compacting:
                            checkpoint(agent)
                        if failure == "quota":
                            step(
                                chat,
                                failed=n,
                                version=version,
                                generation=generation,
                                deadline=deadline_ts,
                                plan_limit=is_plan_limit,
                            )
                        raise
                    fragment = "".join(draft)
                    if fragment.strip():
                        if compacting or failure != "quota":
                            raise
                        preserve_text(agent, fragment)
                        saved = True
                    elif not saved and not compacting:
                        checkpoint(agent)
                        saved = True
                    if not compacting:
                        resume = True
                    failed_key = target["key"] if target else None
                    new = step(
                        chat,
                        failed=n,
                        version=version,
                        generation=generation,
                        failure=failure,
                        deadline=deadline_ts,
                        plan_limit=is_plan_limit,
                    )
                    if new.get("version") != version:
                        if new.get("mode") != "auto":
                            raise
                        version = new.get("version")
                        generation = new.get("generation", 0)
                        revived = new.get("revived", 0)
                        same_acct = any(
                            e["n"] == n and e["key"] == failed_key
                            for e in new.get("order", [])
                        )
                        if new.get("current") == n and same_acct:
                            new = step(
                                chat,
                                failed=n,
                                version=version,
                                generation=generation,
                                failure=failure,
                                deadline=deadline_ts,
                                plan_limit=is_plan_limit,
                            )
                        else:
                            attempted.clear()
                            if new.get("current") or waiting(new):
                                problem = None
                                continue
                    if waiting(new):
                        # Drop the old exception (including HTTP stack) before a long wait.
                        problem = None
                        continue
                    if not new.get("current") or (
                        new["current"] in attempted
                        and generation == new.get("generation", 0)
                        and revived == new.get("revived", 0)
                    ):
                        raise
                    problem = exc
        finally:
            if guard_cm is not None:
                guard_cm.__exit__(None, None, None)
            target = None
            auth_failed = False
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
                result["fh_auto"] = (dict(inspect_state(load(c.dir,eligible=True)), local=slot())
                                     if supported(c.agent.cfg) else dict(mode="off",source="unavailable",supported=False,local=slot()))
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
    try:
        if supported(c.agent.cfg):
            if c.busy:
                pulse(c.dir)
            else:
                # Display policy changes on an idle tab. Only a live turn
                # or a running worker should drive the queue in the background.
                load(c.dir,eligible=True)
        stamp = path(c.dir).stat().st_mtime_ns
    except (OSError,ValueError):
        return
    if stamp != getattr(c, "_fh_auto_stamp", None) and c.listeners:
        c._fh_auto_stamp = stamp
        with c.lock:
            c.emit({"type": "fh_choice", "state": c.state()})
