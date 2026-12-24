"""A stop in another turn must not kill old, still useful background jobs."""

import io
import json
import os
import runpy
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

worker = runpy.run_path(
    str(Path(__file__).resolve().parents[1] / "wsl/agents/fh-agent")
)


def check(owner, revision, cancel_poll):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        (d / ".state").mkdir()
        (d / ".state/fh-turn.json").write_text(
            json.dumps({"slot": owner, "turn": revision})
        )
        n, stops = [], []

        def poll(ms):
            n.append(ms)
            if len(n) == 2:
                (d / "stop").write_text("")
            assert len(n) <= 2

        agent = SimpleNamespace(cancel=lambda: stops.append(len(n)))
        with (
            patch.dict(os.environ, {"FH_SLOT": "1"}),
            patch("select.poll", return_value=SimpleNamespace(poll=poll)),
        ):
            worker["watch"](
                agent,
                d,
                -1,
                io.StringIO('{"kind":"interrupt"}\n'),
                d,
                {"parent_turn": "x"},
            )
        assert stops == [cancel_poll], stops


check(1, "x", 1)
check(2, "z", 2)
check(1, "y", 2)
print(
    "PASS: own turn stops helper; different turn and profile ignored; targeted Stop always works."
)


# The foreground launcher may disappear during a quota wait. Follow a live
# Freehand host instead, without masking its shutdown or an explicit stop.
def host_check(stop):
    with tempfile.TemporaryDirectory() as tmp:
        d = Path(tmp)
        watched, stopped, calls = {11}, [], []

        def poll(ms):
            calls.append(ms)
            if len(calls) == 1:
                return [(11, 1)]
            assert watched == {22}
            if ms == 0:
                return []
            if stop:
                (d / "stop").write_text("")
                return []
            return [(22, 1)]

        fake = SimpleNamespace(
            poll=poll, register=lambda n, _: watched.add(n), unregister=watched.remove
        )
        agent = SimpleNamespace(_fh_waiting=True, cancel=lambda: stopped.append(True))
        with (
            patch.dict(os.environ, {"FH_AGENT_HOST": "22222"}),
            patch("select.poll", return_value=fake),
            patch("os.pidfd_open", return_value=22, create=True),
            patch("os.close") as close,
        ):
            worker["watch"](agent, d, 11, None, d, {})
            close.assert_called_once_with(11)
        assert calls == [300, 0, 300] and stopped == [True]


host_check(True)
host_check(False)
print(
    "PASS: foreground timeout during wait follows live host; user stop and host exit still cancel."
)
