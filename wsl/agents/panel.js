// Distinguish genuine namesakes without editing their titles, search text or context.
function fhTitleLabels() {
  const groups=new Map(), labels=new Map();
  const rows=[...sessionGroups(view.overview).flatMap(g=>g.sessions),...(view.found?.hits||[])];
  for(const s of rows){
    const title=(s.title||'').replace(/^(?:(?:Из #\d+|Из старого окна) · )+/,'').trim().toLowerCase();
    if(!groups.has(title)) groups.set(title,new Map());
    groups.get(title).set(s.id,s);
  }
  for(const group of groups.values()) if(group.size>1){
    const used=new Set();
    for(const s of group.values()){
      const a=s.id.split('-'), t=a[1]||'', slot=s.fhOrigin?`#${s.fhOrigin} `:'';
      const base=`${slot}${t.slice(0,2)}:${t.slice(2,4)}`;
      labels.set(s.id,used.has(base)?`${base} · ${s.id.slice(-4)}`:base); used.add(base);
    }
  }
  fhTitleLabels.map=labels;
}
function fhDecorateName(node,s){
  const label=fhTitleLabels.map?.get(s.id);
  if(!label)return;
  const tag=el('span','fh-name-tag',label);
  tag.title=`${s.fhOrigin?'Исходный профиль #'+s.fhOrigin+' · ':''}${s.id.slice(6,8)}.${s.id.slice(4,6)}.${s.id.slice(0,4)} · ${s.id.slice(-6)}`;
  node.prepend(tag);
}

const fhJobs=(id,body={})=>api('/api/fh-agents',{id,...body});
const fhState={done:'Готов',running:'Работает',error:'Ошибка',stopped:'Остановлен'};
const fhNum=n=>Number(n||0).toLocaleString('ru-RU');
function fhTime(s){
  return s>=3600?`${Math.floor(s/3600)} ч ${Math.floor(s%3600/60)} мин`:s>=60?`${Math.floor(s/60)} мин ${s%60} с`:`${s} с`;
}
function fhButton(cls,text,action,glyph){
  const b=el('button',cls); b.type='button'; b.onclick=action;
  if(glyph)b.append(icon(glyph)); if(text)b.append(document.createTextNode(text));return b;
}
function fhStatus(a){
  const pill=el('span','fh-status',fhState[a.status]||a.status);pill.dataset.state=a.status;return pill;
}
function fhIcon(a){
  const mark=el('span','fh-symbol');mark.append(icon(a.status==='running'?'activity':a.status==='done'?'check':a.status==='stopped'?'stop':'branch'));return mark;
}
const fhAgentsFrom=guard(async id=>{
  if(view.session!==id)await openSession(id);
  if(view.session===id)window.freehandPanels.openPanel('agents');
});
const fhAction=(sid,a,action)=>fhJobs(sid,{action,slot:a.slot,name:a.name,legacy:a.legacy});
const fhReport=guard(async(sid,a)=>{
  fhDismiss();closeMenus();
  const data=await fhAction(sid,a,'result'); if(sid!==view.session)return;
  await openDialog((box,done)=>{
    const body=el('div','fh-output');body.append(el('h3','','Задача'),el('p','',data.task));
    if(a.events?.length){
      const steps=el('ol');for(const line of a.events)steps.append(el('li','',line));
      body.append(el('h3','','Последние шаги'),steps);
    }
    if(data.reply)body.append(el('h3','','Ответ'),el('p','',data.reply));
    const row=el('div','row');row.append(fhButton('btn ink','Закрыть',()=>done(null)));
    box.append(el('h2','',`${a.name} · #${a.slot}`),body,row);
  });
});

// One in-flight fetch per open chat. Never poll a closed panel or a hidden page.
let fhLast,fhOpen,fhPopup,fhPending,fhLeave,fhAnchor,fhLauncher,fhTimer,fhFocusTimer;
function fhCurrent(){return fhOpen?.node.isConnected && view.drawer==='agents' && fhOpen.sid===view.session;}
function fhLive(){return !!view.session && !document.hidden && (fhCurrent()||!!fhPopup?.isConnected);}
async function fhUpdate(force=false){
  const sid=view.session;if(!sid || document.hidden)return;
  if(!fhLast || fhLast.sid!==sid)fhLast={sid,time:0};
  const state=fhLast;
  clearTimeout(fhTimer);
  try{
    if(force||!state.data||Date.now()-state.time>850){
      if(!state.wait)state.wait=fhJobs(sid).then(data=>{
        data.agents.sort((a,b)=>Number(b.status==='running')-Number(a.status==='running')||b.started-a.started);
        state.data=data;state.time=Date.now();return data;
      }).finally(()=>{state.wait=null;});
      await state.wait;
    }
    if(state!==fhLast || sid!==view.session)return;
    const data=state.data,active=data.agents.filter(a=>a.status==='running').length;
    const hint=document.querySelector('.fh-overview-agents .overview-hint');
    if(hint)hint.textContent=active?`${active} в работе`:String(data.agents.length);
    if(fhLauncher){fhLauncher.classList.toggle('fh-busy',!!active);fhLauncher.setAttribute('aria-label',`Субагенты: ${data.agents.length}, в работе: ${active}`);}
    if(fhCurrent())fhOpen.render(data,active);
    if(fhPopup?.isConnected)fhRenderPreview(data,active);
    clearTimeout(fhTimer);
    if(fhLive() && (active||view.state?.busy||view.state?.elsewhere))fhTimer=setTimeout(()=>fhUpdate(true),1800);
  }catch(err){
    if(sid!==view.session)return;
    if(fhCurrent())fhOpen.note.textContent=err.message;
    if(fhPopup)fhPopup.replaceChildren(el('p','fh-help',err.message));
  }
}
function fhCountAgents(){void fhUpdate();}
function fhAgents(){
  fhDismiss();const sid=view.session,host=el('section','fh-agents');
  const top=el('div','fh-heading'),caption=el('div'),note=el('span','fh-note',sid?'Загрузка…':'Откройте диалог');
  caption.append(el('h3','','Субагенты'),note);
  const refresh=fhButton('icon fh-refresh','',()=>fhUpdate(true),'refresh');
  refresh.title='Обновить';refresh.setAttribute('aria-label','Обновить субагентов');top.append(caption,refresh);
  const list=el('div','fh-list');host.append(top,list);
  openDrawer('agents','Субагенты',[],[host]);
  function card(a){
    const node=el('article','fh-job');node.dataset.status=a.status;
    const heading=el('div','fh-line');heading.append(fhIcon(a),el('strong','fh-name',a.name),fhStatus(a));
    const details=el('div','fh-params');
    const effort=el('span','fh-effort',a.effort?`effort: ${a.effort}`:'effort не передан');
    effort.title=a.wire?'Значение в запросе к модели':'Из сохранённых настроек помощника';
    details.append(el('span','',`Профиль #${a.slot}${a.legacy?' · архив':''}`),el('span','fh-model',a.model||'Freehand'),effort);
    if(!a.wire)effort.append(' · настройка');
    node.append(heading,details,el('p','fh-task',a.task));
    if(a.status==='running'&&a.step){const step=el('div','fh-step');step.append(icon('activity'),el('span','',a.step));node.append(step);}
    const metrics=el('div','fh-metrics');
    for(const [key,val] of [['Время',fhTime(a.seconds)],['Запросы',fhNum(a.calls)],['Команды',fhNum(a.tools)],['Токены',fhNum(a.input+a.output)]]){
      const m=el('div');m.append(el('span','',key),el('b','',val));metrics.append(m);
    }
    const tokens=el('div','fh-usage',`Вход: ${fhNum(a.input)} · Выход: ${fhNum(a.output)}`);
    const controls=el('div','fh-actions');
    const output=fhButton('fh-report',a.status==='running'?'Задача и шаги':'Задача и ответ',()=>fhReport(sid,a));
    output.append(icon('chev'));controls.append(output);
    if(a.status==='running'&&a.local){
      const stop=fhButton('fh-stop','Остановить',guard(async()=>{
        if(await confirmDialog(`Остановить ${a.name}?`,'Другие задачи продолжат работу.','Остановить',{danger:true})){
          await fhAction(sid,a,'stop');stop.disabled=true;stop.textContent='Остановка…';setTimeout(()=>{if(fhLive())fhUpdate(true);},450);
        }
      }),'stop');controls.append(stop);
    }
    node.append(metrics,tokens,controls);return node;
  }
  let previous;
  function render({agents,slot},active){
    note.textContent=agents.length?`${agents.length} всего · ${active} в работе · ${agents.filter(a=>a.status==='done').length} готово`:`Профиль #${slot}`;
    const key=JSON.stringify(agents);if(key===previous)return;previous=key;
    if(!agents.length){
      const empty=el('div','fh-empty');empty.append(icon('branch'),el('strong','','Пока нет субагентов'),el('p','','Здесь будут задачи и результаты помощников этого чата.'),el('code','','/agent Проверь проект'));
      list.replaceChildren(empty);return;
    }
    // Keep an active button and its focus intact as the time counter changes.
    const prior=new Map([...list.querySelectorAll('.fh-job')].map(n=>[n.dataset.key,n]));
    const nodes=agents.map(a=>{
      const id=`${a.slot}:${a.legacy}:${a.name}`, old=prior.get(id),model=JSON.stringify({...a,seconds:0});
      if(old?.dataset.version===model){old.querySelector('.fh-metrics b').textContent=fhTime(a.seconds);return old;}
      const n=card(a);n.dataset.key=id;n.dataset.version=model;return n;
    });
    if(nodes.length===list.children.length && nodes.every((n,i)=>n===list.children[i]))return;
    const focus=document.activeElement,was=focus?.closest('.fh-job')?.dataset.key;
    list.replaceChildren(...nodes);
    if(was)nodes.find(n=>n.dataset.key===was)?.querySelector(focus.classList.contains('fh-stop')?'.fh-stop':'.fh-report')?.focus({preventScroll:true});
  }
  fhOpen={node:host,sid,note,render};void fhUpdate(true);
}

// Non-modal quick view: pointer can cross the gap from the trigger into the preview.
function fhDismiss(){
  clearTimeout(fhPending);clearTimeout(fhLeave);
  fhAnchor?.removeAttribute('aria-describedby');fhAnchor=null;
  fhPopup?.remove();fhPopup=null;
  if(!fhCurrent())clearTimeout(fhTimer);
}
function fhPosition(){
  if(!fhPopup||!fhAnchor?.isConnected)return fhDismiss();
  const box=fhAnchor.getBoundingClientRect(),width=fhPopup.offsetWidth,height=fhPopup.offsetHeight;
  const menu=fhAnchor.closest('.pop'),outside=menu?.getBoundingClientRect();
  let left=box.right-width,top=box.bottom+8;
  if(outside&&outside.left>width+16){left=outside.left-width-8;top=box.top-7;}
  else if(outside)top=outside.bottom+6;
  fhPopup.style.left=Math.max(8,Math.min(left,innerWidth-width-8))+'px';
  fhPopup.style.top=Math.max(8,Math.min(top,innerHeight-height-8))+'px';
}
function fhRenderPreview({agents},busy){
  const sid=view.session,key=JSON.stringify(agents.slice(0,4))+agents.length;
  if(fhPopup._key===key)return;fhPopup._key=key;
  const head=el('div','fh-line');head.append(icon('branch'),el('strong','fh-name','Субагенты'),el('span','fh-note',busy?`${busy} в работе`:`Всего: ${agents.length}`));
  const items=el('div','fh-mini-list');
  for(const a of agents.slice(0,4)){
    const btn=fhButton('fh-mini-row','',()=>fhReport(sid,a)),row=el('span','fh-line');
    row.append(el('strong','fh-name',a.name),fhStatus(a));
    btn.append(row,el('span','fh-mini-task',a.status==='running'&&a.step?a.step:a.task),el('span','fh-note',`#${a.slot} · ${a.model||'Freehand'}${a.effort?' · '+a.effort:''} · ${fhTime(a.seconds)}`));items.append(btn);
  }
  if(!agents.length)items.append(el('p','fh-help','В этом чате помощников пока нет. Для запуска напишите /agent и задачу.'));
  const more=fhButton('fh-more',agents.length>4?`Все субагенты (${agents.length})`:'Открыть панель',()=>{fhDismiss();closeMenus();fhAgentsFrom(sid);});
  more.append(icon('chev'));fhPopup.replaceChildren(head,items,more);fhPosition();
}
function fhLater(){clearTimeout(fhPending);clearTimeout(fhLeave);fhLeave=setTimeout(fhDismiss,190);}
function fhPreview(trigger){
  if(!view.session||document.hidden||document.querySelector('dialog[open]'))return;
  clearTimeout(fhLeave);clearTimeout(fhPending);
  if(fhAnchor===trigger&&fhPopup)return;
  if(fhPopup)fhDismiss();
  const sid=view.session;
  fhPending=setTimeout(()=>{
    if(sid!==view.session||!trigger.isConnected||document.hidden)return;
    fhAnchor=trigger;fhPopup=el('section','fh-preview');fhPopup.id='fh-peek';
    fhPopup.setAttribute('aria-label','Быстрый просмотр субагентов');trigger.setAttribute('aria-describedby','fh-peek');
    fhPopup.append(el('p','fh-help','Загрузка…'));document.body.append(fhPopup);
    fhPopup.onpointerenter=()=>clearTimeout(fhLeave);fhPopup.onpointerleave=fhLater;
    fhPopup.onfocusin=()=>clearTimeout(fhLeave);fhPopup.onfocusout=fhLater;
    fhPosition();void fhUpdate();
  },125);
}
const fhTriggers='.fh-launch,.workspace-menu,.fh-overview-agents,.drawer-tabs [data-panel="agents"]';
function fhTrigger(event){return event.target.closest?.(fhTriggers);}
document.addEventListener('pointerover',e=>{
  const b=fhTrigger(e);if(!b||b.contains(e.relatedTarget)||e.pointerType==='touch')return;
  if(!b.closest('.pop') && document.querySelector('.pop'))return;
  fhPreview(b);
});
document.addEventListener('pointerout',e=>{const b=fhTrigger(e);if(b&&!b.contains(e.relatedTarget))fhLater();});
document.addEventListener('pointerdown',e=>{if(!fhPopup?.contains(e.target))fhDismiss();},true);
document.addEventListener('keydown',e=>{if(e.key==='Escape'&&fhPopup){fhDismiss();e.stopPropagation();}},true);
addEventListener('resize',fhDismiss);addEventListener('blur',fhDismiss);
function fhMount(after){
  fhLauncher=fhButton('icon fh-launch','',()=>{fhDismiss();closeMenus();window.freehandPanels.openPanel('agents');},'branch');
  fhLauncher.setAttribute('aria-label','Субагенты');fhLauncher.hidden=!view.session;after.after(fhLauncher);
}
let fhSession;
addEventListener('freehand-state',()=>{
  if(fhSession!==view.session){
    fhSession=view.session;fhDismiss();fhLast=null;
    if(fhLauncher){fhLauncher.hidden=!view.session;fhLauncher.classList.remove('fh-busy');fhLauncher.setAttribute('aria-label','Субагенты');}
    if(fhOpen?.sid!==view.session)fhOpen=null;
  }
  if(fhLive())void fhUpdate();
});
function fhOnFocus(){
  if(document.hidden){fhDismiss();clearTimeout(fhTimer);return;}
  if(!view.overview)return;
  clearTimeout(fhFocusTimer);fhFocusTimer=setTimeout(()=>{
    loadOverview().catch(()=>{});if(fhLive())void fhUpdate(true);
  },150);
}
addEventListener('focus',fhOnFocus);document.addEventListener('visibilitychange',fhOnFocus);
{
  const badge=el('span','fh-profile','FH_CHAT_LABEL · #FH_ACTIVE_SLOT');
  badge.title='Чаты: FH_CHAT_LABEL. Модель и аккаунт — текущего профиля.';
  document.querySelector('#side .brand-tools')?.prepend(badge);
}
