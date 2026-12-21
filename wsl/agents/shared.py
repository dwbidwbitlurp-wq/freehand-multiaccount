"""One native Freehand conversation tree, separate slot settings. Only for fh-slot.

The native journal, transcript, images and turn lock stay together. The config
read by a given process always belongs to its own slot. No sync daemon.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import uuid
from pathlib import Path, PosixPath

SID = re.compile(r"\d{8}-\d{6}-[a-f0-9]{6}")
HINT = "Subagents are available via fh-agent --help."
BASE = Path.home() / ".freehand-shared"
ROOT = BASE / "sessions"


def slot_home(n):
    return Path.home() / f".freehand-{n}"


def slot():
    n = int(os.environ.get("FH_SLOT", "0"))
    if not 1 <= n <= 500 or os.getenv("FREEHAND_HOME") != str(slot_home(n)):
        raise ValueError("Окно не относится к FH Menu.")
    return n


def slots():
    f = Path.home() / ".config/freehand-multi/config.env"
    m = re.search(r"""^FH_SLOT_COUNT=['"]?(\d+)""", f.read_text(), re.M)
    if not m or not 1 <= int(m[1]) <= 500:
        raise ValueError("Не найдено число профилей FH Menu.")
    return range(1, int(m[1]) + 1)


def read(p):
    return json.loads(p.read_bytes())


def atomic(p, data):
    f = p.with_name("." + p.name + "." + uuid.uuid4().hex)
    try:
        f.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        os.replace(f, p)
    finally:
        f.unlink(missing_ok=True)


def settings(n, sid):
    if not SID.fullmatch(sid):
        raise ValueError("Нет такого диалога.")
    return slot_home(n) / "fh-session-settings" / sid / "config.json"


class View(PosixPath):
    """Freehand uses d / 'config.json' for creation, loading, settings and forks."""

    def __truediv__(self, name):
        if name == "config.json" and self.parent == ROOT and SID.fullmatch(self.name):
            target = settings(slot(), self.name)
            target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            return target
        return super().__truediv__(name)


def shared(d):
    return d.parent == ROOT and bool(SID.fullmatch(d.name))


def ensure(d):
    from freehand import session

    p = View(d) / "config.json"
    if p.is_file():
        return
    info = read(d / "session.json")
    cwd = Path(info["cwd"])
    session.read_settings()
    cfg = session.new_config(cwd, interactive=True)
    cfg["project_instructions"] = bool(session.project_path(info) and session.trust(cwd) is True)
    # Install only when absent, including two servers opening one conversation together.
    tmp = p.with_name(uuid.uuid4().hex)
    try:
        atomic(tmp, cfg)
        with contextlib.suppress(FileExistsError):
            os.link(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


def writer(d):
    from freehand.runtime.agent import SessionBusy

    # Covers setup and snapshot creation before Freehand takes its native session lock.
    handle = (BASE / "locks" / d.name).open("a")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if not (d / "session.json").is_file():
            raise ValueError("Чат уже удалён в другом окне.")
        return handle
    except BlockingIOError:
        handle.close()
        raise SessionBusy(
            "В этом чате уже работает другой профиль. Дождитесь окончания ответа."
        ) from None
    except BaseException:
        handle.close()
        raise


def import_key(d):
    return [
        [s.st_size, s.st_mtime_ns]
        for name in ["session.json", "transcript.json", "messages.json", "log/journal.jsonl"]
        if (p := d / name).is_file() and (s := p.stat())
    ]


def legacy_id(d, info, cfg):
    # Fold *only* identical old exports. A different continuation, an archived/pinned
    # chat, a file attachment or its own helper means a distinct conversation.
    if (
        not re.match(r"^Из #\d+ · ", info.get("title") or "")
        or info.get("pinned")
        or info.get("archived")
        or (d / "agents").exists()
        or (d / "images").exists()
    ):
        return None
    h = hashlib.sha256(json.dumps([info["title"], info.get("cwd"), cfg["provider"]]).encode())
    for name in ("log/journal.jsonl", "transcript.json"):
        h.update((d / name).read_bytes().replace(str(d).encode(), b"<local-session>"))
    return h.hexdigest()


def transfer(d, n, info, cfg, sid):
    from freehand.runtime.agent import sha

    target = ROOT / sid
    with tempfile.TemporaryDirectory(dir=BASE, prefix="import-") as tmp:
        stage = Path(tmp) / sid
        stage.mkdir()
        (stage / ".state").mkdir()
        (stage / "log").mkdir()
        for name in (
            "messages.json",
            "prompt.md",
            "log/journal.jsonl",
            "transcript.json",
            ".state/workbench.json",
        ):
            if (d / name).is_file():
                if (d / name).resolve() != d / name:
                    raise ValueError("Перенаправленный файл чата")
                shutil.copyfile(d / name, stage / name)
        for name in ("images", "log/outputs"):
            path = d / name
            if path.is_dir() and not path.is_symlink():
                (stage / name).mkdir(exist_ok=True)
                for f in path.iterdir():
                    if f.is_file() and not f.is_symlink():
                        shutil.copyfile(f, stage / name / f.name)
        # Old snapshot references are local to the old undo store. Never apply them
        # to a different project. Old logs and undo data remain in the original slot.
        if (stage / "messages.json").is_file():
            records = read(stage / "messages.json")
            for r in records:
                r["commit"] = None
            atomic(stage / "messages.json", records)
            del records
        log = stage / "log/journal.jsonl"
        if log.is_file():
            # Stage one JSONL record at a time instead of retaining both the
            # source and the re-encoded journal until the import finishes.
            rebuilt = log.with_suffix(".tmp")
            with log.open(encoding="utf-8-sig") as source, rebuilt.open("w", encoding="utf-8") as out:
                for line in source:
                    if not line.strip():
                        continue
                    row = json.loads(line)
                    if row.get("kind") == "changes":
                        continue
                    if row.get("kind") == "tool_result" and row.get("output"):
                        row["output"] = str(target / "log/outputs" / Path(row["output"]).name)
                    out.write(json.dumps(row, ensure_ascii=False) + "\n")
            rebuilt.replace(log)
        tf = stage / "transcript.json"
        data = tf.read_bytes()
        if not isinstance(json.loads(data)["items"], list):
            raise ValueError("Некорректный контекст")
        data = data.replace(str(d).encode(), str(target).encode())
        tf.write_bytes(data)
        shutil.copyfile(tf, stage / ".state/transcript.last_good.json")
        meta = read(d / ".state/meta.json")
        meta.update(transcript_sha=sha(data), fh_slot=n, fh_format=cfg["provider"])
        atomic(stage / ".state/meta.json", meta)
        (stage / ".state/session.lock").touch()
        atomic(stage / "session.json", dict(info, id=sid, fh_origin=n, fh_original=d.name))
        p = settings(n, sid)
        p.parent.mkdir(parents=True, exist_ok=True)
        if not p.exists():
            atomic(p, cfg)
        stage.rename(target)


def migrate():
    """Import each legacy ID once. Deletion or newer local timestamps must not resurrect it."""
    slot()
    for path in (BASE, ROOT, BASE / "locks"):
        if path.is_symlink():
            raise ValueError("Перенаправленный каталог общих чатов")
        path.mkdir(mode=0o700, exist_ok=True)
    pending = []
    with (BASE / "import.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        mp = BASE / "imports.json"
        index = read(mp) if mp.is_file() else {}
        ids = {v["digest"]: v["id"] for v in index.values() if v.get("digest")}
        for n in slots():
            src = slot_home(n) / "sessions"
            if not src.is_dir() or src.resolve() != src:
                continue
            for d in sorted(src.iterdir()):
                if not SID.fullmatch(d.name) or d.is_symlink():
                    continue
                key = f"{n}:{d.name}"
                try:
                    # Once mapped, only the shared chat is authoritative. Old windows,
                    # title generators and restores may still touch the legacy files.
                    if key in index:
                        continue
                    if not (d / "transcript.json").is_file() or not (d / ".state/meta.json").is_file():
                        continue
                    fingerprint = import_key(d)
                    info = read(d / "session.json")
                    if not info.get("interactive") or info.get("id") != d.name:
                        continue
                    with contextlib.ExitStack() as stack:
                        for file in [d / ".state/session.lock", *(d / "agents").glob("*/job.lock")]:
                            if file.exists():
                                h = stack.enter_context(file.open("rb"))
                                fcntl.flock(h, fcntl.LOCK_SH | fcntl.LOCK_NB)
                        cfg = read(d / "config.json")
                        digest = legacy_id(d, info, cfg)
                        sid = ids.get(digest)
                        if not sid or not (ROOT / sid).is_dir():
                            sid = d.name
                            if (ROOT / sid).exists():
                                # Recovery from termination after the atomic directory rename
                                # but before persisting the mapping. Never overwrite another chat.
                                prior = read(ROOT / sid / "session.json")
                                if prior.get("fh_origin") == n and prior.get("fh_original") == d.name:
                                    index[key] = dict(id=sid, key=fingerprint, digest=digest)
                                    atomic(mp, index)
                                    continue
                                sid = sid[:-6] + uuid.uuid4().hex[:6]
                            transfer(d, n, info, cfg, sid)
                            if digest:
                                ids[digest] = sid
                        index[key] = dict(id=sid, key=fingerprint, digest=digest)
                        atomic(mp, index)
                except BlockingIOError:
                    pending.append(key)
                except Exception as exc:
                    print("FH Menu: не импортирован", key, type(exc).__name__, file=sys.stderr)
                    pending.append(key)
    return pending


def enable_agents_only():
    from freehand.runtime.agent import Agent

    original = Agent.load_prompt

    def prompt(self):
        original(self)
        if self.h.parent == slot_home(slot()) / "sessions":
            self.prompt += "\n" + HINT + "\n"

    Agent.load_prompt = prompt


def enable():
    from freehand import session, snapshots, workbench
    from freehand.runtime.agent import Agent
    from share import portable

    if getattr(Agent, "_fh_enabled", False):
        return
    pending = migrate()
    Agent._fh_enabled = True
    session.sessions_dir = lambda: View(ROOT)
    local_records = workbench.all_records

    def records(trash=False):
        if trash:
            return local_records(True)
        return [
            {**session.info(p), "id": p.name, "trash": False}
            for p in View(ROOT).iterdir()
            if p.is_dir() and not p.is_symlink() and (p / "session.json").is_file()
        ]

    workbench.all_records = records
    store = snapshots.store_for
    snapshots.store_for = lambda workdir: BASE / "snapshots" / store(workdir).name
    load = Agent.load_state
    save = Agent.save_transcript
    prompt = Agent.load_prompt
    repair = Agent.repair_tool_pairs
    original_lock = Agent._session_lock

    def load_state(self):
        if not shared(self.h):
            return load(self)
        self.h = View(self.h)
        ensure(self.h)
        resumed = load(self)
        if resumed and self.items:
            cfg = read(self.h / "config.json")
            fmt = self.meta.get("fh_format", cfg["provider"])
            if self.meta.get("fh_slot", slot()) != slot() or fmt != cfg["provider"]:
                self.items = portable(self.items, fmt, cfg, self.h, self.h)
                self.saved_len = len(self.items)
                self.meta["auth"] = None
                self.meta["session_id"] = uuid.uuid4().hex
        return resumed

    def save_transcript(self, *a, **kw):
        if shared(self.h):
            self.meta.update(fh_slot=slot(), fh_format=self.cfg["provider"])
        return save(self, *a, **kw)

    def load_prompt(self):
        prompt(self)
        if shared(self.h):
            self.prompt += "\n" + HINT + "\n"

    def safe_repair(self):
        # A second reader opened during a streamed tool call must never "repair"
        # and write another slot's in-flight context. Repair in memory until a turn.
        if shared(self.h):
            from freehand.runtime.agent import NO_RESULT

            return self.provider.pair_calls(self.items, NO_RESULT)
        return repair(self)

    @contextlib.contextmanager
    def turn_lock(self):
        lease = None
        if shared(self.h) and not getattr(self, "_fh_lease", None):
            lease = writer(self.h)
        try:
            with original_lock(self):
                yield
        finally:
            if lease:
                lease.close()

    Agent.load_state = load_state
    Agent.save_transcript = save_transcript
    Agent.load_prompt = load_prompt
    Agent.repair_tool_pairs = safe_repair
    Agent._session_lock = turn_lock
    return pending
