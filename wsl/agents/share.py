"""Translate only the working context to the profile about to continue this chat."""

import copy
import json
from pathlib import Path


def portable(items, src, cfg, old, dest):
    from freehand import export, session
    from freehand.runtime import providers as p

    # Responses is Freehand's native interchange format. Discard provider-bound
    # reasoning/signatures and the old meter, but retain active tool pairs and summaries.
    items = copy.deepcopy(items)
    p.get(src).strip_reasoning(items)
    converted = p.convert(items, src, p.RESPONSES)
    if converted is None:
        raise ValueError("Неподдерживаемый формат контекста.")
    new = []
    first = True
    for it in converted:
        role, typ = it.get("role"), it.get("type")
        if typ == "reasoning" or role in ("system", "developer"):
            continue
        if role not in ("user", "assistant") and typ not in ("function_call", "function_call_output"):
            continue
        it.pop("id", None)
        if role == "user":
            c = it.get("content")
            if isinstance(c, str) and c.startswith("[harness] turn "):
                continue
            if isinstance(c, str):
                c = it["content"] = [{"type": "input_text", "text": c}]
            if c and str(c[0].get("text", "")).startswith("[harness] turn "):
                continue
            if first:
                first = False
                prefix = session.context_block(Path(cfg["workdir"]), project=cfg["project_instructions"])
                if c and c[0].get("type") == "input_text":
                    c[0]["text"] = prefix + export.user_text(c[0].get("text", ""))
                else:
                    c.insert(0, {"type": "input_text", "text": prefix})
        new.append(it)
    if not new:
        raise ValueError("Нет переносимого контекста.")
    result = p.convert(new, p.RESPONSES, cfg["provider"])
    if result is None:
        raise ValueError("Формат целевой модели не поддерживается.")
    # Rebase references to the session itself, never the entire profile tree.
    if old == dest:
        return result
    return json.loads(json.dumps(result, ensure_ascii=False).replace(str(old), str(dest)))
