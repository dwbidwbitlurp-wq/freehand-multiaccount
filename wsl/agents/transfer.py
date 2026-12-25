"""Cooperative handoff of a single turn. Never take a lock away from another writer."""

import contextlib
import fcntl
import re
import select
import socket
import threading
import time
import uuid
from pathlib import Path

from freehand import control, session
from shared import BASE, atomic, read, shared, slot, slot_home

CONTINUE = (
    "Продолжи последнюю незавершённую задачу с сохранённого места. Сначала проверь, что уже "
    "выполнено и в каком состоянии файлы и процессы. Не повторяй завершённые действия. "
    "Если результат операции неизвестен, не повторяй её вслепую: проверь или уточни у меня."
)
ERRORS = ("error", "stopped_usage_limit")
STALE = "Состояние чата изменилось. Проверьте последние сообщения и повторите действие."


def record(d, name):
    try:
        data = read(d / ".state" / name)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def signature(d):
    # Bind a button to a specific answer, not just to a conversation ID.
    return ":".join(
        str((d / f).stat().st_mtime_ns) if (d / f).is_file() else "0"
        for f in ("transcript.json", "log/journal.jsonl", ".state/workbench.json")
    )


def action(c):
    if c.busy or c.stopping:
        return None
    d = c.dir
    if c.elsewhere or c.locked_elsewhere():
        if shared(d):
            owner = record(d, "fh-turn.json")
            if (
                owner.get("active")
                and owner.get("slot") != slot()
                and re.fullmatch("[a-f0-9]{32}", str(owner.get("turn", "")))
            ):
                return dict(kind="transfer", source=owner["slot"], revision=owner["turn"])
        return None
    outcome = record(d, "workbench.json").get("outcome")
    if outcome not in ERRORS or not c.agent.items:
        return None
    return dict(kind="resume", revision=signature(d))


def has_workers(d, n, turn=None):
    folders = [slot_home(n) / "fh-workers" / d.name / "agents"] if shared(d) else [d / "agents"]
    for root in folders:
        for path in root.glob("*/job.lock"):
            if turn:
                try:
                    job = read(path.with_name("job.json"))
                    if job.get("parent_turn") and job["parent_turn"] != turn:
                        continue
                except (OSError, ValueError):
                    pass
            try:
                with path.open("rb") as lock:
                    fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
            except BlockingIOError:
                return True
            except FileNotFoundError:
                pass
    return False


def address(turn):
    return str(BASE / "locks" / ("move-" + turn))


class Turn:
    """A short-lived local socket, used only during an active shared web turn."""

    def __init__(self, c):
        self.c = c
        self.n = slot()
        self.turn = uuid.uuid4().hex
        self.path = c.dir / ".state/fh-turn.json"
        self.previous_end = record(c.dir, 'workbench.json').get('turn_id')
        self.target = None
        self.closed = False
        self.server = socket.socket(socket.AF_UNIX)
        self.signal, self.exit = socket.socketpair()

    def start(self):
        self.server.bind(address(self.turn))
        self.server.listen(2)
        atomic(self.path, dict(active=True, turn=self.turn, slot=self.n))
        def relay(wire):
            if not self.closed:
                atomic(self.path, dict(active=True, turn=self.turn, slot=self.n, wire=wire))
        self.c._studio_relay = relay
        threading.Thread(target=self.listen, daemon=True, name="fh-handoff").start()

    def listen(self):
        import auto_chat
        with self.signal, self.server:
            while not self.closed:
                ready, _, _ = select.select([self.server, self.signal], [], [], 1.0)
                if self.signal in ready or self.closed:
                    return
                if not ready:
                    auto_chat.tick(self.c)
                    continue
                peer, _ = self.server.accept()
                with peer, contextlib.suppress(OSError):
                    peer.settimeout(1)
                    try:
                        dest = int(peer.recv(3, socket.MSG_WAITALL))
                    except ValueError:
                        continue
                    if not 1 <= dest <= 500 or dest == self.n:
                        continue
                    c = self.c
                    with c.lock:
                        if (
                            self.closed
                            or not c.busy
                            or c.stopping
                            or c.waiting
                            or c.queued
                            or c.deferred
                            or c.shell_proc is not None
                            or self.target is not None
                        ):
                            peer.sendall(b"busy")
                            continue
                        if not c.agent.items or c.agent.meta.get("status") != "running":
                            peer.sendall(b"changed")
                            continue
                        self.target = dest
                        c.interrupt()
                    peer.sendall(b"ok")

    def finish(self):
        self.closed = True
        self.c._studio_relay = None
        self.exit.close()
        with contextlib.suppress(OSError):
            Path(address(self.turn)).unlink(missing_ok=True)
        outcome = record(self.c.dir, 'workbench.json')
        status = outcome.get('outcome')
        completed = (status in ('replied', 'done') and bool(outcome.get('turn_id'))
                     and outcome['turn_id'] != self.previous_end and self.target is None)
        release = self.target if status == "interrupted" else None
        with contextlib.suppress(OSError):
            atomic(
                self.path,
                dict(
                    active=False,
                    turn=self.turn,
                    slot=self.n,
                    target=release,
                    completed=completed,
                    revision=signature(self.c.dir),
                ),
            )


