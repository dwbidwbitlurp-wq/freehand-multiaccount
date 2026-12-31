"""A completely separate temporary profile + a synthetic chat, never the active Chrome."""

import json
import os
import re
import shutil
import struct
import runpy
import subprocess
import tempfile
import threading
import time
from pathlib import Path

linux = not shutil.which("cmd.exe")
chrome = os.environ.get("CHROME_EXE", shutil.which("chromium") if linux else "/mnt/c/Program Files/Google/Chrome/Application/chrome.exe")
if linux:
    base = Path(tempfile.gettempdir())
else:
    win_temp = subprocess.check_output(["cmd.exe", "/d", "/c", "echo %TEMP%"], text=True).strip().splitlines()[-1]
    base = Path(subprocess.check_output(["wslpath", "-u", win_temp], text=True).strip())
serve = os.environ.get("FH_AUTO_SERVE") == "1"
preview = os.environ.get("FH_AUTO_PREVIEW")
preview_arg = None
if preview:
    output = Path(preview).resolve()
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Choose a new screenshot path: {output}")
    if not output.parent.is_dir():
        raise FileNotFoundError(f"Screenshot output directory does not exist: {output.parent}")
    preview = str(output)
    # Chrome.exe is a Windows process even when launched from WSL.
    preview_arg = preview if linux else subprocess.check_output(
        ["wslpath", "-w", preview], text=True
    ).strip()
