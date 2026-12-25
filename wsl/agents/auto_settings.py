"""Owner-local policy for Shared chats. No conversations or credentials leave WSL."""
import fcntl
import json
import os
import re
from pathlib import Path
import sys
import tempfile
import time
import uuid

PRIORITIES = ('auto', 'five_hour', 'week', 'five_hour_reset', 'week_reset', 'manual')
DEFAULT = {'enabled': False, 'interval': 5, 'priority': 'auto', 'all_profiles': True, 'order': [], 'version': None}


def directory():
    return Path(os.environ.get('XDG_CONFIG_HOME') or Path.home() / '.config') / 'freehand-multi'


def _config():
    root = directory()
    if root.is_symlink():
        raise ValueError('Недопустимый каталог настроек.')
    return root / 'auto-defaults.json'


def read_defaults():
    p = _config()
    if p.is_symlink():
        raise ValueError('Недопустимый файл настроек.')
    try:
        raw = json.loads(p.read_bytes())
    except FileNotFoundError:
        return DEFAULT.copy()
    if not isinstance(raw, dict) or not isinstance(raw.get('version'), str):
        raise ValueError('Общие настройки повреждены.')
    cfg={**fields(raw),'version':raw['version']}
    high=raw.get('_high',500)  # legacy globals never silently adopt an identity
    pending=raw.get('_pending',[])
    if type(high) is not int or not 0<=high<=500 or not isinstance(pending,list) or len(pending)>500 or any(type(n) is not int or not 1<=n<=high for n in pending):
        raise ValueError('Повреждён список профилей.')
    return {**cfg,'_high':high,'_pending':pending}


def fields(raw):
    enabled = raw.get('enabled')
    if enabled is None and raw.get('mode') in ('off', 'auto'):
        enabled = raw['mode'] == 'auto'
    interval, priority = raw.get('interval', 5), raw.get('priority', 'auto')
    if type(enabled) is not bool or type(interval) is not int or interval not in (0, 5, 10) or priority not in PRIORITIES:
        raise ValueError('Проверьте режим, интервал и порядок профилей.')
    all_profiles, order = raw.get('all_profiles',False), raw.get('order',[])
    if type(all_profiles) is not bool or not isinstance(order,list) or len(order)>500:
        raise ValueError('Некорректный выбор профилей.')
    seen_slots, seen_keys, selected = set(), set(), []
    for e in order:
        if not isinstance(e,dict): raise ValueError('Неверный профиль.')
        n,k=e.get('n'),e.get('key')
        if type(n) is not int or not 1<=n<=500 or not isinstance(k,str) or not re.fullmatch('[0-9a-f]{64}',k) or n in seen_slots or k in seen_keys:
            raise ValueError('Некорректный или повторяющийся профиль.')
        seen_slots.add(n); seen_keys.add(k)
        selected.append(dict(n=n,key=k,unknown=False))
    if enabled and not selected and not interval:
        raise ValueError('Выберите профили или ожидание сброса.')
    return dict(enabled=enabled, interval=interval, priority=priority,all_profiles=all_profiles,order=selected)


def verify_order(order, previous):
    import auto_chat as ac
    preserved={(e['n'],e['key']) for e in previous}
    allowed=set(ac.slots())
    for e in order:
        if (e['n'],e['key']) in preserved: continue
        if e['n'] not in allowed or ac.identity(e['n'])[0] != e['key'] or not ac.enabled_slot(e['n']):
            raise ValueError('Профиль изменился или отключён. Обновите список.')


def with_rows(data):
    import auto_chat as ac
    selected={e['n']:e for e in data['order']}
    rows=[]; seen=set()
    for n in dict.fromkeys([*selected,*ac.slots()]):
        p=ac.profile(n); old=selected.get(n)
        if not p and not old: continue
        status=(p or {}).get('status','signed_out')
        key=(p or {}).get('key')
        if old and key!=old['key']: status='mismatch'
        if key and key in seen: status='duplicate'
        if key: seen.add(key)
        available=bool(key and status not in ('mismatch','duplicate','disabled') and (not p['blocked'] or status in ac.TEMP_METER))
        ready=bool(available and ac.pickable(p,{'n':n,'key':old['key'] if old else key,'verified_only':True}))
        rows.append({**(p or {}),'n':n,'key':old['key'] if old else key,'status':status,'ready':ready,
                     'blocked':not available or bool((p or {}).get('blocked')),'selected':bool(old) or (not data['version'] and data['all_profiles'] and available),'available':available,'unknown':False})
    # Precompute numeric ranks once; WPF can switch columns without a second
    # WSL request, and the same tie-breakers drive the live chooser.
    now = time.time()
    def sort_key(r, mode):
        if not r['available'] or r['blocked']: return (3,)
        if not r['ready'] and not ac.reserve_windows(r): return (1,)
        return ac.priority(r, mode, now)
    for mode in PRIORITIES:
        if mode == 'manual': continue
        for i, row in enumerate(sorted(rows, key=lambda r: sort_key(r, mode))):
            row.setdefault('ranks', {})[mode] = i
    return {**{k:v for k,v in data.items() if not k.startswith('_')},'mode':'auto' if data['enabled'] else 'off','rows':rows}


