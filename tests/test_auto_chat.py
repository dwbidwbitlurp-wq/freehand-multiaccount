"""Synthetic profiles: no real logins or outbound requests, even on failure."""

import json
import os
import shutil
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

WSL = Path(__file__).resolve().parents[1] / "wsl"
sys.path.insert(0, str(WSL / "agents"))


def run(home):
    os.environ.update(
        HOME=str(home),
        XDG_CONFIG_HOME=str(home / ".config"),
        FH_SLOT="1",
        FH_CHAT_MODE="Shared",
        FREEHAND_HOME=str(home / ".freehand-1"),
    )
    import auto_chat as ac
    from freehand.runtime.agent import Agent, ModelError
    from freehand.runtime.providers import HTTPStatusError, Responses

    root = home / ".freehand-shared/sessions"
    config = home / ".config/freehand-multi"
    config.mkdir(parents=True)
    (config / "config.env").write_text("FH_SLOT_COUNT=4\n")
    bin = home / ".local/bin"
    bin.mkdir(parents=True)
    shutil.copyfile(WSL / "fh-slots-json", bin / "fh-slots-json")
    codex = bin / "codex"
    codex.write_text("#!/bin/sh\nexit 2\n")
    codex.chmod(0o700)
    cfg = {
        "model": "my-test-model",
        "api_base": "https://api.openai.com/v1",
        "auth": "chatgpt",
        "provider": "openai-responses",
        "workdir": str(home),
        "reasoning_effort": "xhigh",
    }
    for i in range(1, 5):
        d = ac.slot_home(i)
        d.mkdir()
        ac.atomic(
            d / "auth.json",
            {
                "active": "test",
                "accounts": {
                    "test": {
                        "subject": str(i),
                        "email": f"user{i}@example.com",
                        "refresh_token": "dummy",
                        "access_token": f"demo_{i}",
                        "expires_at": time.time() + 90000,
                    }
                },
            },
        )

    def cache(n, left=97, state="ok", age=0, week=97):
        d = ac.slot_home(n)
        (d / "codex").mkdir(exist_ok=True)
        (d / "codex/auth.json").touch()
        ac.atomic(
            d / "limits-cache.json",
            dict(
                checked=time.time() - age,
                codex_email=f"user{n}@example.com",
                state=state,
                windows=[
                    dict(remaining_percent=week, minutes=10080),
                    dict(remaining_percent=left, minutes=300),
                ]
                if left is not None
                else [],
            ),
        )

    def make(i):
        chat = root / f"20261224-123456-{i:06x}"
        (chat / ".state").mkdir(parents=True)
        ac.atomic(chat / "session.json", {"id": chat.name})
        ac.atomic(chat / "config.json", cfg)
        (chat / "prompt.md").write_text("test")
        return chat

    cache(1)
    cache(2, 89)
    a, b = make(1), make(2)
    initial = ac.options(a,cfg,{'action':'get'})
    assert initial['mode']=='off' and initial['source']=='global' and initial['interval']==5
    assert not ac.path(a).exists()
    assert ac.inspect_state({"mode":"off","current":None,"order":[{"n":2}]})["primary"]==2

    def setup(chat=a, order=(1, 3, 4), mode="auto", priority="manual"):
        return ac.options(
            chat,
            cfg,
            {
                "mode": mode,
                "priority": priority,
                "action": "save",
                "version": ac.load(chat).get("version"),
                "order": [
                    dict(n=n, key=ac.profile(n)["key"], unknown=n in (3, 4))
                    for n in order
                ],
            },
        )

    opened = []

    def no_window(*args, **kwargs):
        opened.append(True)
        raise AssertionError("Auto must not spawn a browser, a slot server or a shell")

    import types

    ac.subprocess = types.SimpleNamespace(
        Popen=no_window, DEVNULL=-3, SubprocessError=ac.subprocess.SubprocessError
    )

    # In the dialog only reserves are checked. Slot 1 stays primary even if
    # the reserve has better limits or local usage data is unavailable.
    def checked(n):
        return dict(n=n, key=ac.profile(n)["key"], unknown=False)

    def form(c):
        saved = ac.load(c)
        return dict(
            action="save",
            mode="auto",
            version=saved.get("version"),
            expected_current=saved.get("current"),
            primary=checked(1),
            order=[checked(2)],
        )

    cache(1, 8)
    settings = form(a)
    result = ac.options(a, cfg, settings)
    assert result["current"] == 1 and result["warm"] == 2 and not opened
    assert ac.options(a, cfg, form(a))["current"] == 1 and not opened
    old = form(a)
    cache(1, 2)
    assert ac.step(a)["current"] == 2
    for payload in (old, dict(form(a), primary=checked(1), expected_current=2)):
        try:
            ac.options(a, cfg, payload)
        except ValueError:
            pass
        else:
            raise AssertionError("stale or reordered primary accepted")
    assert ac.load(a)["current"] == 2
    setup(a, (), "off")
    opened.clear()
    print(
        "PASS: primary separate from reserve at 8%, no browser launch, stale dialog rejected"
    )
    ac.atomic(
        ac.path(a), dict(mode="pin", current=2, version="old", order=[checked(2)])
    )
    assert ac.load(a) == {"mode": "off", "version": "old"}
    try:
        setup(a, (1,), "pin")
    except ValueError:
        pass
    else:
        raise AssertionError("legacy override accepted")
    setup(a, (), "off")
    print("PASS: stale pins ignored and old UI requests rejected")
    # Auto priorities are not a stale snapshot of the UI or selection order.
    now = time.time()

    def meter(n, h, w, short, week):
        x = ac.profile(n).copy()
        x.update(
            left=min(h, w),
            five_hour=h,
            week=w,
            resets={"five_hour": now + short, "week": now + week},
        )
        return x

    x = meter(1, 100, 1, 30, 500)
    y = meter(2, 0, 45, 800, 40000)
    assert ac.eligible_after(x, now) == now + 500 < ac.eligible_after(y, now)
    assert ac.eligible_after(meter(1, 4, 1, 400, 700), now) == now + 700
    assert ac.eligible_after(meter(1, 100, 4, 200, 600), now) == 0
    cache(1, 8)
    cache(2, 83)
    cache(3, 100, week=1)
    cache(4, 100, week=28)
    assert setup(a, (1, 3, 2, 4), priority="auto")["warm"] == 4
    cache(4, 100, week=1)
    cache(1, 2)
    assert ac.step(a)["current"] == 2
    for n in (3, 4):
        (ac.slot_home(n) / "limits-cache.json").unlink()
        (ac.slot_home(n) / "codex/auth.json").unlink()
    setup(a, (), "off")
    opened.clear()
    print(
        "PASS 1% week skipped; 100% first; first usable reset across different windows"
    )
    # Different entry and continuation thresholds. Windows deliberately reversed.
    cache(1, 100, week=14)
    cache(2, 95, week=3.9)
    opts = {p["n"]:p for p in ac.options(a, cfg, {"action": "get"})["rows"]}
    assert (
        opts[1]["five_hour"] == 100
        and opts[1]["week"] == 14
        and not opts[1]["reserve_low"]
    )
    assert opts[2]["reserve_low"]
    assert setup(a, (2, 1, 3))["current"] == 1
    cache(1, 98, week=3)
    assert setup(a, (1, 2, 3))["current"] == 1
    cache(1, 98, week=2.1)
    assert ac.step(a)["warm"] is None
    cache(1, 98, week=2)
    assert ac.step(a)["warm"] == 3
    cache(1, 98, week=1.1)
    assert ac.step(a)["current"] == 1
    cache(1, 98, week=1)
    assert ac.step(a)["current"] == 3
    cache(1, 97, week=2)
    assert setup(a, (1, 3))["current"] == 3  # Not eligible for re-entry.
    setup(a, (), "off")  # Return to the original browser, then enable Auto there.
    cache(2, 90, week=4)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(2, 90, week=3.9)
    cache(1, 97, week=1)
    assert ac.step(a)["current"] == 3
    setup(a, (), "off")
    cache(1, 86, week=2)
    cache(2, 90, week=5)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, None, "error")
    assert ac.step(a)["current"] == 2
    setup(a, (), "off")
    cache(1, 86, week=2)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, 86, week=None)
    assert ac.step(a)["current"] == 2
    cache(1, 10, week=7)
    assert setup(a, (1, 2, 3))["warm"] == 2
    cache(1, 2, week=7)
    assert ac.step(a)["current"] == 2
    print(
        "PASS 5h 100 / weekly 14, weekly eligibility 4 vs 3.9, preload 2, switch 1, signal loss and late reserve drop"
    )
    cache(1)
    cache(2, 89)
    opened.clear()
    assert setup()["current"] == 1 and ac.load(b) == {}
    assert not ac.supported(dict(cfg, api_base="http://127.0.0.1:8123"))
    cache(1, 10.1)
    assert ac.step(a)["warm"] is None
    cache(1, 10)
    assert ac.step(a)["warm"] == 3
    cache(1, 2.1)
    assert ac.step(a)["current"] == 1
    cache(1, 2)
    assert ac.step(a)["current"] == 3
    assert not opened
    cache(1, 10)
    setup()
    cache(1, None, "error")
    assert ac.step(a)["current"] == 3
    cache(1, 9)
    setup()
    cache(1, 9, age=25)
    assert ac.step(a)["current"] == 3
    cache(1, 90)
    setup()
    cache(1, None, "error")
    assert ac.step(a)["current"] == 1
    cache(1, 8, age=90)
    assert setup()["current"] == 1 and ac.load(a)["warm"] is None
    cache(1, 8)
    assert ac.step(a)["warm"] == 3
    cache(1, None, "error")
    assert ac.step(a)["current"] == 3
    cache(1, 77)
    setup()
    setup(b)
    opened.clear()
    cache(1, 10)
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(ac.step, [a, b] * 10))
    assert not opened
    cache(1, 2)
    assert ac.step(a)["current"] == 3 and ac.step(b)["current"] == 3
    print(
        "PASS 10 preloads once, 2.1 stays, 2 switches, low + error/stale, parallel independent chats share a slot"
    )
    cache(1, 80)
    cache(2, 60)

    def fake_agent(chat, i):
        d = make(i)
        ag = Agent(d)
        ag.log_to_stderr = False
        ag.start()
        ac.attach(ag, chat)
        ag.items = [
            {"type": "message", "role": "user", "content": "hello"},
            {"type": "reasoning", "encrypted_content": "bound-to-A"},
            {
                "type": "function_call",
                "call_id": "tool1",
                "name": "bash",
                "arguments": "{}",
            },
            {
                "type": "function_call_output",
                "call_id": "tool1",
                "output": "finished once",
            },
        ]
        return ag

    # Studio settings share the same on-disk source, locking and version as
    # the live chat. These rows are synthetic; the meter must never infer.
    def studio_contract():
        import auto_settings as pref
        marker=home/".local/share/fh-agents/.fh-menu-mode"
        marker.parent.mkdir(parents=True,exist_ok=True); marker.write_text("Shared")
        before={p:p.read_bytes() if p.is_file() else None for n in range(1,5) for p in
                (ac.slot_home(n)/'limits-cache.json',ac.slot_home(n)/'codex/auth.json')}
        for n in range(1,5): cache(n,80)
        def get(): return pref.cli(["get"],{})
        def update(**fields): return pref.cli(["set"],{**get(),**fields})
        def rejected(fn):
            try: fn()
            except ValueError: return
            raise AssertionError("unsafe/stale mutation accepted")
        first=get()
        assert first['interval']==5 and first['all_profiles'] and not first['enabled']
        assert all(r['selected'] for r in first['rows'])
        inactive=make(0x1a0); active=make(0x1a1); future=make(0x1a2)
        setup(inactive,(),"off")
        cache(4,None,'pending')
        order=[checked(n) for n in range(1,5)]
        policy=update(enabled=True,order=order)
        assert [e['n'] for e in policy['order']]==[1,2,3,4]
        rejected(lambda: pref.cli(['set'],dict(first,enabled=True,order=order)))
        astate=ac.options(active,cfg,{'action':'get'})
        assert astate['source']=='global' and astate['mode']=='auto' and astate['current']==1
        records={r['id']:r for r in pref.cli(['chats'],{})['chats']}
        assert records[active.name]['version']==astate['version']
        assert records[inactive.name]['source']=='chat' and records[inactive.name]['mode']=='off'
        assert ac.load(future,eligible=True)['policy_version']==policy['version']
        unavailable=next(r for r in policy['rows'] if r['n']==4)
        assert unavailable['selected'] and unavailable['available'] and not unavailable['ready']
        cache(4,None,'denied')
        temporary=next(r for r in get()['rows'] if r['n']==4)
        assert temporary['selected'] and temporary['available'] and temporary['blocked'] and not temporary['ready']
        cache(4,None,'pending')
        assert ac.profile(4) and not ac.pickable(ac.profile(4),ac.load(active)['order'][-1])
        local=pref.cli(['chat-set',active.name],dict(mode='off',interval=5,priority='auto',order=order,version=astate['version']))
        update(interval=10)
        assert ac.options(active,cfg,{'action':'get'})['mode']=='off'
        assert ac.load(future)['interval']==10
        rejected(lambda: pref.cli(['chat-inherit',active.name],{'version':astate['version']}))
        restored=pref.cli(['chat-inherit',active.name],{'version':local['version']})
        assert restored['source']=='global' and restored['interval']==10
        st=ac.load(active); deadline=time.time()+300
        # When reserves are already fresh, quota switches directly without an extra scan.
        direct=ac.step(active,failed=st['current'],version=st['version'],deadline=deadline)
        assert not ac.waiting(direct) and direct['current'] in (2,3)
        assert direct['holds']['1']['until']==deadline
        # When no reserve is ready in cache, quota triggers an immediate scan.
        for n in (2,3,4): cache(n,None,'pending')
        st=ac.load(active)
        waiting=ac.step(active,failed=st['current'],version=st['version'],deadline=deadline)
        assert ac.waiting(waiting) and waiting['next_check']<=time.time()
        import helper_choice
        child_cfg=cfg.copy()
        with patch.object(helper_choice,'catalog',side_effect=AssertionError('catalog probe while waiting')):
            helper_choice.select(child_cfg,'named-model-for-test','xhigh',active)
        assert child_cfg['model']=='named-model-for-test' and child_cfg['reasoning_effort']=='xhigh'
        checked_slots=[]
        def fake_meter(n,key):
            checked_slots.append(n)
            if n!=4: cache(n,70)
        with patch.object(ac,'refresh',side_effect=fake_meter):
            ac._scan(active,waiting)
        assert sorted(checked_slots)==[3,4] and ac.load(active)['current']==3
        assert ac.load(active)['holds']['1']['until']==deadline
        # The Studio list and actual server chooser agree even when the
        # stored order is different. Manual order is intentionally untouched.
        cache(1,63,week=12); cache(2,100,week=1); cache(3,100,week=22); cache(4,48,week=80)
        badge=make(0x1e1)
        with patch.object(ac.settings,'read_defaults',return_value={'enabled':True}), \
                patch.object(ac,'profile',side_effect=AssertionError('No meter reads for badge')):
            assert ac.sidebar_auto(badge,cfg) and not ac.path(badge).exists()
            ac.atomic(ac.path(badge),{'mode':'off','source':'chat'})
            assert not ac.sidebar_auto(badge,cfg)
            ac.atomic(ac.path(badge),{'mode':'auto','source':'chat'})
            assert ac.sidebar_auto(badge,cfg) and not ac.sidebar_auto(badge,{**cfg,'gateway':'test'})
        print('PASS sidebar Auto: global, explicit opt out, chat override, no meter or state writes')
        ranked=get()['rows']
        for mode,expected in [('auto',3),('five_hour',3),('week',4)]:
            ordered=sorted(ranked,key=lambda r:r['ranks'][mode])
            assert ordered[0]['n']==expected and ordered[-1]['n']==2
            assert ac.next_reserve(dict(priority=mode,order=order),None)==expected
        assert ac.next_reserve(dict(priority='manual',order=order),None)==1
        # A stale Studio pane cannot silently overwrite a newer global draft.
        rejected(lambda:pref.cli(['chat-set',active.name],dict(mode='off',order=order,
                 version=ac.load(active)['version'],global_version='stale')))
        print('PASS Studio ranks match runtime; manual order and global revision guard')

        # Actual Studio / web contract: selected accounts with no Codex
        # link are distinct from an unusable login or a rejected API call.
        def unlinked_regression():
            from freehand import control
            marker=config/'config.env'
            original=marker.read_bytes()
            prior=pref._config().read_bytes()
            marker.write_text('FH_SLOT_COUNT=8\n')
            for n in (7,8):
                d=ac.slot_home(n); d.mkdir()
                ac.atomic(d/'auth.json',{'active':'test','accounts':{'test':dict(
                    subject=str(n),email=f'user{n}@example.com',refresh_token='dummy',
                    access_token=f'demo_{n}',expires_at=time.time()+90000)}})
            cache(3,86,week=1)
            queue=[checked(n) for n in (3,7,8)]
            snapshot=lambda:pref.cli(['snapshot'],{})
            def row(chat):return next(r for r in snapshot()['Chats'] if r['id']==chat.name)
            def web(chat):return ac.options(chat,cfg,{'action':'get'})
            def local(chat,interval):
                row0=row(chat)
                return pref.cli(['chat-set',chat.name],dict(mode='auto',order=queue,
                    version=row0['version'],global_version=row0['global_version'],interval=interval))
            scoped, inherited, parked, stopped, empty=(make(0xc00+n) for n in range(5))
            update(enabled=False,order=queue,interval=10,all_profiles=False)
            local(scoped,5)
            assert web(scoped)['source']=='chat' and web(scoped)['interval']==5
            sends=[]
            def intercept(*args,**kw):
                sends.append(1);raise AssertionError('Auto settings cannot start model calls')
            class IdleController(control.Controller):pass
            ac.install(IdleController)
            ac.atomic(stopped/'.state/workbench.json',{'outcome':'interrupted'})
            with patch.object(Agent,'_send_request',intercept), patch.object(ac,'refresh',return_value=None):
                for chat in (empty, stopped):
                    ctl=IdleController(chat,home);ctl.listeners.append(lambda ev:None)
                    if chat==stopped:
                        ctl.agent.items=[{'type':'message','role':'user','content':'Already stopped'}]
                        ctl.agent.journal('interrupt')
                        ctl.agent.save_transcript()
                    before=ctl.agent.items.copy()
                    for enabled in (False,True,False,True):
                        update(enabled=enabled,order=queue,interval=10,all_profiles=False)
                        ctl._fh_next_tick=0;ctl._journal_size()
                        assert ctl.state()['fh_auto']['mode']==('auto' if enabled else 'off')
                        assert ctl.agent.items==before and not ctl.busy and not ctl.worker
                        assert not ctl.queued and not ctl.waiting and not ctl.deferred and not sends
                    ctl.listeners.clear()
            assert web(scoped)['interval']==5 and web(scoped)['current']==7
            info=web(inherited)
            assert info['interval']==10 and info['source']=='global' and info['current']==7
            assert [r['n'] for r in info['rows'] if r['ready'] and r['selected']]==[7,8]
            assert all(r['ready'] for r in snapshot()['Global']['rows'] if r['n'] in (7,8))
            # Saving via the web overrides only that chat; Studio sees it.
            result=ac.options(inherited,cfg,dict(action='save',mode='auto',verified_only=True,
                order=[checked(3),checked(8)],primary=checked(7),expected_current=7,
                priority='manual',interval=5,version=info['version']))
            assert row(inherited)['interval']==5 and row(inherited)['source']=='chat'
            assert snapshot()['Global']['interval']==10
            ac.options(inherited,cfg,dict(action='inherit',version=result['version']))
            assert row(inherited)['source']=='global' and row(inherited)['interval']==10
            # Reproduce the old saved snapshot: no holds or attempts at all,
            # but a scheduled poll five minutes away. The next real request
            # must not wait, nor should reading the settings send anything.
            local(parked,5)
            with ac.edit(parked) as st:
                st.update(current=None,reason='waiting',waiting_since=time.time(),next_check=time.time()+299)
            assert web(parked)['current'] is None and not sends
            agent=fake_agent(parked,0xc0a);trace=[]
            def send(token,kind):
                trace.append(token)
                body=Responses().body(agent,True)['input']
                assert sum(r.get('call_id')=='tool1' for r in body)==2
                if token=='demo_7':
                    raise HTTPStatusError(429,'{"error":{"code":"usage_limit_reached"}}')
                assert token=='demo_8'
                return {'model':'server-snapshot','output':[]}
            agent._send_request=send
            with patch.object(ac,'schedule_scan',side_effect=AssertionError('No extra scan when reserve #8 is ready')), \
                    patch.object(ac,'refresh',side_effect=AssertionError('No extra meter probes when #8 is ready')):
                agent.call_model()
            assert trace==['demo_7','demo_8'] and row(parked)['paused_slots']==[7]
            assert web(parked)['current']==8 and web(scoped)['current']==7
            with patch.object(ac,'refresh',side_effect=AssertionError('No probes on unlinked slots')):
                only=make(0xc0b)
                update(order=queue[1:],interval=5,enabled=True)
                assert web(only)['current']==7 and not ac.waiting(ac.load(only))
                single=make(0xc0c);local(single,0)
                assert web(single)['current']==7 and web(single)['interval']==0
            # Restore the complete fixture, including the slot discovery high-water mark.
            pref._config().write_bytes(prior)
            marker.write_bytes(original)
            for n in (7,8):shutil.rmtree(ac.slot_home(n))
            print('PASS Studio + web own/global, 3 low -> 7 no meter -> 8, parked first turn, no idle auto sends')
        unlinked_regression()
        for n in (1,2,3,4):cache(n,80)
        def delayed_recovery():
            import subprocess
            import copy
            clock=[time.time()]
            slow=make(0x1d0)
            with patch.object(time,'time',side_effect=lambda:clock[0]):
                for n in (1,2):cache(n,None,'pending')
                st=ac.load(slow,eligible=True)
                pref.cli(['chat-set',slow.name],dict(mode='auto',interval=5,priority='auto',
                         order=order[:2],version=st['version']))
                assert ac.waiting(ac.load(slow))
                ag=fake_agent(slow,0x1d1)
                ag.items[0]['content']=[{'type':'input_text','text':'hello'},
                                        {'type':'input_image','image_url':'data:image/png;base64,AA=='}]
                orig=copy.deepcopy(ag.items)
                attempts=[]; rounds=[]; scans=[]
                def send(token,kind):
                    # No inference until fresh quota. Only the ephemeral resume note
                    # may be added, never duplicated tools/messages or attachments.
                    attempts.append(token)
                    body=Responses().body(ag,True)['input']
                    assert body[:-1]==[orig[0],*orig[2:]],body
                    assert str(body).count(ac.RESUME_NOTE)==1
                    return {'model':'server-snapshot','output':[]}
                def probe(n,key):
                    scans.append(n)
                    if len(rounds)==1:
                        clock[0]+=23
                        raise subprocess.TimeoutExpired(['meter'],23)
                    if len(rounds)==2:
                        cache(n,None,'error');return
                    if n==1:
                        cache(n,None,'pending');return
                    cache(n,100,week=23)
                def scan(chat,snap):
                    assert not attempts and len(rounds)<4
                    rounds.append(snap['next_check'])
                    clock[0]=max(clock[0],snap['next_check'])+1
                    ac._scan(chat,snap)
                ag._sleep=lambda *_:None;ag._send_request=send
                with patch.object(ac,'schedule_scan',scan),patch.object(ac,'refresh',probe):
                    ag.call_model()
                assert attempts==['demo_2'] and scans==[1,2]*3, (attempts,scans)
                assert rounds[1]-rounds[0]>=300 and rounds[2]-rounds[1]>=300
                assert ag.items==[orig[0],*orig[2:]] and not ag._fh_waiting
                # If only the first sample succeeded, but the second lookup
                # was slow enough to expire it, revalidate the first once.
                for n in (1,2):cache(n,None,'pending')
                st=ac.step(slow)
                assert ac.waiting(st)
                def delayed(n,key):
                    scans.append(n)
                    if n==1:cache(n,91,week=50)
                    else:
                        clock[0]+=65
                        raise subprocess.TimeoutExpired(['meter'],65)
                clock[0]+=1
                with patch.object(ac,'refresh',delayed):ac._scan(slow,st)
                assert scans[-3:]==[1,2,1] and ac.load(slow)['current']==1
                # Expiration between the scheduler and the very last preflight
                # must re-enter the waiting loop, not end the live turn.
                ag=fake_agent(slow,0x1d2);ag._sleep=lambda *_:None
                ag._send_request=lambda token,kind: attempts.append(token) or {'model':'server-snapshot','output':[]}
                real_step=ac.step; ticks=[]
                def race(*args,**kw):
                    result=real_step(*args,**kw)
                    if not ticks:clock[0]+=65
                    ticks.append(1)
                    return result
                def synced(chat,snap):
                    assert len(attempts)==1
                    clock[0]=max(clock[0],snap['next_check'])+1
                    ac._scan(chat,snap)
                with patch.object(ac,'step',race),patch.object(ac,'schedule_scan',synced),patch.object(ac,'refresh',probe):
                    ag.call_model()
                assert attempts==['demo_2','demo_2'] and len(ticks)>=3
                # No waiting policy: do not infer and do not silently start a loop.
                cache(1,None,'pending');cache(2,None,'error')
                pref.cli(['chat-set',slow.name],dict(mode='auto',interval=0,priority='auto',
                         order=order[:2],version=ac.load(slow)['version']))
                assert not ac.waiting(ac.load(slow)) and not ac.load(slow)['current']
                try:ag.call_model()
                except ModelError:pass
                else:raise AssertionError('one pass with no live readings dispatched')
                assert len(attempts)==2
        delayed_recovery()
        for n in range(1,5):cache(n,80)
        print('PASS timeout, absent meters, failed poll, recovery, expired batch and preflight; exact chat, attachment and completed tool pair; one pass')
        update(priority='week')
        assert ac.load(active)['holds']['1']['until']==deadline
        # Quick Off preserves the precise effective preferences and official
        # quota holds for inherited and local policies. Re-enable is not a
        # meter reset or permission to retry the rejected identity.
        for source in ("global","chat"):
            turn=make(0x1b0 if source=="global" else 0x1b1)
            live=ac.load(turn,eligible=True)
            if source=="chat":
                chosen=order[1:]
                saved=pref.cli(["chat-set",turn.name],dict(mode="auto",interval=5,priority="manual",order=chosen,version=live["version"]))
                live=ac.load(turn)
            blocked=live["current"]; cutoff=time.time()+1800
            hold=ac.step(turn,failed=blocked,version=live["version"],deadline=cutoff)
            shown=ac.options(turn,cfg,dict(action="get"))
            off=ac.options(turn,cfg,dict(action="save",mode="off",version=shown["version"]))
            parked=ac.load(turn)
            assert parked["source"]=="chat" and off["mode"]=="off"
            assert parked["order"]==hold["order"] and off["interval"]==hold["interval"] and off["priority"]==hold["priority"]
            assert off["primary"]==hold["order"][0]["n"]
            blocked_key=next(e["key"] for e in hold["order"] if e["n"]==blocked)
            assert parked["retained_holds"][blocked_key]["until"]==cutoff
            on=ac.options(turn,cfg,dict(action="save",mode="auto",order=parked["order"],
                     priority=off["priority"],interval=off["interval"],version=off["version"],verified_only=True))
            assert on["mode"]=="auto" and ac.load(turn)["holds"][str(blocked)]["until"]==cutoff
            assert on["current"]!=blocked
            if on["current"]:
                assert ac._pause_service(turn,ac.load(turn),ModelError(403,"temporary"),0)
                saved_pause=ac.load(turn)["service_pause"]
                paused_off=ac.options(turn,cfg,dict(action="save",mode="off",version=on["version"]))
                assert ac.load(turn)["service_pause"]==saved_pause
                resumed=ac.options(turn,cfg,dict(action="save",mode="auto",interval=off["interval"],
                     order=parked["order"],priority=off["priority"],version=paused_off["version"],verified_only=True))
                assert resumed["service_pause"]==saved_pause and resumed["current"]==saved_pause["slot"]
        # One-pass still retains confirmed quota evidence across a quick
        # Off/on; never starts a scan. The exact web shape deliberately
        # supplies no config fields when turning Off.
        prior_global=get()
        for source in ("global","chat"):
            trial=make(0x1b2 if source=="global" else 0x1b3)
            single=order[:2]
            cache(1,80); cache(2,0)
            if source=="global": update(interval=0,order=single)
            state=ac.load(trial,eligible=True)
            if source=="chat":
                pref.cli(["chat-set",trial.name],dict(mode="auto",interval=0,
                        priority="manual",order=single,version=state["version"]))
                state=ac.load(trial)
            cutoff=time.time()+300
            stopped=ac.step(trial,failed=1,version=state["version"],deadline=cutoff)
            assert stopped["current"] is None and not ac.waiting(stopped)
            assert stopped["holds"]["1"]["until"]==cutoff
            off=ac.options(trial,cfg,dict(action="save",mode="off",version=stopped["version"]))
            row=next(r for r in ac.options(trial,cfg,dict(action="get"))["rows"] if r["n"]==1)
            assert row["selected"] and row["spent"] and not row["ready"] and row["hold_until"]==cutoff
            with patch.object(ac,"schedule_scan",side_effect=AssertionError("one pass scheduled refresh")):
                on=ac.options(trial,cfg,dict(action="save",mode="auto",interval=0,priority=off["priority"],
                     version=off["version"],primary=single[0],expected_current=None,order=single[1:],verified_only=True))
            # A finite pass cannot enter background waiting after a
            # confirmed rejection, even after explicit toggling.
            assert on["current"] is None and not ac.waiting(ac.load(trial))
            assert ac.load(trial)["holds"]["1"]["until"]==cutoff
            with patch.object(time,"time",return_value=cutoff+1):
                cache(1,80)
                off=ac.options(trial,cfg,dict(action="save",mode="off",version=on["version"]))
                fresh=ac.options(trial,cfg,dict(action="save",mode="auto",interval=0,
                         priority=off["priority"],version=off["version"],order=single,verified_only=True))
                assert fresh["current"]==1 and not ac.load(trial)["holds"]
                # A new denial with no date cannot be cleared by merely
                # turning Auto off and on, nor by an unchanged fresh meter.
                denied=ac.step(trial,failed=1,version=fresh["version"])
            with patch.object(time,"time",return_value=cutoff+10):
                cache(1,80)
                off=ac.options(trial,cfg,dict(action="save",mode="off",version=denied["version"]))
                blocked=ac.options(trial,cfg,dict(action="save",mode="auto",interval=0,
                         priority=off["priority"],version=off["version"],order=single,verified_only=True))
                assert blocked["current"] is None and not ac.waiting(ac.load(trial))
            cache(1,80); cache(2,80)
        update(interval=prior_global["interval"],priority=prior_global["priority"],order=prior_global["order"])
        # Changing global policy doesn't authorize a swapped identity,
        # revive an account without a meter, or touch old explicit off.
        with patch.object(ac,'identity',return_value=('0'*64,'')):
            assert not ac.pickable(ac.profile(2),ac.load(active)['order'][1])
            rejected(lambda:update(order=[{'n':2,'key':'a'*64}]))
        toggle_chat=make(0x2fc)
        cache(1,80);cache(2,80)
        pair=[{'n':n,'key':ac.identity(n)[0]} for n in (2,1)]
        with ac.edit(toggle_chat) as routing:
            ac.apply_policy(routing,dict(enabled=True,interval=0,priority='manual',order=pair),2,'chat')
            assert routing['current']==2
        marker_off=ac.slot_home(2)/'.fh-disabled';marker_off.touch()
        try:
            row=next(r for r in get()['rows'] if r['n']==2)
            assert row['selected'] and row['blocked'] and not row['available']
            assert ac.profile(2)['blocked']
            assert ac.step(toggle_chat)['current']==1
            assert update(priority='auto')['order'][1]['key']==order[1]['key']
        finally: marker_off.unlink()
        cache(2,80)
        assert ac.pickable(ac.profile(2),pair[0]) and ac.step(toggle_chat)['current']==1
        print('PASS disabled active slot skipped, restored slot eligible without interrupting selected profile')
        # Same shared directory may be opened with an incompatible slot-local
        # provider. Its configured inherited/local preference is not active.
        unsupported=dict(cfg,gateway='https://example.invalid')
        for local_or_global in (active,inactive):
            if local_or_global==inactive:
                existing=ac.load(inactive)
                pref.cli(['chat-set',inactive.name],dict(version=existing['version'],mode='auto',interval=5,priority='manual',order=order))
            saved=ac.path(local_or_global).read_bytes()
            with patch.object(ac,'step',side_effect=AssertionError('unsupported dispatch entered Auto')):
                result=ac.options(local_or_global,unsupported,{'action':'get'})
                assert not result['supported'] and result['mode']=='off'
                class Native:
                    def __init__(self): self.cfg=unsupported; self.meta={}
                    def call_model(self): return 'native'
                    def credentials(self,*_): return None
                    def _on_stream(self,*_): pass
                    def _check_cancel(self): pass
                ag=Native(); ac.attach(ag,local_or_global); assert ag.call_model()=='native'
            assert ac.path(local_or_global).read_bytes()==saved
        # Dynamic all mode: first identity in a genuinely new slot is included,
        # a later login replacing that identity is never silently admitted.
        d=ac.slot_home(5); d.mkdir()
        (config/'config.env').write_text('FH_SLOT_COUNT=5\n')
        pending=get()
        assert all(e['n']!=5 for e in pending['order'])
        login={'active':'test','accounts':{'test':{'subject':'new-5','email':'user5@example.com','refresh_token':'dummy'}}}
        ac.atomic(d/'auth.json',login); captured=get()
        key5=next(e['key'] for e in captured['order'] if e['n']==5)
        assert key5==ac.identity(5)[0]
        login['accounts']['test']['subject']='different-5'; ac.atomic(d/'auth.json',login)
        again=get()
        assert next(e['key'] for e in again['order'] if e['n']==5)==key5!=ac.identity(5)[0]
        assert next(r['blocked'] for r in again['rows'] if r['n']==5)
        (config/'config.env').write_text('FH_SLOT_COUNT=4\n')
        nativechat=make(0x1a3); ac.load(nativechat,eligible=True); setup(nativechat,(),'off')
        native_agent=fake_agent(nativechat,0x1a4)
        native_agent._send_request=lambda *_: (_ for _ in ()).throw(AssertionError("disabled model dispatch"))
        disabled=ac.slot_home(1)/'.fh-disabled';disabled.touch()
        try:
            try: native_agent.call_model()
            except ModelError: pass
            else: raise AssertionError('disabled native slot dispatched')
        finally: disabled.unlink()
        for r in (root/'invalid',home/'private-chat'): rejected(lambda r=r: pref.chat_dir(str(r)))
        marker.write_text('Agents');rejected(get);marker.write_text('Shared')
        pref._config().unlink()
        for p,content in before.items():
            if content is None: p.unlink(missing_ok=True)
            else: p.write_bytes(content)
    studio_contract()
    print("PASS global and local auto inheritance, identity cohort, stale versions, official quota deadlines, all-profile metadata pass, disabled native dispatch, private isolation")
    setup(a, (3, 4))
    opened.clear()
    agents = [fake_agent(a, i) for i in range(3, 8)]
    traces = {ag: [] for ag in agents}
    barrier = threading.Barrier(len(agents))

    def invoke(ag, token, kind):
        assert kind == "chatgpt"
        body = Responses().body(ag, True)
        assert body["model"] == cfg["model"] and body["reasoning"] == {
            "effort": "xhigh"
        }
        original = body["input"]
        if token == "demo_4":
            assert ac.RESUME_NOTE in str(original[-1])
            original = original[:-1]
        assert original[-1]["output"] == "finished once" and len(original) == 3
        traces[ag].append(token)
        if token == "demo_3":
            barrier.wait(timeout=5)
            raise HTTPStatusError(
                429, '{"error":{"code":"usage_limit_reached"}}'
            )
        return {"model": "server-snapshot", "output": []}

    for ag in agents:
        ag._send_request = lambda token, kind, a=ag: invoke(a, token, kind)
    with ThreadPoolExecutor(5) as pool:
        replies = list(pool.map(lambda a: a.call_model(), agents))
    assert all(r["model"] == "server-snapshot" for r in replies)
    assert not opened and all(t == ["demo_3", "demo_4"] for t in traces.values())
    assert ac.load(a)["current"] == 4 and ac.load(b)["current"] == 3
    assert "demo_" not in ac.path(a).read_text()
    import helper_choice

    with patch.object(
        ac.auth, "list_models", return_value=[{"slug": "gpt-test"}]
    ) as catalog:
        assert helper_choice.catalog(cfg, a, source=True) == (["gpt-test"], 4)
        catalog.assert_called_once_with("demo_4")
    print(
        "PASS model catalog follows the selected API profile, not the browser profile"
    )
    print(
        "PASS five simultaneous Freehand calls: unknown -> explicit usage quota -> same next account; same tool pairs and model"
    )
    ag = agents[0]
    setup(a, (4, 2))
    for code, http, partial in [
        ("content_policy_violation", 403, False),
        ("safety_violation", 403, False),
        ("usage_limit_reached", 429, True),
    ]:
        called = []

        def reject(token, kind):
            called.append(token)
            if partial:
                ag._on_stream(
                    "response.output_item.added", {"item": {"type": "function_call"}}
                )
                ag._on_stream(
                    "response.function_call_arguments.delta", {"delta": "unfinished"}
                )
            raise HTTPStatusError(http, json.dumps({"error": {"code": code}}))

        ag._send_request = reject
        try:
            ag.call_model()
        except ModelError:
            pass
        else:
            raise AssertionError("must not treat as success")
        assert called == ["demo_4"]
        if partial:
            assert ac.load(a)["current"] == 2 and 4 in ac.load(a)["spent"]
            setup(a, (4, 2))
        else:
            assert ac.load(a)["current"] == 4
    # Account-level 403 and generic 429 without output rotate from #4 to #2 cleanly.
    for code, http in [("access_denied", 403), ("other", 429)]:
        setup(a, (4, 2))
        called = []
        def rotate_next(token, kind, code=code, http=http):
            called.append(token)
            if len(called) == 1:
                raise HTTPStatusError(http, json.dumps({"error": {"code": code}}))
            return {"model": "rotated"}
        ag._send_request = rotate_next
        assert ag.call_model()["model"] == "rotated"
        assert called == ["demo_4", "demo_2"] and ac.load(a)["current"] == 2
    setup(a, (4, 2))
    # An active request continues, but the next call (including the worker) uses the new profile.
    in_flight = threading.Event()
    release = threading.Event()
    calls = []

    def waiting(token, kind):
        calls.append(token)
        in_flight.set()
        assert release.wait(5)
        return {"model": "unchanged"}

    ag._send_request = waiting
    with ThreadPoolExecutor(1) as pool:
        future = pool.submit(ag.call_model)
        assert in_flight.wait(3)
        setup(a, (1, 2))
        release.set()
        assert future.result()["model"] == "unchanged"
    ag.call_model()
    assert calls == ["demo_4", "demo_1"]
    print(
        "PASS live switch keeps in-flight response; 403, generic 429 and ambiguous tool events are never replayed"
    )
    setup(a, (3, 4))
    calls.clear()

    def spent(token, kind):
        calls.append(token)
        raise HTTPStatusError(429, '{"error":{"code":"usage_limit_reached"}}')

    ag._send_request = spent
    for _ in range(2):
        try:
            ag.call_model()
        except ModelError:
            pass
        else:
            raise AssertionError("retry after exhaustion")
    assert calls == ["demo_3", "demo_4"] and not ac.load(a)["current"]
    # Public text cut off by a quota boundary becomes an assistant fragment.
    # It survives reload; the one-off instruction is not a permanent user turn.
    interrupted = make(26)
    setup(interrupted, (1, 2))
    worker = fake_agent(interrupted, 27)
    worker.items[0]["content"] = [
        {"type": "input_text", "text": "job"},
        {"type": "input_image", "image_url": "data:image/png;base64,QQ=="},
    ]
    worker.save_transcript()
    worker.save_meta()
    parts = []

    def restart_text(token, kind):
        parts.append(token)
        if token == "demo_1":
            worker._on_stream("response.created", {})
            worker._on_stream(
                "response.output_item.added",
                {"item": {"type": "message", "role": "assistant"}},
            )
            worker._on_stream("response.output_text.delta", {"delta": "Часть "})
            worker._on_stream("response.output_text.delta", {"delta": "ответа"})
            raise HTTPStatusError(429, '{"error":{"code":"usage_limit_reached"}}')
        body = Responses().body(worker, True)["input"]
        assert (
            body[-2]["role"] == "assistant"
            and body[-2]["content"][0]["text"] == "Часть ответа"
        )
        assert "input_image" in str(body) and ac.RESUME_NOTE in str(body[-1])
        assert (
            body[-3]["output"] == "finished once"
            and str(body).count("finished once") == 1
        )
        return {"model": "server", "output": []}

    worker._send_request = restart_text
    assert worker.call_model()["model"] == "server" and parts == ["demo_1", "demo_2"]
    copy = worker.state_dir / "fh-handoff.json"
    content = copy.read_bytes()
    assert "Часть ответа" in content.decode() and ac.RESUME_NOTE not in content.decode()
    assert (copy.stat().st_mode & 0o077) == 0
    failed = Agent(worker.h)
    failed.log_to_stderr = False
    assert failed.start()
    assert failed.items == json.loads(content)["items"]
    assert sum("Часть ответа" in str(x) for x in failed.items) == 1
    with patch("os.replace", side_effect=OSError("full")):
        try:
            ac.checkpoint(worker)
        except ModelError:
            pass
        else:
            raise AssertionError("missing error on disk full")
    assert copy.read_bytes() == content and not list(copy.parent.glob(".fh-handoff-*"))
    print(
        "PASS: assistant fragment, attachment and completed tools restored exactly once; failed write preserves checkpoint"
    )
    # Synthetic time, independent agents and a mocked meter: no real tokens,
    # browser, waits for service resets, or model probes.
    from freehand.runtime.agent import Cancelled

    def loop(chat, minutes=5, order=(1, 2)):
        return ac.options(
            chat,
            cfg,
            dict(
                action="save",
                mode="auto",
                interval=minutes,
                priority="manual",
                version=ac.load(chat).get("version"),
                order=[dict(checked(n), unknown=n in (3, 4)) for n in order],
            ),
        )

    # Use real Agent.call_model with fake transport. Only the test clock advances.
    from freehand.runtime.agent import Cancelled

    def rotate_error_case(i, status, delay=None, interval=5):
        c = make(i)
        loop(c, interval, (3, 4))
        a = fake_agent(c, i + 1)
        a.cfg["stream_max_retries"] = 0
        a.save_transcript()
        moment = [time.time()]
        start = moment[0]
        sent = []

        def dispatch(token, kind):
            sent.append(token)
            if len(sent) == 1:
                assert token == "demo_3" and a.items[-1]["output"] == "finished once"
                raise HTTPStatusError(
                    status,
                    '{"error":{"message":"temporary failure"}}',
                    delay,
                )
            assert token == "demo_4"
            return {"model": "test"}

        a._send_request = dispatch
        with (
            patch.object(time, "time", lambda: moment[0]),
            patch.object(ac, "checkpoint", wraps=ac.checkpoint) as check,
        ):
            assert a.call_model()["model"] == "test"
            assert check.call_count == 1
        st = ac.load(c)
        assert (
            sent == ["demo_3", "demo_4"]
            and not getattr(a, "_fh_waiting", False)
            and "service_pause" not in st
            and st["current"] == 4
            and st["holds"]["3"]["reason"] == "temporary"
            and st["holds"]["3"]["until"] >= start + max(interval * 60, delay or 0) - 1
            and a._send_request is dispatch
        )

    for idx, (status, delay, interval) in enumerate(
        [(403, None, 10), (403, 720, 5), (429, None, 10), (429, 900, 5), (503, 765, 5), (500, None, 5), (302, None, 5)]
    ):
        rotate_error_case(180 + idx * 2, status, delay, interval)
    print(
        "PASS per-account 403/429/500/503/302 rotate immediately to next account with cooldown hold and Retry-After"
    )

    # Exercise the actual transport-to-ModelError conversion after the native
    # retry budget, not just synthetic messages passed to the classifier.
    import socket
    import urllib.error
    from freehand.runtime.agent import StreamInterrupted, StreamFailure

    def reconnect_case(i, failure, seconds=300, *, partial=False, enabled=True):
        c=make(i)
        loop(c, 5 if enabled else 0, (3, 4))
        a=fake_agent(c, i+1)
        a.cfg.update(stream_max_retries=0,unbounded_connection_retries=False)
        a.save_transcript()
        moment=[time.time()]
        start=moment[0]
        sent=[]
        def dispatch(token, kind):
            sent.append((token,round(moment[0]-start)))
            assert len(sent)<=2 and a.items[-1]['output']=='finished once'
            if len(sent)==1:
                if partial:
                    a._on_stream('response.output_text.delta',{'delta':'already received'})
                raise failure
            return {'model':'ok'}
        def wait(t):
            st=ac.load(c)
            assert a._fh_waiting and not st['spent'] and st['service_pause']['slot']==3
            assert moment[0] < st['service_pause']['until']
            moment[0]=st['service_pause']['until']
        a._send_request=dispatch
        a._sleep=wait
        with patch.object(time,'time',lambda:moment[0]), patch.object(ac,'schedule_scan',side_effect=AssertionError('not quota')):
            if not enabled or partial:
                try:a.call_model()
                except ModelError:pass
                else:raise AssertionError('unsafe replay or incorrect one-pass retry')
                assert sent==[('demo_3',0)]
            else:
                assert a.call_model()['model']=='ok'
                assert sent==[('demo_3',0),('demo_3',seconds)],sent
            assert not getattr(a,'_fh_waiting',False) and not ac.load(c).get('service_pause')
    from freehand.runtime.agent import USAGE_LIMIT_CODE, NON_RETRYABLE_CODES
    plan_body=json.dumps({'type':'error','error':{'code':USAGE_LIMIT_CODE,'type':'invalid_request_error'}})
    for idx, (exc, min_wait) in enumerate((
        (StreamFailure(USAGE_LIMIT_CODE,plan_body,720), 700),
        (StreamFailure(USAGE_LIMIT_CODE,'',720), 700),
        (StreamFailure('usage_limit_reached',''), 0),
        (HTTPStatusError(429,plan_body), 290),
        (HTTPStatusError(403,plan_body), 290),
        (StreamFailure('server_error','{"error":{"code":"server_error"}}',471), 460),
        (StreamFailure('policy_capacity_unavailable',''), 290),
        (StreamFailure('permission_error','{"error":{"code":"permission_error"}}'), 290),
        (HTTPStatusError(408,'timeout',480), 470),
    )):
        plan_chat=make(0xefa0+idx*2)
        loop(plan_chat,5,(3,4))
        plan_agent=fake_agent(plan_chat,0xefa1+idx*2)
        plan_agent.cfg.update(stream_max_retries=0,unbounded_connection_retries=False)
        plan_agent.save_transcript()
        sent=[]
        t0=time.time()
        def dispatch_plan(token,kind,exc=exc):
            sent.append(token)
            if len(sent)==1:
                raise exc
            return {'model':'ok'}
        plan_agent._send_request=dispatch_plan
        assert plan_agent.call_model()['model']=='ok'
        assert sent==['demo_3','demo_4'],(idx,sent)
        plan_state=ac.load(plan_chat)
        assert not plan_state.get('service_pause') and plan_state['current']==4 and '3' in plan_state.get('holds',{})
        if min_wait:
            assert plan_state['holds']['3'].get('until',0) >= t0 + min_wait, (idx, plan_state['holds']['3'])
    # Verify 100% of Freehand NON_RETRYABLE_CODES are classified (no silent fallthrough).
    assert not (NON_RETRYABLE_CODES - ac.QUOTA - ac.ACCOUNT_ERROR_CODES - {
        "policy_violation","safety_violation","content_policy_violation","invalid_request_error",
        "context_length_exceeded","model_not_found","subscription_sharing_unsupported_capability",
        "subscription_sharing_route_not_supported",
    })
    # Verify real Agent.call_model() AuthError -> ModelError(0, 'token refresh failed') rotates cleanly.
    auth_chat=make(0xefc0)
    loop(auth_chat,5,(3,4))
    auth_agent=fake_agent(auth_chat,0xefc1)
    auth_agent.cfg.update(stream_max_retries=0,unbounded_connection_retries=False)
    auth_seen=[]
    orig_access=ac.auth.Store.access_token
    def flaky_access(store_self, force_refresh=False):
        if store_self.root.name.endswith('-3'):
            raise ac.auth.AuthError('token refresh failed (HTTP 500, server_error)')
        return orig_access(store_self, force_refresh)
    def ok_send(token,kind):
        auth_seen.append(token)
        return {'model':'ok'}
    auth_agent._send_request=ok_send
    with patch.object(ac.auth.Store,'access_token',flaky_access):
        assert auth_agent.call_model()['model']=='ok'
    assert auth_seen==['demo_4'] and ac.load(auth_chat)['current']==4
    # Verify 100% 5h / 80% week with reset==0 unlocks after interval instead of permanent deadlock.
    p100 = dict(ac.profile(1), checked=2000, signal=True, linked=True, blocked=False, stale=False,
                five_hour=100.0, week=80.0, resets={"five_hour":0,"week":0})
    h100 = {"reason":"quota","since":1000,"quota":{"five_hour":100.0,"week":80.0},"reset":{"five_hour":0,"week":0}}
    with patch.object(time,'time',return_value=1305):
        assert ac._ready_after_reset(p100, dict(checked(1), verified_only=True), {"waiting_since":1000,"interval":5,"holds":{"1":h100},"spent":[1]})
    assert not ac._paused({'service_pause':{'slot':3,'plan_limit':True,'until':time.time()+3600}})
    reconnect_case(0xeee0,StreamInterrupted())
    reconnect_case(0xeee2,urllib.error.URLError(socket.gaierror(-3,'temporary DNS failure')))
    reconnect_case(0xeee4,urllib.error.URLError(ConnectionRefusedError()))
    reconnect_case(0xeeea,StreamInterrupted(),partial=True)
    reconnect_case(0xeeec,StreamInterrupted(),enabled=False)
    print('PASS transport: global stream/DNS/refusal pause safely; per-account plan/server/capacity/408 rotate')

    # Prompt/policy refusals, partial output, in-flight tools, Stop, and Auto-off must NOT rotate.
    for i, denial in enumerate(
        (
            "content_policy_violation",
            "policy_violation",
            "safety_violation",
            "context_length_exceeded",
            "partial",
            "tool",
            "stop",
            "off",
        )
    ):
        c = make(200 + i * 2)
        loop(c, 5, (3, 4))
        runner = fake_agent(c, 201 + i * 2)
        runner.cfg.update(stream_max_retries=0, unbounded_connection_retries=False)
        seen_tokens = []

        def refused(token, kind):
            seen_tokens.append(token)
            if denial == "partial":
                runner._on_stream(
                    "response.output_text.delta", {"delta": "partial reply"}
                )
            if denial == "tool":
                runner._on_stream(
                    "response.function_call_arguments.delta", {"delta": "unfinished"}
                )
            if denial in ("stop", "off"):
                raise StreamInterrupted()
            raise HTTPStatusError(403, json.dumps({"error": {"code": denial}}))

        def interrupt(t):
            assert denial in ("stop", "off") and runner._fh_waiting
            if denial == "stop":
                runner.cancel()
            else:
                setup(c, (), mode="off")

        runner._send_request = refused
        runner._sleep = interrupt
        try:
            runner.call_model()
        except Cancelled:
            assert denial == "stop"
        except ModelError:
            assert denial != "stop"
        else:
            raise AssertionError("unsafe replay")
        assert seen_tokens == ["demo_3"] and not getattr(runner, "_fh_waiting", False)
        if denial == "off":
            assert ac.load(c)["mode"]=="off" and ac.load(c)["service_pause"]["slot"]==3
        elif denial != "stop":
            assert "service_pause" not in ac.load(c)

    # Account-level access/subscription errors skip the broken account and rotate immediately.
    for i, acc_err in enumerate(
        (
            "access_denied",
            "account_deactivated",
            "subscription_expired",
            "chatpass_v2_scope_not_authorized",
            "subscription_sharing_user_not_eligible",
            "insufficient_quota",
        )
    ):
        c = make(220 + i * 2)
        loop(c, 5, (3, 4))
        runner = fake_agent(c, 221 + i * 2)
        seen_tokens = []
        status = {
            "chatpass_v2_scope_not_authorized": 401,
            "subscription_sharing_user_not_eligible": 502,
            "insufficient_quota": 429,
        }.get(acc_err, 403)

        def acct_failed(token, kind, st_code=status, code=acc_err):
            seen_tokens.append(token)
            if len(seen_tokens) == 1:
                raise HTTPStatusError(st_code, json.dumps({"error": {"code": code}}))
            return {"model": "ok"}

        runner._send_request = acct_failed
        assert runner.call_model()["model"] == "ok"
        assert seen_tokens == ["demo_3", "demo_4"], (acc_err, seen_tokens)
        assert ac.load(c)["holds"]["3"]["reason"] == "unavailable"
    print(
        "PASS prompt/policy/partial/tool/Stop/Auto-off stay guarded; account errors rotate with hold"
    )

    # No extra wake-ups on either side of the deadline: one real request
    # can enter the transport, while all peers wait behind the trial lock.
    concurrent = make(240)
    loop(concurrent, 10, (3, 4))
    start = time.time()
    clock = [start]
    assert ac._pause_service(
        concurrent, ac.load(concurrent), ModelError(0, "the connection was cut before the reply was finished"), 0
    )
    clock[0] = ac.load(concurrent)["service_pause"]["until"] - 1
    peers = [fake_agent(concurrent, n) for n in (241, 242, 243)]
    ready = threading.Barrier(4, timeout=5)
    probing, release = threading.Event(), threading.Event()
    calls_seen = []

    def peer_wait(peer, t):
        if not hasattr(peer, "saw_wait"):
            peer.saw_wait = True
            ready.wait()
        time.sleep(0.01)

    def after_pause(token, kind):
        assert token == "demo_3"
        calls_seen.append(token)
        probing.set()
        assert release.wait(5)
        return {"model": "test"}

    for peer in peers:
        peer._sleep = lambda t, peer=peer: peer_wait(peer, t)
        peer._send_request = after_pause
    with patch.object(time, "time", lambda: clock[0]), ThreadPoolExecutor(3) as pool:
        workers = [pool.submit(peer.call_model) for peer in peers]
        try:
            ready.wait()
            assert not calls_seen
            clock[0] += 1
            assert probing.wait(4)
            time.sleep(0.12)
            assert calls_seen == ["demo_3"]
            release.set()
            assert all(job.result(timeout=4)["model"] == "test" for job in workers)
            assert len(calls_seen) == 3 and "service_pause" not in ac.load(concurrent)
        finally:
            release.set()
            for peer in peers:
                peer.cancel()
    print(
        "PASS three agents sleeping, one shared recovery request, every pending job completed once"
    )

    # All three requests hit global network errors concurrently: single recovery.
    def conflicting_deadlines():
        c=make(0xef00)
        loop(c,5,(3,4))
        start=time.time()
        moment=[start]
        all_started=threading.Barrier(3,timeout=6)
        all_waiting=threading.Barrier(4,timeout=6)
        timer=threading.Event()
        release=threading.Event()
        probe=threading.Event()
        peers=[fake_agent(c,0xef01+i) for i in range(3)]
        errors=[
            StreamInterrupted(),
            urllib.error.URLError(socket.gaierror(-3,'temporary DNS failure')),
            urllib.error.URLError(ConnectionRefusedError()),
        ]
        seen=[[] for _ in peers]
        def dispatch(i,token,kind):
            assert token=='demo_3' and peers[i].items[-1]['output']=='finished once'
            seen[i].append(round(moment[0]-start))
            if len(seen[i])==1:
                all_started.wait()
                raise errors[i]
            assert len(seen[i])==2
            probe.set()
            assert release.wait(6)
            return {'model':'ok'}
        def wait(a,seconds):
            if not getattr(a,'did_wait',False):
                assert a._fh_waiting
                a.did_wait=True
                all_waiting.wait()
                assert timer.wait(6)
            else:time.sleep(.01)
        for i,a in enumerate(peers):
            a.cfg.update(stream_max_retries=0,unbounded_connection_retries=False)
            a.save_transcript()
            a._sleep=lambda t,a=a: wait(a,t)
            a._send_request=lambda token,kind,i=i: dispatch(i,token,kind)
        with patch.object(time,'time',lambda:moment[0]),ThreadPoolExecutor(3) as pool:
            jobs=[pool.submit(a.call_model) for a in peers]
            try:
                all_waiting.wait()
                assert ac.load(c)['service_pause']['until']==start+300
                assert seen==[[0],[0],[0]]
                moment[0]=start+300
                timer.set()
                assert probe.wait(5)
                time.sleep(.10)
                assert sum(map(len,seen))==4
                release.set()
                assert all(j.result(timeout=5)['model']=='ok' for j in jobs)
                assert seen==[[0,300]]*3
                assert not ac.load(c).get('service_pause') and not ac.load(c)['spent']
            finally:
                timer.set();release.set()
                for a in peers:a.cancel()
    conflicting_deadlines()
    print('PASS simultaneous global network outages, single recovery, three unique completions')

    # Both meters refresh between scans. The five-hour reset must not win
    # merely because it was listed before the earlier weekly reset.
    soon = make(32)
    cache(1, 0, week=50)
    cache(2, 83, week=1)
    now = time.time()
    for number, index, delay in [(1, 1, 190), (2, 0, 55)]:
        file = ac.slot_home(number) / "limits-cache.json"
        record = json.loads(file.read_bytes())
        record["windows"][index]["resets_at"] = now + delay
        ac.atomic(file, record)
    ac.options(
        soon,
        cfg,
        dict(action="save", mode="auto", interval=5, order=[checked(1), checked(2)]),
    )
    frozen = ac.load(soon)
    assert frozen["reset_priority"] == {"1": now + 190, "2": now + 55}
    with (
        patch.object(time, "time", return_value=frozen["next_check"] + 1),
        patch.object(
            ac, "refresh", lambda n, key: cache(n, 100 if n == 1 else 83, week=60)
        ),
    ):
        ac._scan(soon, frozen)
        assert ac.load(soon)["current"] == 2
    print(
        "PASS: earliest blocking weekly reset beats later 5h reset when both renew between scans"
    )
    # #1 is available already. #2 at 1% weekly stays selected, then recovers
    # without waiting for #1 to run out or restarting the active call.
    extra = make(33)
    cache(1, 0)
    cache(2, 100, week=1)
    state = loop(extra, 5)

    def renew_first(n, key):
        cache(n, 80 if n == 1 else 100, week=60 if n == 1 else 1)

    with (
        patch.object(time, "time", return_value=state["next_check"] + 1),
        patch.object(ac, "refresh", renew_first),
    ):
        ac._scan(extra, ac.load(extra))
        mid = ac.load(extra)
        assert (
            mid["current"] == 1
            and mid["spent"] == [2]
            and ac.next_reserve(mid, 1) is None
        )
        assert all(
            r["selected"]
            for r in ac.options(extra, cfg, {"action": "get"})["rows"]
            if r["n"] in (1, 2)
        )
    with (
        patch.object(time, "time", return_value=mid["reserve_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 100, week=28)),
    ):
        ac._refresh_reserves(extra, mid)
        resumed = ac.load(extra)
        assert (
            resumed["current"] == 1
            and resumed["spent"] == []
            and ac.next_reserve(resumed, 1) == 2
        )
    print(
        "PASS: 1% weekly reserve remains selected and re-enters after verified reset during an active cycle"
    )
    z = make(21)
    cache(1, 0)
    cache(2, 0)
    result = loop(z, 10)
    waiting = ac.load(z)
    assert (
        ac.waiting(result) and waiting["next_check"] == waiting["waiting_since"] + 600
    )
    assert not ac.waiting(ac.load(a))
    # A worker cannot wake the queue early or use a stale response.
    seen = []
    with patch.object(ac, "refresh", lambda n, key: seen.append(n)):
        ac._scan(z, waiting)
        assert not seen
        with patch.object(time, "time", return_value=waiting["next_check"] + 1):
            ac._scan(z, waiting)
            assert seen == [1, 2] and ac.waiting(ac.load(z))
    try:
        loop(z, 1)
    except ValueError:
        pass
    else:
        raise AssertionError("unsafe interval")
    # Exhaustion and recovery keep the same call alive. Both workers share
    # one scan, a bad first meter cannot suppress the second.
    cache(1, 0)
    cache(2, 0)
    loop(z, 5)
    st = ac.load(z)
    assert st["next_check"] == st["waiting_since"] + 300
    opened.clear()
    seen.clear()
    sent = []
    agents2 = [fake_agent(z, j) for j in (22, 23)]
    reached = threading.Event()

    def restored(n, key):
        seen.append(n)
        if n == 1:
            raise OSError("synthetic unavailable meter")
        cache(n, 91)

    def answered(agent, token, kind):
        sent.append(token)
        assert token == "demo_2" and ac.RESUME_NOTE in str(agent.items[-1])
        assert agent.items[-2]["output"] == "finished once"
        return {"model": "server-snapshot", "output": []}

    for w in agents2:
        w._send_request = lambda token, kind, a=w: answered(a, token, kind)
        w._sleep = lambda t: (reached.set(), time.sleep(0.03))
    with patch.object(ac, "refresh", restored), ThreadPoolExecutor(2) as pool:
        pending = [pool.submit(w.call_model) for w in agents2]
        try:
            if not reached.wait(3):
                for future in pending:
                    if future.done():
                        future.result()
                raise AssertionError("workers did not reach waiting phase")
            assert not seen and not sent
            with ac.edit(z) as dest:
                dest["next_check"] = time.time() - 0.1
            for future in pending:
                assert future.result(timeout=3)["model"] == "server-snapshot"
        finally:
            for w in agents2:
                w.cancel()
    assert seen == [1, 2] and sent == ["demo_2", "demo_2"] and not opened
    assert all(ac.RESUME_NOTE not in str(w.items) for w in agents2)
    print(
        "PASS 5/10 minute waiting, one scan for two live callers, broken first meter, no probes, one-shot note"
    )
    # Preserve the initial order after a complete cycle, skip unavailable and
    # never let a slow scan revive a disabled queue.
    cache(1, 0)
    cache(2, 0)
    loop(z, 5, (2, 1))
    st = ac.load(z)
    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80)),
    ):
        ac._scan(z, st)
        assert ac.load(z)["current"] == 2
    cache(1, 0)
    cache(2, 0)
    loop(z)
    st = ac.load(z)

    def disable(n, key):
        setup(z, (), "off")
        cache(n, 90)

    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", disable),
    ):
        ac._scan(z, st)
        assert ac.load(z)["mode"] == "off"
    cache(1, 0)
    cache(2, 0)
    loop(z)
    w = fake_agent(z, 24)
    with ThreadPoolExecutor(1) as pool:
        f = pool.submit(w.call_model)
        time.sleep(0.1)
        w.cancel()
        try:
            f.result(timeout=2)
        except Cancelled:
            pass
        else:
            raise AssertionError("not cancelled")
    # Unknown balance: official server reset time is honored, no probing.
    loop(z, 5, (3, 4))
    cutoff = time.time() + 540
    assert (
        ac.step(z, failed=3, version=ac.load(z)["version"], deadline=cutoff)["current"]
        == 4
    )
    st = ac.step(z, failed=4, version=ac.load(z)["version"], deadline=cutoff + 900)
    with patch.object(time, "time", return_value=st["next_check"] + 1):
        ac._scan(z, st)
        assert ac.waiting(ac.load(z))
    st = ac.load(z)
    with patch.object(time, "time", return_value=st["next_check"] + 1):
        ac._scan(z, st)
        assert ac.load(z)["current"] == 3
    print(
        "PASS original priority, stop, disabling during scan and official unmetered reset time"
    )
    # Simulate several 5 minute rounds in one live turn, including slot 10
    # without a Codex meter but with explicit provider reset dates. Never probe a model.
    (config / "config.env").write_text("FH_SLOT_COUNT=10\n")
    ac.slot_home(10).mkdir()
    ac.atomic(
        ac.slot_home(10) / "auth.json",
        {
            "active": "test",
            "accounts": {
                "test": {
                    "subject": "10",
                    "email": "user10@example.com",
                    "refresh_token": "dummy",
                    "access_token": "demo_10",
                    "expires_at": time.time() + 90000,
                }
            },
        },
    )
    wake = make(51)
    opts = [dict(checked(n), unknown=True) for n in (3, 10)]
    ac.options(
        wake,
        cfg,
        dict(mode="auto", action="save", order=opts, priority="manual", interval=5),
    )
    first = ac.load(wake)
    ac.step(wake, failed=3, version=first["version"],deadline=time.time()+290)
    sleepy = ac.step(wake, failed=10, version=first["version"],deadline=time.time()+290)
    assert ac.waiting(sleepy)
    shown = ac.options(wake, cfg, dict(action="get"))
    assert shown["primary"] == 3 and shown["retryable"] == [3, 10]
    # Opening this chat from another profile and editing priority must not add
    # that window to the queue or immediately retry the exhausted account.
    original_due = sleepy["next_check"]
    ac.options(
        wake,
        cfg,
        dict(
            action="save",
            mode="auto",
            interval=5,
            priority="manual",
            version=sleepy["version"],
            primary=opts[0],
            expected_current=None,
            order=opts[1:],
        ),
    )
    sleepy = ac.load(wake)
    assert ac.waiting(sleepy) and sleepy["next_check"] == original_due
    assert [r["n"] for r in sleepy["order"]] == [3, 10]
    calls2, reads = [], []
    agents3 = [fake_agent(wake, j) for j in (52, 53, 54)]
    for agent in agents3:
        agent.save_transcript()
        agent.load_transcript_if_edited = lambda **kw: reads.append(True)
        agent._sleep = lambda t: time.sleep(0.01)

    def retry_unknown(token, kind):
        g = ac.load(wake)["generation"]
        calls2.append((g, token))
        if token == "demo_10" and g == 3:
            return {"model": "test", "output": []}
        if token == "demo_3" and g == 2:
            raise HTTPStatusError(503, '{"error":{"code":"unavailable"}}')
        raise HTTPStatusError(429,json.dumps({"error":{"code":"usage_limit_reached","resets_at":time.time()+290}}))

    for agent in agents3:
        agent._send_request = retry_unknown
    clock = [time.time()]

    def scan_with_clock(c, snap):
        if clock[0] >= snap["next_check"]:
            ac._scan(c, snap)

    with (
        patch.object(time, "time", lambda: clock[0]),
        patch.object(ac, "schedule_scan", scan_with_clock),
        ThreadPoolExecutor(3) as pool,
    ):
        jobs = [pool.submit(agent.call_model) for agent in agents3]
        try:
            for i in range(3):
                end = time.monotonic() + 5
                while time.monotonic() < end:
                    snap = ac.load(wake)
                    if ac.waiting(snap) and snap.get("generation", 0) == i:
                        break
                    for job in jobs:
                        if job.done():
                            job.result()
                    time.sleep(0.01)
                assert ac.waiting(snap) and (
                    not i or snap["next_check"] == clock[0] + 300
                )
                clock[0] = snap["next_check"] - 0.01
                time.sleep(0.04)
                assert ac.waiting(ac.load(wake)) and len(calls2) == i * 2
                clock[0] += 0.02
            for job in jobs:
                assert job.result(timeout=5)["model"] == "test"
        finally:
            for agent in agents3:
                agent.cancel()
    assert not reads and not opened
    assert calls2 == [
        (1, "demo_3"),
        (1, "demo_10"),
        (2, "demo_3"),
        (2, "demo_10"),
        (3, "demo_3"),
        (3, "demo_10"),
        (3, "demo_10"),
        (3, "demo_10"),
    ], calls2
    assert ac.load(wake)["current"] == 10 and not ac.load(wake)["trial"]
    assert not ac.load(wake)["skipped"]
    assert (
        ac.step(wake, failed=10, version=ac.load(wake)["version"], generation=1)[
            "current"
        ]
        == 10
    )
    print(
        "PASS repeated meterless cycles: three workers, slot 10 recovers, no early probes/reloaded contexts"
    )

    # An error in the meter must not unselect a previously chosen account.
    cache(1, None, "denied")
    cache(2, 0)
    temp = make(55)
    loop(temp, 5, (1, 2))
    snap = ac.load(temp)
    assert ac.waiting(snap)
    row = ac.options(temp, cfg, dict(action="get"))["rows"][0]
    assert row["available"] and row["selected"] and row["blocked"]
    with (
        patch.object(time, "time", return_value=snap["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80)),
    ):
        ac._scan(temp, snap)
        assert ac.load(temp)["current"] == 1 and not ac.load(temp)["skipped"]
    print(
        "PASS temporary meter error remains checked; later success clears stale status"
    )
    cache(2, 90)
    loop(temp, 5, (3, 4, 2))
    assert ac.next_reserve(ac.load(temp), 3) == 4
    print("PASS manual unknown before metered reserve")
    # A newly signed-in account in slot 10 cannot receive the waiting chat.
    snap = ac.load(wake)
    ac.step(wake, failed=10, version=snap["version"])
    snap = ac.load(wake)
    assert ac.waiting(snap)
    login = ac.slot_home(10) / "auth.json"
    data = json.loads(login.read_bytes())
    data["accounts"]["test"]["subject"] = "different"
    ac.atomic(login, data)
    with patch.object(
        time, "time", return_value=max(clock[0] + 302, snap["next_check"] + 1)
    ):
        ac._scan(wake, snap)
        assert 10 in ac.load(wake)["spent"] and ac.load(wake)["current"] == 3
    print("PASS replacement account excluded after wait")
    (config / "config.env").write_text("FH_SLOT_COUNT=4\n")
    # Reading an open picker must never fetch usage or visit a transcript.
    import tracemalloc
    import gc

    reads = []
    raw_read = Path.read_bytes

    def tracked(path):
        if path.name in ("transcript.json", "journal.jsonl", "fh-handoff.json"):
            reads.append(path.name)
        return raw_read(path)

    with (
        patch.object(ac, "refresh", side_effect=AssertionError("meter poll from UI")),
        patch.object(Path, "read_bytes", tracked),
        patch.dict(
            ac.limits(), fetch_codex_limits=lambda *a, **kw: reads.append("model")
        ),
    ):

        def batch():
            for _ in range(60):
                ac.options(z, cfg, {"action": "get"})
            gc.collect()
            return tracemalloc.get_traced_memory()[0]

        tracemalloc.start()
        first_mem = batch()
        last_mem = batch()
        tracemalloc.stop()
        assert not reads and last_mem - first_mem < 256 * 1024
    print(
        "PASS 120 cache-only UI reads; retained Python bytes in second batch:",
        last_mem - first_mem,
    )
    with patch.object(
        threading.Thread, "start", side_effect=RuntimeError("no resources")
    ):
        ac._pending.add(z)
        ac._launch(z, "unused", lambda: None)
        assert z not in ac._pending
    print("PASS startup failure releases scanner guard")
    # The manual check is atomic across windows and cannot shorten an
    # explicit provider deadline. Without a meter it only wakes the live task.
    nowchat = make(76)
    loop(nowchat, 5, (3, 4))
    version = ac.load(nowchat)["version"]
    ac.step(nowchat, failed=3, version=version, deadline=time.time() + 1800)
    ac.step(nowchat, failed=4, version=version)
    due = ac.load(nowchat)["next_check"]

    def click(i):
        try:
            ac.options(
                nowchat, cfg, dict(action="check_now", version=version, next_check=due)
            )
        except ValueError:
            return False
        return True

    with patch.object(ac, "schedule_scan") as jobs, ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(click, range(8))) == 1 and jobs.call_count == 1
    ac._scan(nowchat, ac.load(nowchat))
    assert ac.waiting(ac.load(nowchat)) and ac.load(nowchat)["current"] is None
    # The unmetered slot is eligible for a real turn at the next interval,
    # not immediately after a click. A later service deadline still wins.
    assert 4 in ac.options(nowchat,cfg,{"action":"get"})["retryable"]
    assert ac.load(nowchat)["next_check"] == due
    assert not click(1)
    with (
        patch.object(time, "time", return_value=time.time() + 61),
        patch.object(ac, "schedule_scan") as jobs,
    ):
        assert click(1) and jobs.call_count == 1
        ac._scan(nowchat, ac.load(nowchat))
        assert ac.load(nowchat)['next_check']==due
    with patch.object(time,'time',return_value=due):
        ac._scan(nowchat, ac.load(nowchat))
        resumed=ac.load(nowchat)
        assert resumed['current']==4 and resumed['trial']==[4] and 3 in resumed['spent']
        assert resumed['interval']==5 and resumed['holds']['3']['until']>due
    print('PASS manual check keeps the original timer and provider deadline')

    def no_reset_case(i, minutes, strict, retry_after=None):
        chat = make(i)
        ac.options(chat, cfg, dict(mode='auto', action='save', interval=minutes,
                   verified_only=strict, order=[dict(checked(4),unknown=True)]))
        ag = fake_agent(chat, i + 1)
        ag.cfg['stream_max_retries'] = 0
        ag.save_transcript()
        moment = [time.time()]
        start = moment[0]
        sent = []
        def send(token,kind):
            assert token=='demo_4' and kind=='chatgpt'
            sent.append(round(moment[0]-start))
            assert sum(item.get('output')=='finished once' for item in ag.items)==1
            assert sum(ac.RESUME_NOTE in str(item) for item in ag.items)==int(len(sent)>1)
            if len(sent)<3:
                raise HTTPStatusError(429,'{"error":{"code":"usage_limit_reached"}}',retry_after)
            return {'model':'test','output':[]}
        scans=[]
        def advance(c,st):
            assert len(scans)<12 and ag._fh_waiting
            scans.append(st['next_check'])
            moment[0]=max(moment[0],st['next_check'])
            ac._scan(c,st)
        ag._send_request=send
        ag._sleep=lambda t:None
        with patch.object(time,'time',lambda:moment[0]), patch.object(ac,'schedule_scan',advance), \
             patch.object(ac,'refresh',side_effect=AssertionError('no external quota probe')):
            assert ag.call_model()['model']=='test'
        assert not ag._fh_waiting and not ac.load(chat).get('trial')
        assert ac.load(chat)['current']==4 and not ac.load(chat)['holds']
        return sent
    for i, minutes, strict in ((0xd11,5,True),(0xd13,10,True),(0xd15,5,False)):
        assert no_reset_case(i,minutes,strict)==[0,minutes*60,minutes*120]
    assert no_reset_case(0xd17,5,True,900)==[0,900,1800]
    with patch.object(time,'time',return_value=1000):
        err=ModelError(429,'{"error":{"code":"usage_limit_reached","resets_at":1100,"resets_in_seconds":850}}')
        assert ac.official_reset(err,1700)==1850 and ac.official_reset(err,1900)==1900
    assert not ac._can_retry_unmetered(ac.profile(4),{'reason':'quota'})
    assert not ac._can_retry_unmetered(ac.profile(4),{'reason':'quota','since':100,'quota':{'week':1}})
    single=make(0xd19)
    ac.options(single,cfg,dict(action='save',mode='auto',verified_only=True,order=[checked(4)],interval=0))
    done=ac.step(single,failed=4,version=ac.load(single)['version'])
    assert not ac.waiting(done) and not done.get('current') and not done.get('next_check')
    print('PASS no reset date: 5/10 minute cycles, single pass, Retry-After, one copy of tool output')
    # Old high levels cannot override a newer explicit quota response.
    cache(1, 80)
    cache(2, 0)
    loop(z)
    st = ac.step(z, failed=1, version=ac.load(z)["version"])
    with (
        patch.object(time, "time", return_value=st["next_check"] + 1),
        patch.object(ac, "refresh", lambda n, key: cache(n, 80 if n == 1 else 0)),
    ):
        ac._scan(z, st)
        assert ac.waiting(ac.load(z))
    # Legacy and modern profiles must both reject a stale reset timestamp
    # and unchanged meter following a confirmed quota rejection. Even a
    # changed timestamp must show that a post-rejection window rolled over.
    before = 1000
    p = dict(ac.profile(1), checked=1100, signal=True, linked=True, blocked=False, stale=False,
             five_hour=80, resets={"five_hour":900})
    for strict in (False,True):
        e = dict(checked(1), verified_only=strict)
        hold = {"reason":"quota","since":before,"quota":{"five_hour":80}, "reset":{"five_hour":900}}
        snapshot={"waiting_since":before,"holds":{"1":hold},"spent":[1]}
        assert not ac._ready_after_reset(p,e,snapshot)
        assert not ac._ready_after_reset(dict(p,resets={"five_hour":1400}),e,snapshot)
        assert ac._ready_after_reset(dict(p,five_hour=81),e,snapshot)
        hold["reset"]["five_hour"]=1050
        assert not ac._ready_after_reset(dict(p,resets={"five_hour":1050}),e,snapshot)
        assert ac._ready_after_reset(dict(p,resets={"five_hour":1400}),e,snapshot)
        hold["until"]=1150
        assert not ac._ready_after_reset(dict(p,resets={"five_hour":1400}),e,snapshot)
        assert ac._ready_after_reset(dict(p,checked=1151),e,snapshot)
    print("PASS post-quota stale reset timestamps rejected in old and new queues")
    cache(1, 70)
    cache(2, 80)
    setup(z, (1, 2))
    w = fake_agent(z, 25)
    record = []

    def login_failed(token, kind):
        record.append(token)
        if token == "demo_1":
            raise ac.auth.NeedLogin("expired")
        return {"model": "test", "output": []}

    w._send_request = login_failed
    assert w.call_model()["model"] == "test" and record == ["demo_1", "demo_2"]
    assert ac.load(z)["skipped"] == [1]
    print(
        "PASS no rapid retries of rejected quotas; expired login skipped before any output"
    )
    setup(a, (3, 4))
    ac.atomic(ac.slot_home(3) / "auth.json", {})
    try:
        ag.call_model()
    except ModelError:
        pass
    else:
        raise AssertionError("replaced account")
    assert calls == ["demo_3", "demo_4", "demo_4"] and ac.load(a)["skipped"] == [3]
    print("PASS exhausted queue stops, no cycling or use of replaced identities")
    cache(1, 80, age=40)
    info = ac.profile(1)
    saw = []
    with patch.dict(ac.limits(), fetch_codex_limits=lambda *a, **kw: saw.append(kw)):
        with ThreadPoolExecutor(8) as pool:
            list(pool.map(lambda _: ac.refresh(1, info["key"]), range(16)))
        assert len(saw) == 1 and saw[0]["automatic"]
        fixed = saw[0]["batch_started"]
        with patch.object(time, "time", return_value=fixed + 9.9):
            ac.refresh(1, info["key"])
        assert len(saw) == 1
        with patch.object(time, "time", return_value=fixed + 10):
            ac.refresh(1, info["key"])
        assert len(saw) == 2
        cache(1, None, "throttled")
        with patch.object(time, "time", return_value=fixed + 20):
            ac.refresh(1, info["key"])
        assert len(saw) == 2
    # Malformed local lock/stamp files must fail closed without blocking
    # either the refresh worker or the model. No provider work is permitted.
    root_lock=config/"refresh.lock"
    stamp_lock=ac.slot_home(1)/".fh-auto-check"
    target=home/"unrelated"
    target.write_text("keep")
    with patch.dict(ac.limits(), fetch_codex_limits=lambda *a,**kw: (_ for _ in ()).throw(AssertionError("unsafe lock reached provider"))):
        for lock_path in (root_lock,stamp_lock):
            original=lock_path.read_bytes()
            for kind in ("fifo","symlink","directory"):
                lock_path.unlink(missing_ok=True)
                if kind=="fifo": os.mkfifo(lock_path)
                elif kind=="symlink": lock_path.symlink_to(target)
                else: lock_path.mkdir()
                try:
                    started=time.monotonic()
                    ac.refresh(1,info["key"])
                    assert time.monotonic()-started<1
                    assert target.read_text()=="keep"
                finally:
                    if kind=="directory": lock_path.rmdir()
                    else: lock_path.unlink(missing_ok=True)
                    lock_path.write_bytes(original)
    print("PASS malformed refresh locks/stamps never block or touch unrelated files")
    print(
        "PASS per-slot coalescing over 16 concurrent checks, 10s cadence and service backoff"
    )

    # Regression: verified_only metered accounts with 20-70% quota must not be
    # evicted as "unknown" or skipped for unlinked/waiting when cache is 20-59s
    # old, >60s stale before refresh, or colliding with Studio's refresh.lock.
    def regression_meter_stability():
        c_stab = make(0x610)
        cache(1, 42, week=91, age=35)   # valid within 60s TTL, signal=False (>=20s)
        cache(2, 30, week=89, age=40)   # valid within 60s TTL, signal=False (>=20s)
        # Slot 4 has Freehand login but no Codex meter (unlinked).
        assert ac.no_meter(ac.profile(4)), ac.profile(4)
        order_v = [dict(checked(n), verified_only=True) for n in (1, 2, 4)]
        with ac.edit(c_stab) as st:
            ac.apply_policy(
                st,
                dict(enabled=True, interval=5, priority="auto", order=order_v),
                1,
                "chat",
                verified_only=True,
            )
        st = ac.load(c_stab)
        assert st["current"] == 1 and not st["spent"] and not st["holds"], st
        # step() on healthy 42% account at age=35s stays on slot 1 (no eviction!)
        st2 = ac.step(c_stab)
        assert st2["current"] == 1 and st2["reason"] in ("selected", "active") and not st2["holds"], st2
        # Even when slot 1 cache ages past 60s (stale=True), step() sets checking
        # instead of evicting before preflight refresh gets a chance.
        cache(1, 42, week=91, age=75)
        st3 = ac.step(c_stab)
        assert st3["current"] == 1 and st3["reason"] == "checking" and not st3["holds"], st3
        # Preflight refresh restores slot 1 and call_model stays on slot 1!
        ag = fake_agent(c_stab, 0x611)
        sent_to = []
        ag._send_request = lambda tok, kind: sent_to.append(tok) or {"model": "m", "output": []}
        with patch.object(ac, "refresh", lambda n, key: cache(n, 42, week=91, age=0)):
            ag.call_model()
        assert sent_to == ["demo_1"] and ac.load(c_stab)["current"] == 1, (sent_to, ac.load(c_stab))
        # When slot 1 drops to <=2%, next_reserve picks metered slot 2 (30%, age=40s)
        # instead of skipping it for unlinked slot 3!
        cache(1, 2, week=91, age=25)
        cache(2, 30, week=89, age=40)
        st4 = ac.step(c_stab)
        assert st4["current"] == 2 and st4["reason"] == "five", st4
        # When slot 2 is LOW (9%, warm armed) and loses live signal (age=25s),
        # safety rule STILL switches away immediately.
        cache(1, 50, week=90, age=5)
        with ac.edit(c_stab) as st:
            st.update(current=2, spent=[], holds={}, warm=None, warm_windows=[])
        cache(2, 9, week=89, age=5)
        st_warm = ac.step(c_stab)
        assert st_warm["current"] == 2 and st_warm["warm"] == 1, st_warm
        cache(2, 9, week=89, age=25)
        st_sig = ac.step(c_stab)
        assert st_sig["current"] == 1 and st_sig["reason"] == "signal", st_sig
        # Stale-older-than-hold reading must NOT falsely revive slot 2.
        cache(2, 30, week=89, age=30)
        assert ac.step(c_stab)["current"] == 1 and 2 in ac.load(c_stab)["spent"]
        # "unknown" hold must NOT carry a 5-minute until lockout.
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None)
        cache(1, None, "pending")
        cache(2, 30, week=89, age=30)
        st_unk = ac.step(c_stab)
        assert st_unk["current"] == 2 and st_unk["holds"]["1"]["reason"] == "unknown", st_unk
        assert "until" not in st_unk["holds"]["1"], st_unk["holds"]["1"]
        # Zero-I/O cache revival: once a spent slot's hold expires and fresh cache
        # arrives, step() revives it before falling through to unlinked/waiting.
        now_t = time.time()
        with ac.edit(c_stab) as st:
            st.update(
                current=2,
                spent=[1],
                holds={"1": {"reason": "temporary", "since": now_t - 400, "until": now_t - 10, "windows": []}},
                warm=None,
            )
        cache(1, 60, week=90, age=25)
        cache(2, 1, week=89, age=5)
        st_rev = ac.step(c_stab)
        assert st_rev["current"] == 1 and 1 not in st_rev["spent"] and "1" not in st_rev["holds"], st_rev
        # Immediate scan on reason="five" when another slot has stale cache (>60s)
        # instead of blindly sleeping 5 minutes.
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, order=order_v[:2])
        cache(1, 1, week=90, age=5)
        cache(2, 55, week=89, age=90)  # stale (>60s), so next_reserve=None
        st_imm = ac.step(c_stab)
        assert ac.waiting(st_imm) and st_imm["next_check"] <= time.time() + 1, st_imm
        # Studio refresh.lock contention during _scan(): holding LOCK_EX briefly
        # while Studio writes fresh 55% cache must let _scan() wait and select slot 2
        # instead of failing in milliseconds and sleeping 5 minutes!
        import fcntl as _fcntl
        lock_file = config / "refresh.lock"
        lock_holder = lock_file.open("a+")
        _fcntl.flock(lock_holder, _fcntl.LOCK_EX)
        def studio_finish():
            time.sleep(0.35)
            cache(2, 55, week=89, age=0)
            _fcntl.flock(lock_holder, _fcntl.LOCK_UN)
            lock_holder.close()
        t_studio = threading.Thread(target=studio_finish, daemon=True)
        t_studio.start()
        try:
            snap_imm = ac.load(c_stab)
            ac._scan(c_stab, snap_imm)
        finally:
            t_studio.join(5)
        st_after_lock = ac.load(c_stab)
        assert st_after_lock["current"] == 2 and not ac.waiting(st_after_lock), st_after_lock
        # Real API quota rejection on a metered 55% account STILL rotates immediately
        # and does NOT falsely revive from unchanged 55% cache!
        st_q = ac.step(c_stab, failed=2, version=st_after_lock["version"], failure="quota")
        assert st_q["current"] != 2 and "2" in st_q["holds"] and st_q["holds"]["2"]["quota"]["five_hour"] == 55, st_q
        assert not ac._ready_after_reset(
            ac.profile(2),
            order_v[1],
            dict(st_q, waiting_since=st_q["holds"]["2"]["since"]),
        )
        # Regression checks for all Neon XHigh audit findings:
        # A. Already-pickable 20..59s account must NOT trigger sync preflight refresh()
        #    and must NOT be evicted on a transient meter blip during normal turns.
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, order=order_v)
            st.pop("warm_live", None)
        cache(1, 45, week=90, age=30)
        cache(2, 30, week=89, age=30)
        ag_no_probe = fake_agent(c_stab, 0x612)
        sent2 = []
        ag_no_probe._send_request = lambda tok, kind: sent2.append(tok) or {"model": "m", "output": []}
        with patch.object(ac, "refresh", side_effect=AssertionError("preflight must not probe valid 30s cache")):
            ag_no_probe.call_model()
        assert sent2 == ["demo_1"] and ac.load(c_stab)["current"] == 1
        # B. Arming warm at 9% while age=25s (signal=False) must NOT evict on the next step()!
        cache(1, 9, week=90, age=25)
        st_w1 = ac.step(c_stab)
        assert st_w1["current"] == 1 and st_w1["warm"] == 2 and not st_w1.get("warm_live"), st_w1
        st_w2 = ac.step(c_stab)
        assert st_w2["current"] == 1 and st_w2["warm"] == 2, st_w2
        # Once live signal arrives (<20s), warm_live upgrades to True, so subsequent signal loss switches.
        cache(1, 9, week=90, age=5)
        st_w3 = ac.step(c_stab)
        assert st_w3["current"] == 1 and st_w3.get("warm_live") is True, st_w3
        cache(1, 9, week=90, age=25)
        st_w4 = ac.step(c_stab)
        assert st_w4["current"] == 2 and st_w4["reason"] == "signal", st_w4
        # C. _scan() keeps 25s metered slot in checked (not dropped for unlinked, not trial).
        with ac.edit(c_stab) as st:
            st.update(
                current=None,
                reason="waiting",
                waiting_since=time.time() - 50,
                next_check=time.time() - 1,
                spent=[1, 2, 4],
                holds={},
                order=order_v,
            )
        cache(1, 55, week=90, age=25)
        cache(2, 0, week=90, age=5)
        with patch.object(ac, "refresh", lambda n, key: None):
            ac._scan(c_stab, ac.load(c_stab))
        st_sc = ac.load(c_stab)
        assert st_sc["current"] == 1 and st_sc["reason"] == "reset" and 1 not in st_sc.get("trial", []), st_sc
        # D. _has_checkable_reserve must NOT short-circuit on plan_limit hold and skip later slots.
        now_p = time.time()
        with ac.edit(c_stab) as st:
            st.update(
                current=1,
                spent=[4],
                holds={"4": {"reason": "quota", "plan_limit": True, "since": now_p - 10, "windows": []}},
                warm=None,
                order=[order_v[2], order_v[0], order_v[1]],  # [slot 4 (plan_limit), slot 1 (active), slot 2 (stale)]
            )
        cache(1, 1, week=90, age=5)
        cache(2, 55, week=90, age=90)
        st_pl = ac.step(c_stab)
        assert ac.waiting(st_pl) and st_pl["next_check"] <= time.time() + 1, st_pl
        # E. agent.cancel() wakes _flock_wait promptly (<0.8s) without mutating fh-auto.json or raising ModelError.
        from freehand.runtime.agent import Cancelled
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, reason="checking", order=order_v[:2])
        cache(1, 45, week=90, age=90)  # stale -> triggers preflight _refresh_wait(10.0)
        ag_c = fake_agent(c_stab, 0x613)
        ag_c._send_request = lambda *a: (_ for _ in ()).throw(AssertionError("should cancel before send"))
        before_auto = ac.path(c_stab).read_bytes()
        lh = (config / "refresh.lock").open("a+")
        _fcntl.flock(lh, _fcntl.LOCK_EX)
        def trigger_cancel():
            time.sleep(0.2)
            ag_c.cancel()
        tc = threading.Thread(target=trigger_cancel, daemon=True)
        tc.start()
        t0 = time.monotonic()
        try:
            try:
                ag_c.call_model()
            except Cancelled:
                pass
            else:
                raise AssertionError("expected Cancelled")
            elapsed_c = time.monotonic() - t0
            assert elapsed_c < 1.0, f"cancel stalled {elapsed_c:.2f}s"
            assert ac.path(c_stab).read_bytes() == before_auto, "cancel mutated fh-auto.json"
        finally:
            _fcntl.flock(lh, _fcntl.LOCK_UN)
            lh.close()
            tc.join(5)
        # F. NTP future-checked guard in usable_meter.
        future_p = dict(ac.profile(1), status="ok", linked=True, left=50, stale=False, blocked=False, checked=time.time() + 8)
        assert not ac.usable_meter(future_p)

        # G. Zero-I/O cache revival while waiting (e.g. Studio writes fresh 20%
        #    while chat has next_check 5m away) + strict negative guards.
        now_w = time.time()
        with ac.edit(c_stab) as st:
            st.update(
                current=None,
                reason="waiting",
                waiting_since=now_w - 30,
                next_check=now_w + 290,
                spent=[1, 2, 4],
                holds={
                    "1": {"reason": "unknown", "since": now_w - 30, "windows": []},
                    "2": {"reason": "five", "since": now_w - 60, "windows": ["five_hour"]},
                    "4": {"reason": "quota", "plan_limit": True, "since": now_w - 20, "until": now_w + 280, "windows": []},
                },
                order=order_v,
                warm=None,
            )
        # Negative guard 1: unlinked slot 4 alone (even without hold) never wakes early.
        cache(1, None, "error")
        cache(2, 0, week=90, age=5)
        with ac.edit(c_stab) as st:
            st["holds"] = {k: v for k, v in st["holds"].items() if k != "4"}
            st["spent"] = [1, 2]
        assert not ac._revive_waiting_from_cache(c_stab, ac.load(c_stab))
        # Negative guard 2: active hold["until"] > now blocks early cache wake.
        with ac.edit(c_stab) as st:
            st["holds"] = {
                **st["holds"],
                "1": {"reason": "temporary", "since": now_w - 30, "until": now_w + 200, "windows": []},
            }
        cache(1, 20, week=84, age=0)
        assert not ac._revive_waiting_from_cache(c_stab, ac.load(c_stab))
        # Negative guard 3: real API quota hold with unchanged 55% blocks early cache wake.
        with ac.edit(c_stab) as st:
            st["holds"] = {
                **st["holds"],
                "1": {"reason": "quota", "since": now_w - 30, "quota": {"five_hour": 55}, "reset": {"five_hour": now_w + 3600}, "windows": []},
            }
        cache(1, 55, week=84, age=0)
        assert not ac._revive_waiting_from_cache(c_stab, ac.load(c_stab))
        # Positive: unknown hold + fresh post-hold 20% cache wakes wait_for_reset() immediately with zero scan/refresh I/O!
        with ac.edit(c_stab) as st:
            st["holds"] = {
                **st["holds"],
                "1": {"reason": "unknown", "since": now_w - 30, "windows": []},
                "4": {"reason": "quota", "plan_limit": True, "since": now_w - 20, "until": now_w + 280, "windows": []},
            }
            st["spent"] = [1, 2, 4]
        cache(1, None, "error")
        ag_w = fake_agent(c_stab, 0x614)
        sent_w = []
        ag_w._send_request = lambda tok, kind: sent_w.append(tok) or {"model": "m", "output": []}
        sleeps_w = []
        def wake_sleep(t):
            sleeps_w.append(t)
            if len(sleeps_w) == 1:
                cache(1, 20, week=84, age=0)
            else:
                raise AssertionError("wait_for_reset did not wake on fresh 20% cache")
        ag_w._sleep = wake_sleep
        with (
            patch.object(ac, "_scan", side_effect=AssertionError("should wake from cache before next_check")),
            patch.object(ac, "refresh", side_effect=AssertionError("zero-IO cache wake must not call refresh")),
        ):
            ag_w.call_model()
        assert sent_w == ["demo_1"] and ac.load(c_stab)["current"] == 1 and "1" not in ac.load(c_stab)["holds"]
        assert "4" in ac.load(c_stab)["holds"]  # unlinked hold preserved!

        # H. Low-water warm slot (7%, warm_live=True) whose 20s signal aged to 25s:
        #    call_model() and pulse() refresh FIRST instead of falsely evicting to reserve!
        cache(1, 7, week=84, age=5)
        cache(2, 50, week=90, age=5)
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v)
            st.pop("warm_live", None)
        st_lw = ac.step(c_stab)
        assert st_lw["current"] == 1 and st_lw["warm"] == 2 and st_lw.get("warm_live") is True, st_lw
        cache(1, 7, week=84, age=25)  # signal=False, usable_meter=True
        ag_lw = fake_agent(c_stab, 0x615)
        sent_lw = []
        ag_lw._send_request = lambda tok, kind: sent_lw.append(tok) or {"model": "m", "output": []}
        with patch.object(ac, "refresh", lambda n, key: cache(n, 7, week=84, age=0)):
            ag_lw.call_model()
        assert sent_lw == ["demo_1"] and ac.load(c_stab)["current"] == 1, (sent_lw, ac.load(c_stab))
        # When refresh genuinely fails (error), call_model() STILL switches to reserve 2!
        cache(1, 7, week=84, age=25)
        sent_lw2 = []
        ag_lw._send_request = lambda tok, kind: sent_lw2.append(tok) or {"model": "m", "output": []}
        with patch.object(ac, "refresh", lambda n, key: cache(n, None, "error")):
            ag_lw.call_model()
        assert sent_lw2 == ["demo_2"] and ac.load(c_stab)["current"] == 2, (sent_lw2, ac.load(c_stab))
        # pulse() defers step() while launching refresh for warm_live aged signal,
        # AND a faster-finishing run(warm) MUST NOT call step() and evict cur mid-refresh!
        cache(1, 7, week=84, age=5)
        cache(2, 50, week=90, age=5)
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v)
            st.pop("warm_live", None)
        ac.step(c_stab)
        cache(1, 7, week=84, age=25)
        (ac.slot_home(1) / ".fh-auto-check").unlink(missing_ok=True)
        (ac.slot_home(2) / ".fh-auto-check").unlink(missing_ok=True)
        warm_done = threading.Event()
        cur_done = threading.Event()
        def pulse_race_refresh(n, key):
            if n == 2:
                warm_done.set()
                return  # fast warm finishes well before slow cur!
            warm_done.wait(2)
            time.sleep(0.15)
            cache(1, 7, week=84, age=0)
            cur_done.set()
        def wait_usage_idle(chat_dir, *slot_nums):
            dl = time.monotonic() + 2.5
            while time.monotonic() < dl:
                with ac._lock:
                    if not any(
                        k in ac._pending
                        for n in slot_nums
                        for k in (n, ("usage", chat_dir, n))
                    ):
                        return
                time.sleep(0.02)

        with patch.object(ac, "refresh", pulse_race_refresh):
            ac.pulse(c_stab)
            assert cur_done.wait(3), "pulse did not finish cur refresh"
        wait_usage_idle(c_stab, 1, 2)
        assert ac.load(c_stab)["current"] == 1, ac.load(c_stab)
        # warm_live=False at age=65s (not fresh_ok): call_model() refreshes before step() too!
        cache(1, 7, week=84, age=25)
        with ac.edit(c_stab) as st:
            st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v)
            st.pop("warm_live", None)
        st_wlf = ac.step(c_stab)
        assert st_wlf["warm"] == 2 and not st_wlf.get("warm_live"), st_wlf
        cache(1, 7, week=84, age=65)
        sent_wlf = []
        ag_lw._send_request = lambda tok, kind: sent_wlf.append(tok) or {"model": "m", "output": []}
        with patch.object(ac, "refresh", lambda n, key: cache(n, 7, week=84, age=0)):
            ag_lw.call_model()
        assert sent_wlf == ["demo_1"] and ac.load(c_stab)["current"] == 1, sent_wlf
        # agent.cancel() during call_model() warm pre-refresh wakes promptly without mutating fh-auto.json!
        cache(1, 7, week=84, age=5)
        ac.step(c_stab)
        cache(1, 7, week=84, age=25)
        ag_wc = fake_agent(c_stab, 0x616)
        ag_wc._send_request = lambda *a: (_ for _ in ()).throw(AssertionError("should cancel in warm pre-refresh"))
        before_wc = ac.path(c_stab).read_bytes()
        lh_w = (config / "refresh.lock").open("a+")
        _fcntl.flock(lh_w, _fcntl.LOCK_EX)
        def trigger_wc():
            time.sleep(0.2)
            ag_wc.cancel()
        twc = threading.Thread(target=trigger_wc, daemon=True)
        twc.start()
        t0_wc = time.monotonic()
        try:
            try:
                ag_wc.call_model()
            except Cancelled:
                pass
            else:
                raise AssertionError("expected Cancelled in warm pre-refresh")
            assert time.monotonic() - t0_wc < 1.0
            assert ac.path(c_stab).read_bytes() == before_wc
        finally:
            _fcntl.flock(lh_w, _fcntl.LOCK_UN)
            lh_w.close()
            twc.join(5)

        # I. Lock-skip no-op from fetch_codex_limits must NOT poison .fh-auto-check for 10s
        #    (neither in refresh() nor in pulse() even when O_CREAT created a 0-byte file),
        #    and malformed symlink .fh-auto-check must NOT suppress step() in pulse().
        cache(1, 40, week=90, age=75)
        (ac.slot_home(1) / ".fh-auto-check").unlink(missing_ok=True)
        unchanged_row = ac.limits()["read_cached_limits"](ac.slot_home(1))
        calls_lockskip = []
        def fake_fetch(folder, **kw):
            calls_lockskip.append(len(calls_lockskip))
            if len(calls_lockskip) == 1:
                return unchanged_row  # simulates .limits-link.lock BlockingIOError no-op
            cache(1, 40, week=90, age=0)
            return ac.limits()["read_cached_limits"](folder)
        key1 = ac.profile(1)["key"]
        with patch.dict(ac.limits(), fetch_codex_limits=fake_fetch):
            ac.refresh(1, key1)
            assert ac._read_stamp(ac.slot_home(1)) == 0.0  # 0-byte O_CREAT file != recent stamp!
            # pulse() must still see non-recent stamp and refresh instead of falsely evicting.
            cache(1, 7, week=84, age=5)
            cache(2, 50, week=90, age=0)
            with ac.edit(c_stab) as st:
                st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v)
                st.pop("warm_live", None)
            ac.step(c_stab)
            cache(1, 7, week=84, age=25)
            ac.pulse(c_stab)
            deadline_ls = time.monotonic() + 2
            while time.monotonic() < deadline_ls and len(calls_lockskip) < 2:
                time.sleep(0.02)
            wait_usage_idle(c_stab, 1, 2)
        assert len(calls_lockskip) == 2 and ac.load(c_stab)["current"] == 1, (calls_lockskip, ac.load(c_stab))
        # Malformed self-referencing symlink at .fh-auto-check must not suppress step() in pulse().
        bad_stamp = ac.slot_home(1) / ".fh-auto-check"
        bad_stamp.unlink(missing_ok=True)
        bad_stamp.symlink_to(bad_stamp)
        try:
            assert ac._read_stamp(ac.slot_home(1)) == 0.0
            cache(1, 7, week=84, age=25)
            done_bad = threading.Event()
            with patch.object(ac, "refresh", lambda n, key: (cache(n, None, "error") if n == 1 else None, done_bad.set() if n == 1 else None)):
                ac.pulse(c_stab)
                assert done_bad.wait(2)
            wait_usage_idle(c_stab, 1, 2)
            assert ac.load(c_stab)["current"] == 2, ac.load(c_stab)
        finally:
            bad_stamp.unlink(missing_ok=True)

        # J. Immediate _scan() hitting 10s EVERY throttle on unknown hold retries in 10s ONCE (not 300s),
        #    then falls back to full 300s reschedule if still unready. Also check failures>=2, manual_at, and FIFO safety.
        now_sr = time.time()
        cache(1, None, "error", age=2)
        cache(2, 0, week=90, age=5)
        (ac.slot_home(1) / ".fh-auto-check").write_text(str(now_sr - 2), encoding="utf-8")
        with ac.edit(c_stab) as st:
            st.update(
                current=None,
                reason="waiting",
                waiting_since=now_sr - 1,
                next_check=now_sr - 0.1,
                spent=[1, 2],
                holds={
                    "1": {"reason": "unknown", "since": now_sr - 1, "windows": []},
                    "2": {"reason": "five", "since": now_sr - 60, "windows": ["five_hour"]},
                },
                order=order_v[:2],
                warm=None,
            )
        # manual_at == next_check must NOT use short retry.
        st_man = dict(ac.load(c_stab), manual_at=ac.load(c_stab)["next_check"])
        assert not ac._needs_short_retry(st_man, now_sr)
        # failures >= 2 must NOT use short retry.
        f_cache = ac.slot_home(1) / "limits-cache.json"
        rec_f = json.loads(f_cache.read_bytes())
        rec_f["failures"] = 2
        ac.atomic(f_cache, rec_f)
        assert not ac._needs_short_retry(ac.load(c_stab), now_sr)
        rec_f["failures"] = 1
        ac.atomic(f_cache, rec_f)
        # Malformed FIFO at .fh-auto-check must never block _needs_short_retry.
        fifo_p = ac.slot_home(1) / ".fh-auto-check"
        fifo_p.unlink(missing_ok=True)
        os.mkfifo(fifo_p)
        try:
            t_fifo = time.monotonic()
            ac._read_stamp(ac.slot_home(1))
            assert time.monotonic() - t_fifo < 0.5
        finally:
            fifo_p.unlink(missing_ok=True)
        (ac.slot_home(1) / ".fh-auto-check").write_text(str(now_sr - 2), encoding="utf-8")
        with patch.object(ac, "refresh", lambda n, key: None):
            ac._scan(c_stab, ac.load(c_stab))
        st_sr1 = ac.load(c_stab)
        assert ac.waiting(st_sr1) and 5 <= st_sr1["next_check"] - now_sr <= 20, st_sr1
        # Once past EVERY since waiting_since, another empty scan falls back to full 300s interval.
        with (
            patch.object(time, "time", return_value=st_sr1["next_check"] + 1),
            patch.object(ac, "refresh", lambda n, key: None),
        ):
            ac._scan(c_stab, st_sr1)
            st_sr2 = ac.load(c_stab)
            assert ac.waiting(st_sr2) and st_sr2["next_check"] >= st_sr1["next_check"] + 300, st_sr2

        # K. Studio manual refresh / Codex JWT renewal rewrites codex/auth.json BEFORE
        #    limits-cache.json is written -> read_cached_limits() returns state="pending"
        #    briefly while refresh.lock OR .limits-link.lock is held. Neither pulse()
        #    (even with recent <10s .fh-auto-check!) nor call_model() may evict a healthy 76% account!
        orig_codex1 = (ac.slot_home(1) / "codex/auth.json").read_bytes()
        orig_codex2 = (ac.slot_home(2) / "codex/auth.json").read_bytes()
        try:
            cache(1, 76, week=81, age=2)
            cache(2, 73, week=80, age=2)
            with ac.edit(c_stab) as st:
                st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v, priority="auto")
                st.pop("warm_live", None)
            # K1: refresh.lock held by Studio while codex/auth.json is rewritten (recent 2s stamp!).
            old_sig1 = ac._codex_auth_stamp(ac.slot_home(1))
            (ac.slot_home(1) / ".fh-auto-check").write_text(f"{time.time() - 2.0}\n{old_sig1}", encoding="utf-8")
            time.sleep(0.02)
            (ac.slot_home(1) / "codex/auth.json").write_text('{"refreshed": 1}', encoding="utf-8")
            assert ac.profile(1)["status"] == "pending", ac.profile(1)
            lh_k = (config / "refresh.lock").open("a+")
            _fcntl.flock(lh_k, _fcntl.LOCK_EX)
            def studio_finish_k():
                try:
                    time.sleep(0.35)
                    cache(1, 76, week=81, age=0)
                finally:
                    _fcntl.flock(lh_k, _fcntl.LOCK_UN)
                    lh_k.close()
            tk = threading.Thread(target=studio_finish_k, daemon=True)
            tk.start()
            try:
                for _ in range(5):
                    ac.pulse(c_stab)
                    time.sleep(0.04)
            finally:
                tk.join(5)
            wait_usage_idle(c_stab, 1, 2)
            st_k1 = ac.load(c_stab)
            assert st_k1["current"] == 1 and not st_k1["spent"] and not st_k1["holds"], st_k1

            # K2: Live call_model() during the same pending window waits for Studio and stays on slot 1!
            old_sig1b = ac._codex_auth_stamp(ac.slot_home(1))
            (ac.slot_home(1) / ".fh-auto-check").write_text(f"{time.time() - 2.0}\n{old_sig1b}", encoding="utf-8")
            time.sleep(0.02)
            (ac.slot_home(1) / "codex/auth.json").write_text('{"refreshed": 2}', encoding="utf-8")
            assert ac.profile(1)["status"] == "pending"
            lh_k2 = (config / "refresh.lock").open("a+")
            _fcntl.flock(lh_k2, _fcntl.LOCK_EX)
            def studio_finish_k2():
                try:
                    time.sleep(0.3)
                    cache(1, 76, week=81, age=0)
                finally:
                    _fcntl.flock(lh_k2, _fcntl.LOCK_UN)
                    lh_k2.close()
            tk2 = threading.Thread(target=studio_finish_k2, daemon=True)
            tk2.start()
            ag_k = fake_agent(c_stab, 0x617)
            sent_k = []
            ag_k._send_request = lambda tok, kind: sent_k.append(tok) or {"model": "m", "output": []}
            try:
                ag_k.call_model()
            finally:
                tk2.join(5)
            assert sent_k == ["demo_1"] and ac.load(c_stab)["current"] == 1 and not ac.load(c_stab)["holds"], (sent_k, ac.load(c_stab))

            # K3: .limits-link.lock held WITHOUT refresh.lock (fh-slots-json --fresh / fh-status):
            #     both pulse() and call_model() wait on .limits-link.lock WITHOUT holding refresh.lock,
            #     and stay on slot 1!
            old_sig1c = ac._codex_auth_stamp(ac.slot_home(1))
            (ac.slot_home(1) / ".fh-auto-check").write_text(f"{time.time() - 2.0}\n{old_sig1c}", encoding="utf-8")
            time.sleep(0.02)
            (ac.slot_home(1) / "codex/auth.json").write_text('{"refreshed": 22}', encoding="utf-8")
            assert ac.profile(1)["status"] == "pending"
            ll_k3 = (ac.slot_home(1) / ".limits-link.lock").open("a+")
            _fcntl.flock(ll_k3, _fcntl.LOCK_EX)
            menu_lock_free = []
            def cli_fresh_finish():
                try:
                    time.sleep(0.2)
                    # Verify refresh.lock is NOT held while pulse()/call_model() wait on .limits-link.lock!
                    with (config / "refresh.lock").open("a+") as mf:
                        try:
                            _fcntl.flock(mf, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                            menu_lock_free.append(True)
                            _fcntl.flock(mf, _fcntl.LOCK_UN)
                        except BlockingIOError:
                            menu_lock_free.append(False)
                    time.sleep(0.1)
                    cache(1, 76, week=81, age=0)
                finally:
                    _fcntl.flock(ll_k3, _fcntl.LOCK_UN)
                    ll_k3.close()
            tk3 = threading.Thread(target=cli_fresh_finish, daemon=True)
            tk3.start()
            sent_k3b = []
            ag_k._send_request = lambda tok, kind: sent_k3b.append(tok) or {"model": "m", "output": []}
            try:
                ac.pulse(c_stab)
                ag_k.call_model()
            finally:
                tk3.join(5)
            wait_usage_idle(c_stab, 1, 2)
            assert menu_lock_free == [True], "waiting on .limits-link.lock blocked refresh.lock!"
            assert sent_k3b == ["demo_1"] and ac.load(c_stab)["current"] == 1 and not ac.load(c_stab)["holds"], (sent_k3b, ac.load(c_stab))

            # K4: Unlocked refresh.lock + recent <10s stamp + newer codex/auth.json (pending):
            #     fetch_codex_limits ACTUALLY runs ONCE, and a second immediate call with unchanged
            #     codex/auth.json (even if disk cache stayed pending!) IS throttled (no spam!).
            old_sig1d = ac._codex_auth_stamp(ac.slot_home(1))
            (ac.slot_home(1) / ".fh-auto-check").write_text(f"{time.time() - 2.0}\n{old_sig1d}", encoding="utf-8")
            time.sleep(0.02)
            (ac.slot_home(1) / "codex/auth.json").write_text('{"refreshed": 23}', encoding="utf-8")
            assert ac.profile(1)["status"] == "pending"
            probes_k4 = []
            def stay_pending(folder, **kw):
                probes_k4.append(folder)
                return {"state": "error", "checked": time.time(), "stale": True}
            with patch.dict(ac.limits(), fetch_codex_limits=stay_pending):
                ac.refresh(1, key1)
                ac.refresh(1, key1)  # unchanged codex/auth.json -> throttled!
            assert len(probes_k4) == 1, probes_k4
            # Bug 1C check: Studio batch_started 15s ago with checked 1s ago skips redundant Codex probe!
            cache(1, 76, week=81, age=1)
            lc1 = ac.slot_home(1) / "limits-cache.json"
            rec_b = json.loads(lc1.read_bytes())
            rec_b["batch_started"] = time.time() - 15
            ac.atomic(lc1, rec_b)
            with patch.dict(ac.limits(), fetch_codex_limits=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("batch_started defeated checked fast-path"))):
                ac.refresh(1, key1)

            # K5: Genuine permanent pending (refresh does NOT recover ok) STILL switches cleanly to slot 2!
            cache(1, None, "pending")
            cache(2, 73, week=80, age=2)
            sent_k5 = []
            ag_k._send_request = lambda tok, kind: sent_k5.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", lambda n, key: None):
                ag_k.call_model()
            assert sent_k5 == ["demo_2"] and ac.load(c_stab)["current"] == 2 and ac.load(c_stab)["holds"]["1"]["reason"] == "unknown"

            # L. Unlinked skip guard: 5 concurrent workers rotating from exhausted slot 1 while
            #    metered slot 2 is momentarily pending -> ALL 5 dispatch to demo_2, ZERO to demo_4!
            cache(1, 1, week=81, age=2)
            cache(2, 76, week=80, age=2)
            with ac.edit(c_stab) as st:
                st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v, priority="auto")
                st.pop("warm_live", None)
            time.sleep(0.02)
            (ac.slot_home(2) / "codex/auth.json").write_text('{"refreshed": 3}', encoding="utf-8")
            assert ac.profile(2)["status"] == "pending"
            lh_l = (config / "refresh.lock").open("a+")
            _fcntl.flock(lh_l, _fcntl.LOCK_EX)
            def studio_finish_l():
                try:
                    time.sleep(0.3)
                    cache(2, 76, week=80, age=0)
                finally:
                    _fcntl.flock(lh_l, _fcntl.LOCK_UN)
                    lh_l.close()
            tl = threading.Thread(target=studio_finish_l, daemon=True)
            tl.start()
            workers_l = [fake_agent(c_stab, 0x620 + i) for i in range(5)]
            sent_l = []
            for wl in workers_l:
                wl.meta["fh_api_slot"] = 1
                wl._send_request = lambda tok, kind: sent_l.append(tok) or {"model": "m", "output": []}
            try:
                with ThreadPoolExecutor(5) as pool:
                    futs = [pool.submit(wl.call_model) for wl in workers_l]
                    for f in futs:
                        f.result(timeout=5)
            finally:
                tl.join(5)
            st_l = ac.load(c_stab)
            assert sent_l == ["demo_2"] * 5 and st_l["current"] == 2 and 4 not in st_l["spent"], (sent_l, st_l)

            # L2: pulse() rotates 1 -> 4 during pending window, Studio finishes slot 2 BEFORE call_model():
            #     call_model() sees already-ready metered slot 2 and switches without sending on slot 4!
            cache(1, 1, week=81, age=2)
            cache(2, 76, week=80, age=0)
            with ac.edit(c_stab) as st:
                st.update(current=4, spent=[1], holds={"1": {"reason": "five", "since": time.time() - 5, "windows": ["five_hour"]}}, warm=None, order=order_v, priority="auto")
            ag_l2 = fake_agent(c_stab, 0x626)
            ag_l2.meta["fh_api_slot"] = 1
            sent_l2 = []
            ag_l2._send_request = lambda tok, kind: sent_l2.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", side_effect=AssertionError("already-ready slot 2 needs no refresh")):
                ag_l2.call_model()
            assert sent_l2 == ["demo_2"] and ac.load(c_stab)["current"] == 2, (sent_l2, ac.load(c_stab))

            # L3: Already-working unlinked slot 4 (fh_api_slot==4) OR explicit unlinked anchor
            #     (home==4, spent==[]) is NOT hijacked mid-conversation, whereas a new chat on
            #     home==1 that fell through apply_policy to current=4 during pending DOES rescue slot 1/2!
            cache(1, 76, week=81, age=90)
            cache(2, 76, week=80, age=90)
            with ac.edit(c_stab) as st:
                st.update(current=4, spent=[], holds={}, warm=None, order=order_v, priority="auto")
            ag_l3 = fake_agent(c_stab, 0x627)
            ag_l3.meta["fh_api_slot"] = 4
            sent_l3 = []
            ag_l3._send_request = lambda tok, kind: sent_l3.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", side_effect=AssertionError("working unlinked slot must not be hijacked")):
                ag_l3.call_model()
            assert sent_l3 == ["demo_4"] and ac.load(c_stab)["current"] == 4
            # Explicit primary unlinked anchor (home==4, spent==[], no prior fh_api_slot) is also preserved:
            with patch.dict(os.environ, {"FH_SLOT": "4", "FREEHAND_HOME": str(ac.slot_home(4))}):
                ag_l3b = fake_agent(c_stab, 0x630)
                sent_l3b = []
                ag_l3b._send_request = lambda tok, kind: sent_l3b.append(tok) or {"model": "m", "output": []}
                with patch.object(ac, "refresh", side_effect=AssertionError("primary unlinked anchor must not be hijacked")):
                    ag_l3b.call_model()
                assert sent_l3b == ["demo_4"] and ac.load(c_stab)["current"] == 4
            # New chat on home==1 where apply_policy fell through to current=4 (spent==[]) while slot 1 was stale:
            ag_l3c = fake_agent(c_stab, 0x631)
            sent_l3c = []
            ag_l3c._send_request = lambda tok, kind: sent_l3c.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", lambda n, key: cache(n, 76, week=81, age=0)):
                ag_l3c.call_model()
            assert sent_l3c == ["demo_1"] and ac.load(c_stab)["current"] == 1, (sent_l3c, ac.load(c_stab))

            # L4: Expired service_pause on unlinked slot 4 must NOT be hijacked or leave dangling service_pause!
            with ac.edit(c_stab) as st:
                st.update(
                    current=4,
                    spent=[1],
                    holds={"1": {"reason": "five", "since": time.time() - 400, "windows": ["five_hour"]}},
                    service_pause={"slot": 4, "status": 0, "until": time.time() - 10, "key": order_v[2]["key"]},
                    warm=None,
                    order=order_v,
                    priority="auto",
                )
            ag_l4 = fake_agent(c_stab, 0x628)
            ag_l4.meta["fh_api_slot"] = 1
            sent_l4 = []
            ag_l4._send_request = lambda tok, kind: sent_l4.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", side_effect=AssertionError("expired service_pause must recover on original slot")):
                ag_l4.call_model()
            assert sent_l4 == ["demo_4"] and "service_pause" not in ac.load(c_stab), (sent_l4, ac.load(c_stab))

            # L5: Manual priority respects explicit unlinked slot before stale metered slot.
            with ac.edit(c_stab) as st:
                st.update(current=4, spent=[1], holds={}, warm=None, order=[order_v[2], order_v[1]], priority="manual")
            ag_l5 = fake_agent(c_stab, 0x629)
            ag_l5.meta["fh_api_slot"] = 1
            sent_lm = []
            ag_l5._send_request = lambda tok, kind: sent_lm.append(tok) or {"model": "m", "output": []}
            with patch.object(ac, "refresh", side_effect=AssertionError("manual unlinked must not probe later metered slot")):
                ag_l5.call_model()
            assert sent_lm == ["demo_4"]

            # M. Stale warm (warm_live=True) surviving 5h quota reset to 100%/80% at age=25s
            #    clears warm and stays on slot 1 without redundant refresh or reason="signal"!
            cache(1, 9, week=80, age=5)
            cache(2, 70, week=80, age=5)
            with ac.edit(c_stab) as st:
                st.update(current=1, spent=[], holds={}, warm=None, warm_windows=[], order=order_v, priority="auto")
                st.pop("warm_live", None)
            st_m1 = ac.step(c_stab)
            assert st_m1["warm"] == 2 and st_m1.get("warm_live") is True
            cache(1, 100, week=80, age=25)
            assert ac._cur_needs_refresh(ac.load(c_stab), 1) == (None, None)
            st_m2 = ac.step(c_stab)
            assert st_m2["current"] == 1 and st_m2["warm"] is None and not st_m2["holds"], st_m2

            # N. Security & threshold invariants: _cur_needs_refresh MUST return None on <=2% 5h,
            #    <=1% week, throttled, banned, disabled, mismatch; symlink/FIFO safe in _codex_auth_stamp & _read_stamp_info.
            with ac.edit(c_stab) as st:
                st.update(current=1, spent=[], holds={}, warm=None, order=order_v, priority="auto")
            for bad_case in [
                lambda: cache(1, 2, week=80, age=25),
                lambda: cache(1, 80, week=1, age=25),
                lambda: cache(1, None, "throttled"),
                lambda: cache(1, None, "banned"),
                lambda: cache(1, None, "mismatch"),
            ]:
                bad_case()
                assert ac._cur_needs_refresh(ac.load(c_stab), 1) == (None, None)
            dis_m = ac.slot_home(1) / ".fh-disabled"
            dis_m.touch()
            try:
                cache(1, 76, week=80, age=75)
                assert ac._cur_needs_refresh(ac.load(c_stab), 1) == (None, None)
            finally:
                dis_m.unlink(missing_ok=True)
            # Symlink & FIFO safety for _codex_auth_stamp and _read_stamp_info
            sym_folder = home / ".sym-slot-test"
            sym_folder.symlink_to(ac.slot_home(1))
            try:
                assert ac._codex_auth_stamp(sym_folder) is None
                assert ac._read_stamp_info(sym_folder) == (0.0, None)
            finally:
                sym_folder.unlink(missing_ok=True)
            fifo_dir = home / ".fifo-slot-test"
            (fifo_dir / "codex").mkdir(parents=True)
            os.mkfifo(fifo_dir / "codex/auth.json")
            os.mkfifo(fifo_dir / ".fh-auto-check")
            try:
                t_sec = time.monotonic()
                assert ac._codex_auth_stamp(fifo_dir) is None
                assert ac._read_stamp_info(fifo_dir) == (0.0, None)
                assert time.monotonic() - t_sec < 0.5
            finally:
                shutil.rmtree(fifo_dir, ignore_errors=True)
        finally:
            (ac.slot_home(1) / "codex/auth.json").write_bytes(orig_codex1)
            (ac.slot_home(2) / "codex/auth.json").write_bytes(orig_codex2)
            cache(1, 80, week=80, age=0)
            cache(2, 80, week=80, age=0)
            (ac.slot_home(1) / ".fh-auto-check").unlink(missing_ok=True)
            (ac.slot_home(2) / ".fh-auto-check").unlink(missing_ok=True)

        print("PASS: verified_only 20-70% stability, TTL vs low-water guard, no unknown 5m lockout, cache revival (step+waiting), warm signal pre-refresh, lock-skip stamp safety, short retry, pending/codex-auth-refresh + .limits-link.lock immunity, 5-worker unlinked skip guard, warm-reset clear, real quota still guarded")

    regression_meter_stability()


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory(prefix="fh-autoroute-") as tmp,
        patch("socket.socket.connect", side_effect=AssertionError("network")),
    ):
        run(Path(tmp))
