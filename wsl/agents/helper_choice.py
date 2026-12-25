"""Per-chat helper defaults. Reuse Freehand's connection; never copy login data."""

from pathlib import Path

from shared import atomic, read, shared


def choice_file(chat, cfg):
    from chat_choice import service

    route = service(cfg)
    if not route:
        return None  # gateway aliases can silently switch the API and transcript format
    return Path(chat) / ".state" / ("fh-helpers-" + route + ".json")


def preferred(chat, cfg):
    path = choice_file(chat, cfg)
    if not path or not path.is_file():
        return None
    model = read(path).get("model")
    if not isinstance(model, str) or not model:
        raise ValueError("Проверьте настройку модели помощников.")
    return model


def catalog(cfg, chat=None, *, source=False):
    from freehand import ui
    from freehand.runtime import auth
    import auto_chat
    from shared import slot, slot_home

    try:
        account = None
        if auto_chat.supported(cfg):
            st = auto_chat.load(chat,eligible=True) if chat and shared(chat) else {}
            account = slot()
            if st.get("mode") == "auto":
                account = st.get("current")
                if not account:
                    raise ValueError("Очередь исчерпана.")
            with auto_chat.profile_lease(account):
                if not auto_chat.enabled_slot(account):
                    raise ValueError("Профиль отключён.")
                if st.get("mode") == "auto":
                    expected = next(r["key"] for r in st["order"] if r["n"] == account)
                    if auto_chat.identity(account)[0] != expected:
                        raise ValueError("Аккаунт изменился.")
                token = auth.Store(slot_home(account)).access_token()
                models = [m["slug"] for m in auth.list_models(token)]
        else:
            models = ui.offered_models(cfg)
        models = list(dict.fromkeys(m for m in models if isinstance(m, str) and m))
        return (models, account) if source else models
    except Exception:
        raise ValueError(
            "Не удалось получить модели текущего подключения. Проверьте очередь, вход и сеть."
        ) from None


def picker(c, data):
    with c.lock:
        cfg = c.agent.cfg.copy()
    chat = c.dir
    path = choice_file(chat, cfg)
    if not path:
        raise ValueError("Для этого подключения доступна только модель основного чата.")
    if data.get("action") == "set":
        value = data.get("model")
        if value is not None:
            if (
                not isinstance(value, str)
                or not value
                or value not in catalog(cfg, chat)
            ):
                raise ValueError("Модель не найдена в каталоге текущего подключения.")
            atomic(path, {"model": value})
        else:
            path.unlink(missing_ok=True)
        return {"model": value}
    models, account = catalog(cfg, chat, source=True)
    return {
        "models": models,
        "api_slot": account,
        "model": preferred(chat, cfg),
        "parent": cfg.get("model"),
        "shared": shared(chat),
    }


def auto_managed(cfg, chat):
    """True when Shared Auto controls API routing/auth for this chat."""
    import auto_chat
    if not chat or not shared(chat) or not auto_chat.supported(cfg):
        return False
    st = auto_chat.load(chat, eligible=True)
    return st.get('mode') == 'auto'


def parked(cfg,chat):
    # Desk and worker may share a transcript but not a provider. Defer only
    # for the exact native account type actually controlled by Shared Auto.
    import auto_chat
    if not chat or not shared(chat) or not auto_chat.supported(cfg): return False
    st=auto_chat.load(chat,eligible=True)
    return st.get('mode')=='auto' and (auto_chat.waiting(st) or auto_chat._paused(st))


def select(cfg, model, effort, chat=None):
    from freehand import session

    if model is not None and model != cfg.get("model"):
        if (
            cfg.get("gateway")
            or cfg.get("accounts")
            or not isinstance(model,str)
            or not model.strip() or len(model)>512 or not model.isprintable()
            # No account is available to list its models. Keep this exact
            # choice; the provider validates it on the first real pending
            # request after an official recovery. Never substitute a model.
            or (not parked(cfg,chat) and model not in catalog(cfg, chat))
        ):
            raise ValueError(
                "Для этого подключения модель не найдена. Подмена модели отключена."
            )
        cfg.update(session.model_changes(cfg, model))
        cfg["model"] = model
    if effort:
        if effort not in session.model_efforts(cfg):
            raise ValueError(f"{cfg['model']}: режим {effort} не поддерживается.")
        cfg["reasoning_effort"] = effort
