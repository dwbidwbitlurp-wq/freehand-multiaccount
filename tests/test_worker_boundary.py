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
                (d / "stop").touch()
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