def update_defaults(body):
    p = _config()
    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(p.with_suffix('.lock'), os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        previous = read_defaults()
        if 'version' not in body or body['version'] != previous['version']:
            raise ValueError('Настройки уже изменились. Обновите список.')
        data = fields({**previous, **body} if 'mode' not in body else {**previous, **body, 'enabled': body.get('enabled',body['mode']=='auto')})
        verify_order(data['order'],previous['order'])
        if data['enabled'] and not data['order'] and not data['interval']:
            raise ValueError('Выберите профили или ожидание сброса.')
        if data == fields(previous):
            return previous
        # Opting into all profiles explicitly authorizes genuinely new slots,
        # not replacement logins in an existing slot. Never lower the high-water
        # mark when the number of configured profiles shrinks.
        from shared import slots
        total=max(slots(),default=0)
        previous_high=previous.get('_high',total)
        data['_high']=max(total,previous_high)
        data['_pending']=(previous.get('_pending',[]) if data['all_profiles'] and previous.get('all_profiles') else [])
        return _store(p,data)


def _store(p,data):
    data={**data,'version':uuid.uuid4().hex}
    with tempfile.NamedTemporaryFile(mode='w',dir=p.parent,delete=False,encoding='utf-8') as f:
        tmp=Path(f.name)
        try:
            json.dump(data,f)
            f.flush(); os.fsync(f.fileno())
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
    try: os.replace(tmp,p)
    finally: tmp.unlink(missing_ok=True)
    return data


_discovered={}
def effective_defaults(*,force=False):
    # Ordinary chat checks read the small settings metadata. Discovery of
    # genuinely new slots is coalesced and has no provider/model/history I/O.
    cfg=read_defaults()
    if not cfg['enabled'] or not cfg['all_profiles']: return cfg
    p=_config(); now=time.monotonic()
    if not force and now < _discovered.get((p,cfg['version']),0): return cfg
    _discovered.clear(); _discovered[p,cfg['version']]=now+30
    import auto_chat as ac
    total=max(ac.slots(),default=0)
    if not cfg.get('_pending') and total<=cfg.get('_high',500): return cfg
    fd=os.open(p.with_suffix('.lock'),os.O_RDWR|os.O_CREAT|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,'r+') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        cfg=read_defaults()
        if not cfg['enabled'] or not cfg['all_profiles']: return cfg
        total=max(ac.slots(),default=0)
        high=cfg.get('_high',500)
        pending=set(cfg.get('_pending',[]))|set(range(high+1,total+1))
        order=list(cfg['order']); seen={e['key'] for e in order}
        bound={e['n'] for e in order}
        for n in sorted(pending):
            if n>total: pending.discard(n); continue  # removed slot becomes a tombstone
            try: key=ac.identity(n)[0]
            except (ValueError,OSError,TypeError,KeyError,ac.auth.AuthError): continue
            if not key: continue  # a newly created slot may still be signing in
            pending.discard(n)
            if n not in bound and key not in seen:
                order.append(dict(n=n,key=key,unknown=False)); seen.add(key)
        if order==cfg['order'] and high>=total and pending==set(cfg.get('_pending',[])): return cfg
        result=_store(p,{**cfg,'order':order,'_high':max(high,total),'_pending':sorted(pending)})
        _discovered[p,result['version']]=now+30
        return result


def check_shared():
    from shared import ROOT
    marker = Path.home() / '.local/share/fh-agents/.fh-menu-mode'
    if marker.is_symlink() or not marker.is_file() or marker.read_text().strip() != 'Shared':
        raise ValueError('Управление авто доступно в режиме общих чатов (Shared).')
    if ROOT.is_symlink() or ROOT.parent.is_symlink():
        raise ValueError('Недопустимый каталог чатов.')
    return ROOT


def chat_dir(sid):
    from shared import SID
    root = check_shared()
    if not isinstance(sid,str) or not SID.fullmatch(sid):
        raise ValueError('Нет такого общего чата.')
    chat = root/sid
    for p in (chat, chat/'session.json', chat/'.state', chat/'.state/fh-auto.json', chat/'.state/fh-auto.lock'):
        if p.is_symlink():
            raise ValueError('Недопустимый путь к настройкам чата.')
    if not (chat/'session.json').is_file() or not (chat/'.state').is_dir():
        raise ValueError('Нет такого общего чата.')
    return chat


def summary(chat, defaults):
    import auto_chat as ac
    from shared import read
    st = ac._raw_load(chat)
    if ac._needs_policy(st,defaults,True):
        st=dict(source='global',version=ac.global_version(st,defaults),order=defaults['order'],
                current=None)
    local = bool(st and st.get('source') != 'global')
    enabled = st.get('mode') == 'auto' if local else defaults['enabled']
    info = read(chat/'session.json')
    paused=set(st.get('spent',[]))
    if st.get('mode')=='auto' and st.get('service_pause'):
        paused.add(st['service_pause']['slot'])
    return {'paused_slots':sorted(paused),'id':chat.name,'sid':chat.name,'title':str(info.get('title') or chat.name)[:120],
            'availability':'requires_direct_chatgpt','source':'chat' if local else 'global','mode':'auto' if enabled else 'off','enabled':enabled,
            'interval':st.get('interval',5) if local else defaults['interval'],
            'priority':st.get('priority','auto') if local else defaults['priority'],
            'version':st.get('version'), 'global_version':defaults['version'], 'order':st.get('order',defaults['order']), 'current':st.get('current')}


def cli(args, body):
    root = check_shared()
    import auto_chat as ac
    if args == ['get'] or args == ['set']:
        data = effective_defaults(force=True) if args == ['get'] else update_defaults(body)
        return with_rows(data)
    if args in (['chats'], ['snapshot']):
        # Single defaults revision for both tabs, even during concurrent edits.
        data = effective_defaults(force=True) if args == ['snapshot'] else read_defaults()
        rows=[]
        if root.is_dir():
            for child in sorted(root.iterdir(), reverse=True):
                try: rows.append(summary(chat_dir(child.name), data))
                except (OSError, ValueError, TypeError, KeyError, AttributeError): continue
        if args == ['snapshot']:
            return {'Global':with_rows(data),'Chats':rows}
        return {'chats':rows}
    if len(args) != 2 or args[0] not in ('chat-set','chat-inherit'):
        raise ValueError('Неизвестная команда автонастроек.')
    chat=chat_dir(args[1]); defaults=read_defaults()
    with ac.edit(chat,eligible=True) as st:
        if 'version' not in body or body['version'] != st.get('version') or ('global_version' in body and body['global_version'] != defaults['version']):
            raise ValueError('Настройки чата изменились. Обновите список.')
        if args[0]=='chat-inherit':
            ac.apply_policy(st, defaults, ac.chat_origin(chat, st), 'global')
        else:
            data=fields(body)
            verify_order(data['order'],st.get('order',[]))
            ac.apply_policy(st, {**data,'version':uuid.uuid4().hex}, ac.chat_origin(chat, st), 'chat')
    return summary(chat, read_defaults())


if __name__=='__main__':
    sys.path.insert(0,str(Path(__file__).resolve().parent))
    os.umask(0o077)
    try:
        args=sys.argv[1:]; body={}
        if args and args[0] in ('set','chat-set','chat-inherit'):
            raw=sys.stdin.buffer.read(65537)
            if len(raw)>65536: raise ValueError('Слишком много параметров.')
            body=json.loads(raw.decode('utf-8-sig'))
            if not isinstance(body,dict): raise ValueError('Неверный формат параметров.')
        print(json.dumps(cli(args,body),ensure_ascii=False,allow_nan=False))
    except (ValueError, OSError, TypeError, KeyError) as exc:
        print(json.dumps({'error':str(exc) if type(exc) is ValueError else 'Не удалось прочитать настройки.'},ensure_ascii=False),file=sys.stderr)
        sys.exit(2)
