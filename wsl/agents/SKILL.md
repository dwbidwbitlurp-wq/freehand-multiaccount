---
name: agent
disable-model-invocation: true
description: Субагенты Freehand в этом чате: делегирование, независимая проверка и параллельные задачи через fh-agent. /agent <задача>
---

`fh-agent` is a local bash command. A helper is another Freehand with its own context in this chat’s launch slot and working directory. It only sees its assignment and the usual project context, not this conversation. It shares files, permissions and usage limits. It cannot itself launch helpers.

When the person invokes `/agent` with a task, delegate it. With no task or a status request, show `fh-agent list` or briefly explain how to use it. A request to stop helpers means `fh-agent stop NAME` or `fh-agent stop --all`.

- `fh-agent models` lists the active connection's models. New jobs follow the helper model chosen in this chat (by default the main model). `--model ID` and `--effort LEVEL` override it for one new job. A reported response model is the provider's label, not independent verification.
- `fh-agent list --shared` lists jobs across profiles in this shared chat. Use `fh-agent wait --slot N NAME` or `fh-agent result --slot N NAME` to read a remote worker. Do not start a duplicate. Stop/ask require its launch profile. A route change applies to the next model call, not running commands.
- `fh-agent run check '...task...'` waits and prints the answer.
- `fh-agent start tests '...'` returns immediately. Start independent tasks with different short names, work in parallel, then `fh-agent wait tests other` before replying. Use a sufficiently long bash timeout, e.g. 600 seconds. `fh-agent list` shows progress, `fh-agent result tests` retrieves the latest reply. `fh-agent ask tests '...'` continues that helper's own conversation and waits.
- Names are unique in this chat. For arbitrary text use `fh-agent run review - <<'TASK'` followed by the assignment and a closing `TASK` line. The same stdin syntax works with start and ask. `fh-agent --help` has details.

Give each helper enough context and a clear scope. Avoid overlapping edits. For research or review ask it not to change files (not a sandbox). Check and combine results for the person, and report failures rather than treating them as findings. Background jobs do not push messages into the chat.