def start(c):
    turn = None
    try:
        turn = Turn(c)
        turn.start()
        return turn
    except (OSError, RuntimeError):
        if turn:
            turn.server.close()
            turn.signal.close()
            turn.exit.close()
            with contextlib.suppress(OSError):
                Path(address(turn.turn)).unlink(missing_ok=True)
        return None


def request_stop(c, expected):
    if not shared(c.dir) or expected["source"] == slot():
        raise ValueError(STALE)
    try:
        with socket.socket(socket.AF_UNIX) as client:
            client.settimeout(5)
            client.connect(address(expected["revision"]))
            client.sendall(f"{slot():03d}".encode())
            result = client.recv(16)
    except OSError as exc:
        raise ValueError(
            "Не удалось получить подтверждение предыдущего окна. Второй агент не запущен."
        ) from exc
    if result == b"busy":
        raise ValueError(
            "В исходном окне есть очередь или уже идёт остановка. Проверьте его и повторите."
        )
    if result != b"ok":
        raise ValueError(STALE)
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        rec = record(c.dir, "fh-turn.json")
        if rec.get("turn") != expected["revision"]:
            raise ValueError(STALE)
        if not rec.get("active"):
            if rec.get("target") != slot():
                raise ValueError("Задача уже завершилась. Новая отправка не нужна.")
            if not has_workers(c.dir, expected["source"], expected["revision"]) and not c.locked_elsewhere():
                # The writer is dropped just after publication of the receipt.
                with (BASE / "locks" / c.dir.name).open("rb") as lock:
                    try:
                        fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
                    except BlockingIOError:
                        pass
                    else:
                        return
        time.sleep(0.08)
    raise ValueError(
        "Предыдущий профиль ещё не подтвердил полную остановку. Второй запрос не отправлен."
    )


def check(c, expected):
    # Called under both the new profile's controller lock and the shared writer lock.
    if c.busy or c.stopping or c.locked_elsewhere():
        raise ValueError(STALE)
    if expected['kind'] == 'after':
        rec = record(c.dir, 'fh-turn.json')
        if (rec.get('turn') != expected['revision'] or rec.get('slot') != expected['source']
                or rec.get('active') or not rec.get('completed') or rec.get('target')
                or rec.get('revision') != signature(c.dir)
                or record(c.dir, 'workbench.json').get('outcome') not in ('replied', 'done')
                or c.shell_proc is not None or c.queued):
            raise ValueError(STALE)
    elif expected["kind"] == "transfer":
        rec = record(c.dir, "fh-turn.json")
        if (
            rec.get("turn") != expected["revision"]
            or rec.get("target") != slot()
            or rec.get("active")
            or rec.get("revision") != signature(c.dir)
            or record(c.dir, "workbench.json").get("outcome") != "interrupted"
        ):
            raise ValueError(STALE)
    elif action(c) != expected:
        raise ValueError(STALE)
    if not c.agent.items:
        raise ValueError("Нет рабочего контекста для продолжения.")


def after(c, body, guarded):
    # Only a plain-text follow-up explicitly armed by the user. Never stop or
    # steer a running owner. Revalidate under the same writer lock as send().
    revision, source, text = body.get('revision'), body.get('source'), body.get('text')
    if (not shared(c.dir) or type(source) is not int or source == slot()
            or not isinstance(revision, str) or not re.fullmatch('[a-f0-9]{32}', revision)
            or not isinstance(text, str) or not text.strip() or text.lstrip().startswith(('!', '/'))):
        raise ValueError(STALE)
    expected = dict(kind='after', revision=revision, source=source)
    # The native session lock is released just before the completion receipt.
    # Wait briefly for that receipt only; never retry a send or wait on a new turn.
    for _ in range(25):
        rec = record(c.dir, 'fh-turn.json')
        if rec.get('turn') != revision or rec.get('slot') != source:
            raise ValueError(STALE)
        if not rec.get('active'):
            if not rec.get('completed'):
                raise ValueError('Ответ не завершён успешно. Сообщение не отправлено.')
            break
        time.sleep(0.04)
    else:
        raise ValueError('Ожидается завершение ответа. Сообщение не отправлено.')
    return {'result': guarded(c, text, _fh_expected=expected)}


def handle(c, body, guarded):
    if body.get('kind') == 'after':
        return after(c, body, guarded)
    with c.lock:
        expected = action(c)
        if (
            not expected
            or body.get("kind") != expected["kind"]
            or body.get("revision") != expected["revision"]
        ):
            raise ValueError(STALE)
        from helper_choice import auto_managed
        problem = None if auto_managed(c.agent.cfg, c.dir) else session.credentials_problem(c.agent.cfg)
        if problem:
            raise control.ControlError(problem)
        if c.shell_proc is not None or c.queued:
            raise ValueError("Сначала дождитесь завершения локальных команд.")
    if expected["kind"] == "transfer":
        request_stop(c, expected)
    return {"result": guarded(c, CONTINUE, _fh_expected=expected)}
