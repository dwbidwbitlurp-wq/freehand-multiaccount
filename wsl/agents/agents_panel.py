"""Read small job summaries only on demand. Helper state and settings remain slot-local."""

import fcntl
import json
import os
import re
import time

from shared import ROOT, SID, read, slot, slot_home, slots


def agents(sid, action="list", name=None, owner=None, legacy=False):
    if not isinstance(sid, str) or not SID.fullmatch(sid):
        raise ValueError("Проверьте диалог.")
    local_only = os.environ.get("FH_CHAT_MODE") == "Agents"
    d = (slot_home(slot()) / "sessions" if local_only else ROOT) / sid
    if d.resolve() != d or not (d / "session.json").is_file():
        raise ValueError("Чат недоступен.")
    info = read(d / "session.json")
    if info.get("id") != sid:
        raise ValueError("Диалог не совпадает.")
    current = slot()
    if local_only:
        roots = [(current, d / "agents", False)]
    else:
        roots = [(n, slot_home(n) / "fh-workers" / sid / "agents", False) for n in slots()]
    origin = info.get("fh_origin")
    old = info.get("fh_original", "")
    if not local_only and origin in slots() and isinstance(old, str) and SID.fullmatch(old):
        roots.append((origin, slot_home(origin) / "sessions" / old / "agents", True))
    result = []
    for n, folder, past in roots:
        if not folder.is_dir() or folder.resolve() != folder:
            continue
        for f in folder.glob("*/job.json"):
            if f.resolve() != f or not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,39}", f.parent.name):
                continue
            jdir = f.parent
            if action != "list" and (n != owner or jdir.name != name or legacy != past):
                continue
            try:
                job = read(f)
                running = job["state"] == "running"
                if running:
                    with (jdir / "job.lock").open("rb") as lock:
                        try:
                            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                        except BlockingIOError:
                            pass
                        else:
                            job = read(f)
                            if job["state"] == "running":
                                job.update(state="error", reply="Исполнитель завершился без ответа.")
                rounds = job.get("round")
                rounds = rounds if type(rounds) is int and rounds >= 1 else 1
                if action == "result":
                    request = jdir / "request.txt"
                    history = []
                    rounds_file = jdir / "rounds.json"
                    if (
                        rounds_file.is_file()
                        and not rounds_file.is_symlink()
                        and rounds_file.resolve() == rounds_file
                    ):
                        try:
                            raw = read(rounds_file)
                            if isinstance(raw, list):
                                for item in raw:
                                    if not isinstance(item, dict):
                                        continue
                                    started = item.get("started")
                                    ended = item.get("ended")
                                    st = started if isinstance(started, (int, float)) else 0
                                    en = ended if isinstance(ended, (int, float)) else None
                                    rno = item.get("round")
                                    history.append(
                                        {
                                            "round": rno if type(rno) is int and rno >= 1 else len(history) + 1,
                                            "title": str(item.get("title") or ""),
                                            "task": str(item.get("task") or item.get("title") or ""),
                                            "status": str(item.get("state") or "done"),
                                            "started": st,
                                            "seconds": max(0, int(en - st)) if (en is not None and st > 0) else 0,
                                            "reply": str(item.get("reply") or ""),
                                        }
                                    )
                        except (OSError, ValueError):
                            history = []
                    return {
                        "reply": str(job.get("reply") or ""),
                        "task": request.read_text(encoding="utf-8")
                        if request.is_file() and not request.is_symlink()
                        else job["title"],
                        "rounds": max(rounds, len(history) + 1),
                        "history": history,
                    }
                if action == "stop":
                    if n != current or past:
                        raise ValueError("Остановить можно в профиле запуска.")
                    if job["state"] == "running":
                        (jdir / "stop").touch()
                    return {"ok": True}
                meta = jdir / ".state/meta.json"
                cfg = jdir / "config.json"
                usage = read(meta) if meta.is_file() else {}
                cfg = read(cfg) if cfg.is_file() else {}
                live = read(jdir / "activity.json") if (jdir / "activity.json").is_file() else {}
                model = live.get("model") or cfg.get("model") or job.get('requested_model', '')
                result.append(
                    {
                        "name": jdir.name,
                        "slot": n,
                        "legacy": past,
                        "local": n == current and not past,
                        "task": job["title"],
                        "status": job["state"],
                        "rounds": rounds,
                        "model": model,
                        "api_slot": live.get('api_slot'),
                        "request_model": live.get('model'),
                        "reported_model": live.get('reported_model'),
                        "started": job["started"],
                        "seconds": max(0, int(job.get("ended", time.time()) - job["started"])),
                        "effort": live.get("effort", cfg.get("reasoning_effort")),
                        "requested": cfg.get("reasoning_effort"),
                        "wire": "effort" in live,
                        "step": live.get("step"),
                        "events": live.get("events", []),
                        "calls": usage.get("model_calls", 0),
                        "tools": usage.get("bash_calls", 0),
                        "input": usage.get("input_tokens", 0),
                        "output": usage.get("output_tokens", 0),
                    }
                )
            except (OSError, KeyError, json.JSONDecodeError):
                continue
    if action != "list":
        raise ValueError("Помощник не найден.")
    return {"agents": sorted(result, key=lambda r: r["started"], reverse=True), "slot": current}