lang=os.environ.get('FH_PREVIEW_LANG','ru') if preview else 'ru'
screen=os.environ.get('FH_PREVIEW_SCREEN','auto')
root = Path(__file__).resolve().parents[1] / "wsl/agents"
with (
    tempfile.TemporaryDirectory(prefix="fh-test-ui-") as tmp,
    tempfile.TemporaryDirectory(prefix="fh-test-ui-", dir=base, ignore_cleanup_errors=True) as ct,
):
    h = Path(tmp)
    os.chdir(h)
    work = h / "demo"
    work.mkdir()
    slot = h / ".freehand-1"
    slot.mkdir()
    conf = h / ".config/freehand-multi"
    conf.mkdir(parents=True)
    (conf / "config.env").write_text("FH_SLOT_COUNT=2\n")
    winprofile = ct if linux else subprocess.check_output(["wslpath", "-w", ct], text=True).strip()
    for key in list(os.environ):
        if key.startswith(("FH_", "FREEHAND_", "OPENAI_", "CODEX_", "ANTHROPIC_", "BROWSER")):
            os.environ.pop(key)
    os.environ.update(
        HOME=tmp,
        XDG_CONFIG_HOME=str(h / ".config"),
        FH_SLOT="1",
        FREEHAND_HOME=str(slot),
        FH_CHAT_MODE="Shared",
    )
    from freehand import server, session, ui
    ui.offered_models = lambda cfg: ['mock', 'mock-alias']
    from freehand.runtime.agent import Agent

    runpy.run_path(str(root.parent / "studio.py"))["install"]()

    for n in (1, 2):
        folder = h / f".freehand-{n}"
        folder.mkdir(exist_ok=True)
        (folder / "config.json").write_text(
            json.dumps(
                {
                    "model": "mock",
                    "provider": "openai-chat",
                    "auth": "none",
                    "api_base": "http://127.0.0.1:1/v1",
                    "auto_titles": False,
                    "projects": {str(work): "trusted"},
                }
            )
        )
    target = h / ".freehand-2/sessions"
    d = session.create(work, interactive=True, web=True)
    session.set_title(d, "TEST_CHAT_A")
    question,answer='TEST_QUESTION','TEST_REPLY'
    if preview:
        question,answer=(('Что осталось перед релизом?', 'Проверки пройдены. Осталось собрать пакет и проверить установку на чистой системе.') if lang=='ru' else ('What is left before the release?', 'All checks passed. Next, build the package and verify installation on a clean system.'))
    agent = Agent(d)
    agent.log_to_stderr = False
    agent.start()
    with agent._session_lock():
        agent.items = [
            {"role": "user", "content": question},
            {"role": "assistant", "content": answer},
        ]
        agent.journal("user", text=question, ts=1700000000)
        agent.journal("assistant", text=answer, ts=1700000004)
        agent.meta.update(turn=1, status="idle")
        agent.save_transcript()
        agent.save_meta()
    runpy.run_path(str(root / "freehand-web.py"))["enable"]()
    # Synthetic local profiles only; no live quota or login requests.
    import auto_chat
    auto_chat.supported = lambda cfg: True
    auto_chat.auth.Store.access_token = lambda self, *args, **kwargs: 'demo'
    auto_chat.auth.list_models = lambda token: [{'slug':'mock'}, {'slug':'mock-alias'}]
    sample_time=int(time.time())
    def demo_quota(n):
        hours,week={1:(None,None),2:(95,80),3:(100,14),4:(47,23),5:(1,14),6:(95,1),7:(None,None)}[n]
        return dict(n=n,key=str(n),left=min(hours,week) if hours is not None else None,
                    five_hour=hours,week=week,signal=hours is not None,checked=0,
                    resets={'five_hour':sample_time+{3:7200,4:3600}.get(n,12200), 'week':sample_time+(8000 if n==6 else 18000)} if hours is not None else {},
                    status='ok' if hours is not None else 'signed_out' if n==7 else 'unlinked',
                    linked=hours is not None,blocked=n==7)
    auto_chat.profile = demo_quota
    auto_chat.slots = lambda: range(1,8)
    from types import SimpleNamespace
    from unittest.mock import patch
    mock_ctrl=SimpleNamespace(dir=h,agent=SimpleNamespace(cfg={}),busy=True,_studio_wire=None)
    handler=SimpleNamespace(hub=SimpleNamespace(controllers={'test':mock_ctrl}))
    def meter():return server.Handler.post(handler,['api','fh-plan-cache'],{'id':'test','slot':7})
    state={'mode':'off','current':3,'order':[dict(n=n,key=str(n)) for n in (1,2,3)]}
    with patch.object(auto_chat,'shared',return_value=True),patch.object(auto_chat,'_raw_load',return_value=state), \
          patch.object(auto_chat,'refresh',side_effect=AssertionError('No provider calls')):
        assert meter()['slot']==1 and not meter()['windows']
        state['mode']='auto'
        assert meter()['slot']==3 and meter()['windows'][0]['used_percent']==0
        mock_ctrl._studio_wire={'live':True,'api_slot':2}
        assert meter()['slot']==2 and meter()['windows'][0]['used_percent']==5
        assert set(meter())=={'slot','plan','state','windows'}
        state['order'][1]['key']='account changed'
        assert not meter()['windows']
        state['mode']='off';assert meter()['slot']==1
    print('PASS local plan: window, Auto route, live wire, missing and changed identity')
    # Different conversations with the same title, one pinned, one ordinary.
    a = session.create(work, interactive=True, web=True)
    session.set_title(a, "TEST_CHAT_A")
    other = Agent(a)
    other.log_to_stderr = False
    other.start()
    with other._session_lock():
        other.items = [{"role": "user", "content": "OTHER_QUESTION"}]
        other.journal("user", text="OTHER_QUESTION", ts=1700000010)
        other.journal("interrupt", ts=1700000020)
        other.meta.update(turn=1, status="idle")
        other.save_transcript()
        other.save_meta()
    info = json.loads((h / ".freehand-shared/sessions" / d.name / "session.json").read_text())
    info["pinned"] = True
    (h / ".freehand-shared/sessions" / d.name / "session.json").write_text(json.dumps(info))
    jobs = slot / "fh-workers" / d.name / "agents/demo"
    jobs.mkdir(parents=True)
    (jobs / "job.json").write_text(
        json.dumps(
            {
                "title": "CHECK_TASK",
                "started": time.time() - 1,
                "ended": time.time(),
                "state": "done",
                "reply": "CHECK_RESULT",
                **({} if preview else {"round": 2}),
            }
        )
    )
    if not preview:
        (jobs / "rounds.json").write_text(
            json.dumps(
                [
                    {
                        "round": 1,
                        "title": "ROUND_ONE_TITLE",
                        "task": "ROUND_ONE_TASK",
                        "state": "done",
                        "started": time.time() - 95,
                        "ended": time.time() - 35,
                        "reply": "ROUND_ONE_REPLY",
                    }
                ]
            )
        )
    (jobs / "activity.json").write_text(
        json.dumps({"model": "mock-model", "reported_model":"mock-snapshot", "effort": "xhigh", "events": ["PUBLIC_STEP"]})
    )
    (jobs / "request.txt").write_text("CHECK_TASK")
    # Draw a second slot's view of a first slot helper, use only a temporary profile.
    os.environ.update(FH_SLOT="2", FREEHAND_HOME=str(h / ".freehand-2"))
    if preview:
        (conf/'ui-language').write_text(lang)
        ru=lang=='ru'
        for entry,label in [(d,'Релиз приложения' if ru else 'Release checklist'),(a,'Обзор проекта' if ru else 'Project overview')]:
            folder=h/'.freehand-shared/sessions'/entry.name
            session.set_title(folder,label)
        for f in jobs.iterdir():
            if f.is_file():f.write_text(f.read_text().replace('CHECK_TASK','Проверить сборку' if ru else 'Verify the release build').replace('CHECK_RESULT','Проверки пройдены.' if ru else 'All checks passed.').replace('PUBLIC_STEP','Тесты' if ru else 'Tests').replace('mock-snapshot','gpt-6.3-astra').replace('mock-model','gpt-6.3-astra'))
    page, mime = server.STATIC["/app.js"]
    assert page.count(b"// fh-fast-history:") == 1 and b"view.paced" not in page
    base_page = page
    page += r"""
window.addEventListener('load',async()=>{
 let step=0, realState, savedState, folCount=0, pickerSaved=false;
 const originalFetch=window.fetch;
 let autoPoll, pollId, injectReading=false, reads=0, checks=0, routeSaves=0;
 const startTimer=window.setInterval.bind(window),clearTimer=window.clearInterval.bind(window);
 window.setInterval=(cb,ms,...a)=>{
   const id=startTimer(cb,ms,...a);
   if(ms===10000&&cb.name==='refresh'){autoPoll=cb;pollId=id;}
   return id;
 };
 window.clearInterval=id=>{if(id===pollId){autoPoll=null;pollId=null;}clearTimer(id);};
 let failNext=false;
 window.fetch=(url,...args)=>{
   if(String(url).endsWith('/fh-auto')&&JSON.parse(args[0].body).action==='save')routeSaves++;
   if(String(url).endsWith('/fh-auto')&&JSON.parse(args[0].body).action==='check_now'){
     checks++;
     return Promise.resolve(new Response(JSON.stringify({...view.state.fh_auto,manual_until:Date.now()/1000+60}),{headers:{'Content-Type':'application/json'}}));
   }
   if(injectReading && String(url).endsWith('/fh-auto') && JSON.parse(args[0].body).action==='get'){
     reads++;
     return originalFetch(url,...args).then(async response=>{
       const body=await response.json();
       if(!Array.isArray(body.rows))throw Error('missing auto rows');
       body.rows.find(r=>r.n===3).five_hour=96;
       body.retryable=[1];
       return new Response(JSON.stringify(body),{headers:{'Content-Type':'application/json'}});
     });
   }
   if (String(url).endsWith('/fh-recover')) {
     const body=JSON.parse(args[0].body);
     if (body.kind!=='after' || body.source!==2 || body.text!=='FOLLOW_TEXT')throw Error('wrong transfer');
     folCount++;
     return Promise.resolve(new Response(JSON.stringify({result:'started'}),{headers:{'Content-Type':'application/json'}}));
   }
   if(String(url).endsWith('/fh-helper-model') && JSON.parse(args[0].body).action==='set')pickerSaved=true;
   if(failNext && String(url).includes('/api/fh-agents')){
     failNext=false;return Promise.reject(new Error('Simulated temporary error'));
   }
   return originalFetch(url,...args);
 };
 function pointer(b,kind,to=null){b.dispatchEvent(new PointerEvent(kind,{bubbles:true,pointerType:'mouse',relatedTarget:to}));}
 window.addEventListener('error',e=>{clearInterval(check);document.body.dataset.test=String(step)+' '+e.message;});
 const check=setInterval(()=>{
  const q=(sel)=>document.querySelector(sel), btn=q('.fh-launch'), menu=q('.workspace-menu');
  const mini=q('#fh-peek'), row=q('.fh-mini-row'), pinned=q('#pinned-list .row');
  if(step===0 && pinned && document.querySelectorAll('#sessions .fh-name-tag').length===2 &&
      document.querySelectorAll('#sessions [data-menu^="session:"]').length===2){pinned.click();step++;}
  else if(step===1 && view.session && btn && !btn.hidden && q('.fh-context') && view.state?.id===view.session){
    const stamp=q('#log .you time.fh-event-time');
    if (!stamp || stamp.dateTime!==new Date(1700000000000).toISOString() ||
        stamp.textContent!==clockTime(1700000000000) || !stamp.title || !q('#hint').hidden ||
        !q('#log .you .back') || q('#log .you .text').textContent!=='TEST_QUESTION' ||
        document.querySelectorAll('#log .say .foot time').length!==1)return;
    if(matchMedia('(hover: hover) and (pointer: fine)').matches &&
       [stamp.parentNode,q('#log .say .foot')].some(n=>getComputedStyle(n).opacity!=='0'))return;
    const testRow={id:'fh-test-row',title:'Test',updated:0,busy:true,fhAutoWorking:true};
    const testBadge=sessionRow(testRow,'');q('#sessions').append(testBadge);
    const marked=testBadge.querySelector('.working.fh-auto-running');
    if(!marked || marked.title!=='Авто · в работе'||getComputedStyle(marked,'::after').content==='none'||
      sessionRow({...testRow,busy:false},'').querySelector('.fh-auto-running')||
      sessionRow({...testRow,fhAutoWorking:false},'').querySelector('.fh-auto-running'))throw Error('Auto sidebar badge');
    testBadge.remove();
    const plain=sessionRow({...testRow,fhAutoWorking:false},'');q('#sessions').append(plain);
    if(plain.querySelector('.working')?.title!=='working'||getComputedStyle(plain.querySelector('.working'),'::after').content!=='none')throw Error('Auto off must restore native dot');
    plain.remove();
    const old=view.state;
    const running={...old,model:'gpt-6.3-astra',efforts:['low','medium','high','xhigh'],busy:true,
       reasoning_effort:'high',pending:{reasoning_effort:'xhigh'}};
    setState(running);q('#model').click();
    const select=x=>q('.studio-fast [data-level="'+x+'"]');
    if(!select('high') || q('.studio-fast-head > .i') || q('.studio-fast .persistent'))throw Error('icons');
    const wire={model:running.model,sent:'high',live:true};
    const draw=(w,id=old.id)=>show({type:'studio_wire',id,wire:w});
    draw(wire);
    if(select('high').dataset.studioWire!=='live'||select('xhigh').getAttribute('aria-pressed')!=='true'||
      !q('.studio-wire-info').textContent.includes('После завершения: xhigh'))throw Error('pending');
    if(q('#model').hasAttribute('data-studio-wire') || getComputedStyle(q('#model'),'::before').content!=='none')throw Error('dot on composer');
    const color=getComputedStyle(select('high'),'::before').backgroundColor;
    if(!color || color==='rgba(0, 0, 0, 0)')throw Error('live dot');
    draw({...wire,api_slot:3});
    if(q('#fh-auto').textContent!=='Окно #2 · API #3')throw Error('wrong live profile');
    draw({...wire,live:false,api_slot:3});
    if(q('#fh-auto').textContent.includes('API #3'))throw Error('last call shown as live');
    draw({...wire,reported:'medium'});
    if(select('high').dataset.studioWire||select('medium').dataset.studioWire!=='live'||
      !q('.studio-wire-info').textContent.includes('Ответ API: medium'))throw Error('response');
    draw({...wire,sent:'low'},'other-chat');
    if(!select('medium').dataset.studioWire)throw Error('other chat');
    draw({...wire,live:false});
    if(select('high').dataset.studioWire!=='last'||!q('.studio-wire-info').textContent.includes('Последний'))throw Error('between calls');
    draw({...wire,sent:null});
    if(q('.studio-controls [data-studio-wire="live"]')||!q('.studio-wire-info').textContent.includes('не задан'))throw Error('missing');
    draw({...wire,model:'another-model'});
    if(q('.studio-controls [data-studio-wire="live"]'))throw Error('wrong model');
    draw(wire);closeMenus();setState(old);studioPaintWire();
    if(q('#model').dataset.studioWire)throw Error('idle');

    setState({...old,context_tokens:121000,context_window:200000,fh_action:{kind:'resume',revision:'synthetic'}});
    const ring=q('.fh-context');
    ring.click();
    if(!ring.offsetWidth || getComputedStyle(ring,'::before').content==='none' || ring.innerText.trim() ||
       !ring.title.includes('60%') || ring.getAttribute('aria-label')!==ring.title)throw Error('context ring');
    const dialog=q('.fh-context-dialog[open]');
    if(!dialog || dialog.querySelector('.fh-pulse-line') || !dialog.textContent.includes('60%') ||
        !dialog.textContent.replace(/\s/g,'').includes('79000'))return;
    dialog.querySelector('.btn').click();q('.fh-sound-options').click();
    const sound=q('.fh-audio-dialog[open]');
    if(!sound || sound.querySelectorAll('input').length!==3 || sound.querySelector('.fh-demos,.fh-track') ||
        sound.querySelector('input[type=range]').value!=='80' || sound.querySelectorAll('input')[1].checked)return;
    sound.querySelector('.btn').click();
    if(!q('#send').hidden||q('#fh-recover').hidden||!q('#fh-recover').textContent.includes('безопасно'))return;
    q('#input').value='KEEP_DRAFT'; drawSendButton();
    if(q('#send').hidden||!q('#fh-recover').hidden)return;
    q('#input').value=''; setState({...old,elsewhere:true,fh_action:{kind:'transfer',source:2,revision:'synthetic'}});
    if(q('#fh-recover').hidden||q('#fh-recover').textContent!=='Настроить авто')return;
    savedState=old;
    q('#input').value='FOLLOW_TEXT';grow();
    if(q('#fh-recover').textContent!=='После ответа')throw Error('follow action');
    q('#fh-recover').click();step=100;
  } else if(step===100 && q('dialog[open] .ink')){q('dialog[open] .ink').click();step++;}
  else if(step===101 && fhFollow){
    q('#fh-recover').click();if(fhFollow||folCount||q('#input').value!=='FOLLOW_TEXT')throw Error('cancel follow-up');
    q('#fh-recover').click();step++;
  }else if(step===102 && q('dialog[open] .ink')){q('dialog[open] .ink').click();step++;}
  else if(step===103 && fhFollow){
    setState({...savedState,fh_action:{kind:'resume',revision:'error'}});step++;
  }else if(step===104 && !fhFollow){
    if(folCount||q('#input').value!=='FOLLOW_TEXT')throw Error('failed owner sent text');
    setState({...savedState,elsewhere:true,fh_action:{kind:'transfer',source:2,revision:'synthetic2'}});
    q('#fh-recover').click();step++;
  }else if(step===105 && q('dialog[open] .ink')){q('dialog[open] .ink').click();step++;}
  else if(step===106 && fhFollow){setState(savedState);step++;}
  else if(step===107 && !fhMoving && folCount===1){
    if(q('#input').value!=='' || !q('#fh-recover').hidden||q('#send').hidden)throw Error('draft not sent');
    step=1;
    if(q('.fh-sound')?.getAttribute('aria-pressed')!=='true')return;
    pointer(btn,'pointerover');step++;
  }
  else if(step===2 && mini && row && mini.textContent.includes('demo')){
    if(!row.querySelector('time.fh-started')?.dateTime || !row.querySelector('time.fh-started').textContent.includes('Вызов'))throw Error('no launch time');
    const r=mini.getBoundingClientRect();if(r.left<0||r.right>innerWidth||r.bottom>innerHeight)return;
    pointer(btn,'pointerout',mini);pointer(mini,'pointerenter',btn);step++;
  } else if(step===3 && row){failNext=true;fhUpdate(true);step++;}
  else if(step===4 && mini?.textContent.includes('Повторить')){mini.querySelector('button').click();step++;}
  else if(step===5 && row && mini.textContent.includes('demo')){document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true}));step++;}
  else if(step===6 && !mini){pointer(menu,'pointerover');step++;}
  else if(step===7){
    if(mini || fhPending || fhTrigger({target:menu}))return;
    pointer(menu,'pointerdown');menu.click();step++;
  }
  else if(step===8 && q('.workspace-overview .overview-terminal')){
    const item=q('.workspace-overview .fh-overview-agents');
    if(mini || !item?.querySelector('.fh-flower') || !item.textContent.includes('Готово · 1'))return;
    if(!fhReceipts.get(view.session)?.[0])return;
    item.click();step++;
  }
  else if(step===9 && q('.fh-job .fh-report')){
    if(q('.fh-agents').scrollWidth>q('.fh-agents').clientWidth+1 || !q('.fh-job .fh-flower') ||
        q('.fh-job .fh-round')?.textContent!=='Раунд 2' ||
        q('.fh-job .fh-model').textContent!=='API: mock-snapshot' || !q('.fh-job .fh-model').title.includes('mock-model') || q('.fh-job .fh-effort').textContent!=='Extra High')return;
    const root=document.documentElement, winter=root.hasAttribute('data-winter');
    const css=selector=>getComputedStyle(q(selector));
    for(const snow of [true,false]){
      root.toggleAttribute('data-winter',snow);
      if(['#head','#drawer > header'].some(s=>css(s).backgroundColor!==css('#side').backgroundColor))
        throw Error('inconsistent header backgrounds');
    }
    root.toggleAttribute('data-winter',winter);
    if(matchMedia('(width > 760px)').matches && (css('#drawer-body').borderLeftWidth!=='1px' ||
       ['#log','#dock'].some(s=>css(s).borderRightWidth!=='0px')))throw Error('drawer divider');
    if(!q('.fh-job time.fh-started')?.dateTime)throw Error('missing launch time in drawer');
    const summary=q('.fh-job summary');summary.click();summary.focus();
    const job=fhLast.data.agents[0];
    fhOpen.render({agents:[{...job,task:'A'.repeat(320),model:'m'.repeat(80),seconds:20}],slot:2},0);
    if(!q('.fh-stats').open || document.activeElement!==q('.fh-job summary') ||
       q('.fh-agents').scrollWidth>q('.fh-agents').clientWidth+1)return;
    fhOpen.render(fhLast.data,0);
    if (q('#fh-auto').hidden)throw Error('no auto button');
    q('#fh-auto').click();step=300;
  }else if(step===300 && q('dialog[open] .fh-route-line')){
    const getOrder=()=>[...document.querySelectorAll('.fh-route-line')].map(r=>r.dataset.slot).join(',');
    if(q('.fh-route-primary').dataset.slot!=='2'||getOrder()!=='3,4,1,6,5,7')throw Error('default order '+getOrder());
    const dlg=q('dialog.fh-routing'),guide=q('.fh-route-guide');
    if(!guide||guide.open||!q('.fh-route-close')||q('.fh-route-actions .ink').disabled||q('.fh-route-advanced').open||q('.fh-auto-card').dataset.mode==='auto')throw Error('default UI');
    const visible=n=>n&&n.getBoundingClientRect().height>0;
    const visibleActions=[...dlg.querySelectorAll('.fh-route-actions button')].filter(visible);
    if(visibleActions.length!==1||visibleActions[0].textContent!=='Включить авто'||visible(q('.fh-route-primary'))||visible(q('.fh-order'))||visible(q('.fh-route-state'))||visible(q('.fh-auto-consent'))||!q('.fh-auto-cardinfo').textContent.includes('Проверка каждые 5 мин'))throw Error('compact Auto default');
    if(q('.fh-route-advanced summary').textContent!=='Подробнее')throw Error('disclosure');
    q('.fh-route-advanced').querySelector('summary').click();
    for (const width of [320,390,490]) {
      dlg.style.width=width+'px';
      for(const node of [dlg,q('.fh-order'),q('.fh-route-actions'),q('.fh-route-top')])
        if(node.scrollWidth>node.clientWidth+1)throw Error('overflow '+width+' '+node.className);
    }
    dlg.style.removeProperty('width');
    guide.querySelector('summary').click();if(!guide.open||!guide.textContent.includes('2% → 1%'))throw Error('help');
    guide.querySelector('summary').click();
    const all=q('#fh-check-all'),cycle=q('#fh-wait-reset');
    if(!all||!all.checked||!cycle||!cycle.checked||q('.fh-interval').disabled||q('.fh-interval').value!=='5')throw Error('wrong defaults');
    if(q('.fh-sequence').textContent!=='#3 → #4 → #1'||q('.fh-waiting').textContent!=='Мало лимита: #6 → #5')throw Error('select all');
    if(!q('.fh-route-line[data-slot="1"] .fh-was').textContent.includes('Без счётчика')||q('.fh-sequence').textContent.includes('#7'))throw Error('unlinked vs signed out');
    all.click();if(q('.fh-interval').disabled||q('.fh-route-actions .ink').disabled)throw Error('cycle without reserves');
    q('.fh-interval').value='10';q('.fh-sort[data-key="five_hour_reset"]').click();
    if(getOrder()!=='4,3,6,5,1,7'||!q('.fh-reset')?.title.includes('Сброс'))throw Error('reset order '+getOrder());
    const third=q('.fh-route-line[data-slot="3"]');
    if(third.querySelector('[data-limit="five_hour"]').textContent!=='100%' || third.querySelector('[data-limit="week"]').textContent!=='14%')throw Error('wrong windows');
    if(q('.fh-order').scrollWidth>q('.fh-order').clientWidth+1)throw Error('overflow');
    q('.fh-sort[data-key="week"]').click();
    if(getOrder()!=='4,3,5,6,1,7')throw Error('week order '+getOrder());
    if(q('.fh-route-line[data-slot="2"]'))throw Error('primary in reserve list');
    const b=q('.fh-route-line[data-slot="1"] input');
    if(b.checked||q('.fh-route-line[data-slot="7"] input').disabled)throw Error('temporary error not selectable');
    const moveUp=n=>q(`.fh-route-line[data-slot="${n}"] .fh-move`).click();
    moveUp(1);moveUp(6);moveUp(7);
    if(getOrder()!=='4,3,5,6,7,1')throw Error('disabled when waiting '+getOrder());
    q('.fh-sort[data-key="week"]').click();
    b.click();q('.fh-route-line[data-slot="3"] input').click();q('.fh-route-line[data-slot="4"] input').click();
    q('.fh-route-line[data-slot="3"] button').click();
    if(getOrder()!=='3,4,5,6,7,1'||q('.fh-sequence').textContent!=='#3 → #4 → #1')throw Error('manual order');
    q('.fh-route-line[data-slot="4"] input').click();
    if(q('.fh-sequence').textContent!=='#3 → #1')throw Error('unknown last');
    all.click();if(!all.checked||!q('.fh-route-line[data-slot="6"] input').checked)throw Error('low-week slot not selected');
    q('.fh-route-actions .ink').click();step++;
  }else if(step===301 && q('#fh-auto').textContent.includes('#2')){
    if(!q('#fh-auto .fh-auto-glow'))throw Error('glow');q('#fh-auto').click();step++;
  }else if(step===302 && q('dialog[open] .fh-route-line')){
    if(q('.fh-auto-card').dataset.mode!=='auto'||q('.fh-route-advanced').open||q('.fh-route-primary').getBoundingClientRect().height||q('.fh-auto-power').textContent!=='Выключить авто'||!q('.fh-auto-cardinfo').textContent.includes('Проверка каждые 10 мин'))throw Error('confirmed state / compact Auto');
    q('.fh-route-advanced summary').click();
    if(q('.fh-route-primary').dataset.slot!=='2'||q('.fh-route-line').dataset.slot!=='3'||!q('.fh-route-line input').checked||q('.fh-sequence').textContent!=='#3 → #4 → #1')throw Error('auto not saved');
    if(!q('#fh-wait-reset').checked||q('.fh-interval').value!=='10'||!q('#fh-check-all').checked||!q('.fh-route-line[data-slot="6"] input').checked||!q('.fh-waiting').textContent.includes('#6'))throw Error('all not persisted');
    if(!q('.fh-route-line[data-slot="7"] input').checked)throw Error('failed meter deselected');
    if(!autoPoll)throw Error('no cache reader');
    const b=q('.fh-route-line[data-slot="1"] input');b.click();b.focus();window.testRow=b;
    injectReading=true;step=390;autoPoll();autoPoll();
  }else if(step===390 && q('.fh-route-line[data-slot="3"] [data-limit="five_hour"]')?.textContent==='96%'){
    const b=q('.fh-route-line[data-slot="1"] input');
    if(reads!==1||b!==window.testRow||b.checked||document.activeElement!==b||!b.parentElement.textContent.includes('Ждёт проверки'))throw Error('cache refresh lost user edits');
    injectReading=false;b.click();
    view.state.fh_auto={...view.state.fh_auto,service_pause:{slot:2,status:403,until:Date.now()/1000+300}};
    window.dispatchEvent(new Event('freehand-state'));
    const warning=q('.fh-route-warning');
    if(warning.hidden||!warning.textContent.includes('403')||!q('#fh-auto').textContent.includes('повтор')||!q('.fh-now').hidden)throw Error('wrong service wait state');
    view.state.fh_auto={...view.state.fh_auto,service_pause:{slot:2,status:429,plan_limit:true,until:Date.now()/1000+300}};
    window.dispatchEvent(new Event('freehand-state'));
    if(warning.hidden||!warning.textContent.includes('Subscription Sharing')||!q('#fh-auto').textContent.includes('Лимит #2')||!q('.fh-now').hidden)throw Error('wrong plan wait state');
    view.state.fh_auto={...view.state.fh_auto,service_pause:null};
    window.dispatchEvent(new Event('freehand-state'));
    if(q('#fh-auto').textContent.includes('повтор'))throw Error('stale service pause');
    view.state.fh_auto={...view.state.fh_auto,current:null,primary:2,next_check:Date.now()/1000+300};
    window.dispatchEvent(new Event('freehand-state'));
    const now=q('.fh-now');if(!now||now.hidden||now.disabled)throw Error('manual control missing');
    now.click();now.click();step=391;
  }else if(step===391&&q('.fh-now')?.textContent.includes('Через')){
    if(checks!==1||!q('.fh-now').disabled)throw Error('manual button debounce');
    view.state.fh_auto={...view.state.fh_auto,current:2,next_check:null};
    window.dispatchEvent(new Event('freehand-state'));
    if(!q('.fh-now').hidden||!q('#fh-auto').textContent.includes('#2'))throw Error('resume event not applied');
    q('.fh-route-close').click();step=304;
  }else if(step===304 && !q('dialog[open]')){
    if(autoPoll||pollId)throw Error('leaking cache reader');
    if(routeSaves!==1||!q('#fh-auto').textContent.includes('#2'))throw Error('close changed route');
    q('#fh-auto').click();step=394;
  }else if(step===394 && q('dialog[open] .fh-off')){
    const original=view.state.fh_auto;
    view.state.fh_auto={...original,version:'different-window-version',mode:'off'};
    window.dispatchEvent(new Event('freehand-state'));
    if(q('.fh-auto-card').dataset.mode==='auto'||!q('.fh-auto-power').disabled||!q('.fh-auto-cardstatus').textContent.includes('изменились'))throw Error('stale state presented as active');
    q('.fh-route-close').click();
    view.state.fh_auto=original;window.dispatchEvent(new Event('freehand-state'));step=395;
  }else if(step===395&&!q('dialog[open]')){
    q('#fh-auto').click();step=305;
  }else if(step===305 && q('dialog[open] .fh-off')){
    q('.fh-route-advanced summary').click();
    const off=q('.fh-routing .fh-off'),save=q('.fh-save');
    if(!save.hidden||off!==off.parentElement.lastElementChild||off.textContent!=='Выключить авто'||q('.fh-routing').textContent.includes('Закрепить'))throw Error('wrong actions');
    if(!getComputedStyle(off).backgroundImage.includes('linear-gradient'))throw Error('confirmed action lacks gradient');
    q('.fh-interval').value='5';q('.fh-interval').dispatchEvent(new Event('change'));
    if(save.hidden||q('.fh-auto-card').dataset.mode==='auto'||!q('.fh-auto-cardstatus').textContent.includes('не сохранены'))throw Error('dirty state must not animate');
    off.click();step=306;
  }else if(step===306&&q('dialog.fh-off-confirm[open]')){
    const rgb=getComputedStyle(q('.fh-off-confirm .fh-off')).backgroundColor.match(/[0-9.]+/g)?.map(Number);
    if(!rgb||!(rgb[0]>rgb[1]*2))throw Error('confirmation is not red');
    q('.fh-off-confirm .fh-cancel').click();step++;
  }else if(step===307&&!q('.fh-off-confirm')&&q('.fh-routing[open]')){
    if(q('.fh-interval').value!=='5'||q('#fh-auto').dataset.mode!=='auto')throw Error('cancel lost changes');
    q('.fh-routing .fh-off').click();step++;
  }else if(step===308&&q('.fh-off-confirm[open]')){
    q('.fh-off-confirm .fh-off').click();step=303;
  }else if(step===303 && q('#fh-auto').textContent==='Авто'){
    q('.fh-picker').click();step=200;
  }else if(step===200 && q('.fh-model-select')){
    const sel=q('.fh-model-select');if(sel.options.length!==3)throw Error('catalog');
    sel.value='mock-alias';q('.fh-agent-dialog .ink').click();step++;
  }else if(step===201 && pickerSaved && !q('dialog[open]')){
    q('.fh-picker').click();step++;
  }else if(step===202 && q('.fh-model-select')?.value==='mock-alias'){
    q('.fh-agent-dialog .btn').click();q('.fh-job .fh-report').click();step=10;
  } else if (step===10 && q('.fh-output')?.textContent.includes('CHECK_RESULT') &&
      q('.fh-agent-dialog .fh-round')?.textContent==='Раунд 2' &&
      q('.fh-rounds summary')?.textContent.includes('Прошлые раунды (1)') &&
      q('.fh-round-item')?.textContent.includes('ROUND_ONE_TASK') &&
      q('.fh-round-item')?.textContent.includes('ROUND_ONE_REPLY') &&
      q('.fh-output')?.textContent.includes('PUBLIC_STEP') && q('.fh-output').textContent.includes('mock-model') && q('.fh-output').textContent.includes('mock-snapshot') && q('.fh-effort')?.title.includes('xhigh') && q('.fh-effort').textContent.includes('Extra High') &&
      q('.fh-job')?.textContent.includes('Профиль #1')){
    q('.fh-agent-dialog .btn').click();
    const next=[...document.querySelectorAll('#sessions .row')].find(n=>n.querySelector('.fh-name-tag') && !n.closest('#pinned-list'));
    if(!next)return;
    realState=view.session;next.click();step++;
  } else if(step===11 && view.session && view.state?.id===view.session && view.session!==realState){
    if(mini || btn.classList.contains('fh-busy') || q('.fh-context').dataset.level!=='unknown')return;
    if(q('#log .receipt time')?.dateTime!==new Date(1700000020000).toISOString())return;
    btn.click();step++;
  } else if(step===12 && q('.fh-empty') && !q('.fh-job') && !q('.fh-agents').textContent.includes('CHECK_TASK')){
    const now=Date.now();
    showEvent({type:'user',text:'LIVE_TEST',n:1});
    showEvent({type:'turn_end',status:'interrupted',summary:''});
    const times=document.querySelectorAll('#log .fh-event-time');
    if(times.length!==4 || Date.parse(times[2].dateTime)<now || !times[3].closest('.receipt'))return;
    drawHistory([{type:'user',text:'NO_TIME',n:0},{type:'turn_end',status:'error',summary:'DEMO',at:1700000030}],false);
    if(q('#log .you time') || q('#log .receipt.err time')?.dateTime!==new Date(1700000030000).toISOString() ||
       !q('#log .receipt .again'))return;
    drawHistory([{type:'text',delta:'first'}, {type:'block_end'}, {type:'text',delta:' second'}, {type:'block_end'}], false);
    if(q('#log .say')?.dataset.raw!=='first second')return;
    drawHistory([],false);
    show({type:'text',delta:'a'});const pendingFrame=view.text.frame;
    show({type:'text',delta:'b'});
    if(pendingFrame===null || pendingFrame!==view.text.frame)return;
    show({type:'block_end'});
    if(q('#log .say')?.dataset.raw!=='ab' || view.text.frame!==null)return;
    clearInterval(check);document.body.dataset.test='ok';return;
  }
  document.body.dataset.test=String(step);
 },100);
});
""".encode()
    if preview or serve:
        # The real web UI, using the same temporary profiles and service stubs.
        # Screenshots only: populate real controls with local, fictional data.
        page = base_page + ('\nconst scene='+json.dumps(screen)+';').encode() + r"""
window.addEventListener('load',()=>{
  const q=s=>document.querySelector(s);
  let stage=0;
  const timer=setInterval(()=>{
    const pinned=q('#pinned-list .row'), auto=q('#fh-auto');
    if(stage===0&&pinned){
      if(scene==='start'){q('#new').click();stage=3;return;}
      pinned.click();stage=1;
    }
    if(stage===1&&auto&&!auto.hidden&&view.state?.id===view.session&&q('#log .say')){
      setState({...view.state,model:'gpt-6.3-astra',service:'ChatGPT plan',efforts:['low','medium','high','xhigh'],reasoning_effort:'high'});
      if(scene==='models')q('#model').click();
      if(scene==='chat')window.freehandPanels.openPanel('agents');
      if(scene==='auto')auto.click();stage=2;
    }
    if(stage===2){
      if(scene==='auto'){
        const details=q('.fh-route-advanced');if(!details)return;details.open=true;
      }else if(scene==='chat'&&!q('.fh-job'))return;
      else if(scene==='models'&&!q('.studio-fast'))return;
      if(!q('#service .quota-ring[data-slot]'))return;
      stage=3;
    }
    if(stage===3){clearInterval(timer);document.body.dataset.test='preview';}
  },100);
});
""".encode()
    server.STATIC["/app.js"] = page, mime

    # A headless --dump-dom waits forever on an SSE stream. Test live events separately.
    def no_stream(handler, *args, **kwargs):
        handler.send_response(204)
        handler.end_headers()

    server.Handler.events = no_stream
    httpd, hub = server.make_server(work)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        if serve:
            print(server.address(httpd, hub), flush=True)
            time.sleep(240)
            raise SystemExit(0)
        # Windows can take a moment to forward a newly-bound WSL loopback port.
        time.sleep(1.2)
        args = [
            chrome,
            "--headless",
            "--user-data-dir=" + winprofile,
            "--disable-background-networking",
            "--no-default-browser-check",
            "--no-first-run",
            "--disable-sync",
            "--disable-extensions",
            "--disable-gpu",
            "--window-size=1280,900",
            "--timeout=14000",
            "--virtual-time-budget=12000",
            *(["--no-sandbox", "--disable-dev-shm-usage"] if linux else []),
            "--dump-dom",
            *(["--screenshot=" + preview_arg] if preview_arg else []),
            server.address(httpd, hub),
        ]
        try:
            # Allow for Windows startup in addition to the browser's own 14s page budget.
            p = subprocess.run(args, capture_output=True, timeout=60)
        except subprocess.TimeoutExpired:
            raise RuntimeError("Test Chrome timed out") from None
        page = p.stdout.decode("utf8", "replace")
        if preview:
            assert p.returncode == 0 and Path(preview).is_file(), p.stderr.decode("utf8", "replace")[-1200:]
            # A browser error page can also produce a PNG. Confirm the actual
            # fixture opened its synthetic Auto dialog before reporting success.
            assert ('Shared · #' in page)==(lang=='en') and 'TEST_QUESTION' not in page
            if screen!='start':assert question in page and answer in page
            assert 'CHECK_TASK' not in page
            assert 'data-test="preview"' in page, "Auto fixture did not render"
            with Path(preview).open("rb") as png:
                header = png.read(24)
            assert len(header) == 24 and header.startswith(b"\x89PNG\r\n\x1a\n") and header[12:16] == b"IHDR", "Invalid screenshot PNG"
            assert all(struct.unpack(">II", header[16:24])), "Empty screenshot dimensions"
            print("Saved actual synthetic web UI screenshot", preview)
            raise SystemExit(0)
        print(
            "Chrome exit",
            p.returncode,
            "length",
            len(page),
            "tested steps",
            re.findall('data-test="([^"]*)"', page)[:1],
            "title",
            re.findall("<title>([^<]*)", page)[:1],
        )
        print("sidebar", "TEST_CHAT_A" in page, "panel inspected", 'data-test="ok"' in page)
        if not page:
            print("Chrome diagnostics:", p.stderr.decode("utf8", "replace")[:220])
        if 'data-test="ok"' not in page:
            print("rendered text:", re.sub("<[^>]+>", " ", page)[-1700:])
            raise AssertionError("Chrome interaction failed")
        print(
            "PASS: Chrome: live effort, response vs pending, idle, 5h / week sorting + manual order + disable, helper picker, request vs API, cancel/error draft, one follow-up, message and stop times, agent overview, read receipts, sound defaults, draft, shared titles, hover, retry, Esc, focus, long labels, report and chat switch."
        )
    finally:
        httpd.shutdown()
        httpd.server_close()
