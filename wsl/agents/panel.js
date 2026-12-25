// Only UI metadata. Never borrow the previous event's clock for an undated history item.
function fhEventTime(parent, event) {
  const ms = event.at ? event.at * 1000 : view.replaying ? 0 : view.clock;
  if (!parent || !Number.isFinite(ms) || ms <= 0 || ms > 8.64e15) return;
  const date = new Date(ms);
  const stamp = el('time', 'fh-event-time', clockTime(ms));
  stamp.dateTime = date.toISOString();
  stamp.title = date.toLocaleString();
  parent.append(stamp);
}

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
const fhState={done:'Готово',running:'В работе',error:'Ошибка',stopped:'Остановлен'};
const fhNum=n=>Number(n||0).toLocaleString('ru-RU');
function fhTime(s){
  return s>=3600?`${Math.floor(s/3600)} ч ${Math.floor(s%3600/60)} мин`:s>=60?`${Math.floor(s/60)} мин ${s%60} с`:`${s} с`;
}
function fhButton(cls,text,action,glyph){
  const b=el('button',cls); b.type='button'; b.onclick=action;
  if(glyph)b.append(icon(glyph)); if(text)b.append(document.createTextNode(text));return b;
}
function fhStatus(a){
  const pill=el('span','fh-status',fhState[a.status]||a.status);
  pill.dataset.state=a.status;
  return pill;
}
function fhRound(a){
  const tag=el('span','fh-round',`Раунд ${a.rounds}`);
  tag.title='Повторный запуск этого агента (контекст прошлых раундов сохранён)';
  return tag;
}
function fhJobKey(a){return `${a.slot}:${a.legacy}:${a.name}:${a.started}`;}
function fhMeta(a){
  const line=el('div','fh-params');
  const slot=el('span','fh-slot',`Профиль #${a.slot}${a.api_slot && a.api_slot!==a.slot?' · API #'+a.api_slot:''}${a.legacy?' · архив':''}`);
  const model=el('span','fh-model',a.reported_model ? `API: ${a.reported_model}` :
    a.model ? `${a.wire?'Запрос':'Настройка'}: ${a.model}` : 'Модель не указана');
  model.title=`Запрос: ${a.request_model || 'нет данных'} · Ответ API: ${a.reported_model || 'нет данных'}`;
  const label=({xhigh:'Extra High',high:'High',medium:'Medium',low:'Low',minimal:'Minimal'})[a.effort] || a.effort;
  line.append(slot,model);
  const effort=el('span','fh-effort',(label || 'Effort —')+(a.wire?'':' · настройка'));
  effort.title=label ? `Усилие: ${a.effort}. `+(a.wire?'Параметр запроса к модели':'Из настроек агента, не подтверждено запросом')
    : 'Уровень не указан';
  line.append(effort);
  return line;
}
// Stable, local rosettes, shared between the overview, drawer and preview.
function fhFlower(a){
  const mark=el('span','fh-flower');
  let hash=a.slot;
  for(const c of a.name)hash=(hash*31+c.charCodeAt(0))>>>0;
  mark.style.color=['#e3a92c','#eb706f','#bf659f','#7a91e6','#37b1c3','#50bd95','#c38bed'][hash%7];
  mark.style.transform=`rotate(${hash%45}deg)`;
  mark.setAttribute('aria-hidden','true');
  return mark;
}
function fhCounts(agents){
  const counts=new Map();
  for(const a of agents)counts.set(a.status,(counts.get(a.status)||0)+1);
  return [...counts].map(([k,n])=>`${fhState[k]||k} · ${n}`).join('   ');
}
function fhOverviewRow(){
  const row=el('span','menu-label','Открыть панель');
  return [row,()=>window.freehandPanels.openPanel('agents'),'fh-overview-agents'];
}
function fhOverview(agents){
  const row=document.querySelector('.fh-overview-agents .menu-label');
  if(!row)return;
  const counts=fhCounts(agents);
  row.replaceChildren(...agents.slice(0,4).map(fhFlower),el('span','',counts || 'Нет задач'));
  row.title=counts;
}
function fhStarted(a){
  const date=new Date(a.started*1000), node=el('time','fh-started');
  if(!Number.isFinite(date.getTime())||!(a.started>0)){node.hidden=true;return node;}
  const clock=date.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
  const day=date.toDateString()===new Date().toDateString()?'':date.toLocaleDateString('ru-RU',{day:'2-digit',month:'2-digit'})+' ';
  node.dateTime=date.toISOString();node.textContent=`Вызов ${day}${clock}`;
  node.title='Вызов: '+date.toLocaleString('ru-RU');return node;
}
function fhAgentTime(a){
  const time=el('span','fh-duration',fhTime(a.seconds));
  time.title=`Начало: ${new Date(a.started*1000).toLocaleString()} · длительность`;
  return time;
}
function fhJobRow(a,sid,mini=false){
  const btn=fhButton(mini?'fh-mini-row':'fh-report','',()=>fhReport(sid,a));
  btn.dataset.key=fhJobKey(a);
  const row=el('span','fh-line');
  row.append(fhTitle(a),...(a.rounds>1?[fhRound(a)]:[]),fhStatus(a),fhAgentTime(a));
  const task=el('span','fh-mini-task',a.status==='running'&&a.step?a.step:a.task);
  task.title=a.task;
  btn.append(fhFlower(a),row,task);
  if(mini)task.prepend(fhStarted(a));
  else {const params=fhMeta(a);params.append(fhStarted(a));btn.append(params);}
  return btn;
}
function fhTitle(a){
  const title=el('strong','fh-name',a.name);title.title=a.name;return title;
}
const fhAgentsFrom=guard(async id=>{
  if(view.session!==id)await openSession(id);
  if(view.session===id)window.freehandPanels.openPanel('agents');
});
const fhAction=(sid,a,action)=>fhJobs(sid,{action,slot:a.slot,name:a.name,legacy:a.legacy});
const fhReport=guard(async(sid,a)=>{
  if(view.session!==sid)return;
  fhDismiss();closeMenus();
  const data=await fhAction(sid,a,'result'); if(sid!==view.session)return;
  await openDialog((box,done)=>{
    const body=el('div','fh-output');body.append(el('h3','','Задача'),el('p','',data.task));
    body.prepend(el('h3','','Последний запрос'),el('p','',
      `Модель в запросе: ${a.request_model || 'нет данных'}\nМодель в ответе API: ${a.reported_model || 'не указана'}\nEffort в запросе: ${a.wire && a.effort || 'не указан'}`));
    if(a.events?.length){
      const steps=el('ol');for(const line of a.events)steps.append(el('li','',line));
      body.append(el('h3','','Последние шаги'),steps);
    }
    if(data.reply)body.append(el('h3','','Ответ'),el('p','',data.reply));
    if(Array.isArray(data.history)&&data.history.length){
      const past=el('details','fh-rounds'),sum=el('summary');
      sum.append(icon('chev'),el('span','',`Прошлые раунды (${data.history.length})`));
      past.append(sum);
      for(const item of [...data.history].reverse()){
        const entry=el('section','fh-round-item');
        const head=el('div','fh-line');
        head.append(el('strong','fh-round-title',`Раунд ${item.round}`),fhStatus(item),...(item.started>0?[fhAgentTime(item)]:[]));
        entry.append(head);
        if(item.started>0){const meta=el('div','fh-params');meta.append(fhStarted(item));entry.append(meta);}
        if(item.task)entry.append(el('h4','','Задача'),el('p','',item.task));
        if(item.reply)entry.append(el('h4','','Ответ'),el('p','',item.reply));
        past.append(entry);
      }
      body.append(past);
    }
    const row=el('div','row');row.append(fhButton('btn ink','Закрыть',()=>done(null)));
    const rounds=Math.max(a.rounds||1,data.rounds||1);
    const title=el('div','fh-line');title.append(fhTitle(a),...(rounds>1?[fhRound({...a,rounds})]:[]),fhStatus(a));
    box.setAttribute('aria-label',`Отчёт агента ${a.name}`);
    const params=fhMeta(a);params.append(fhStarted(a));box.append(title,params,body,row);
  }, 'fh-agent-dialog');
});

// One in-flight fetch per open chat. Never poll a closed panel or a hidden page.
let fhLast,fhOpen,fhPopup,fhPending,fhLeave,fhAnchor,fhLauncher,fhTimer,fhFocusTimer;
function fhCurrent(){
  if(fhOpen && !fhOpen.node.isConnected)fhOpen=null;
  return !!fhOpen && view.drawer==='agents' && fhOpen.sid===view.session;
}
function fhLive(){return !!view.session && !document.hidden && (fhCurrent()||!!fhPopup?.isConnected);}
function fhSchedule(){
  clearTimeout(fhTimer);
  fhTimer=setTimeout(()=>{if(fhLive())void fhUpdate(true);},1800);
}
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
    if(fhLauncher){fhLauncher.classList.toggle('fh-busy',!!active);fhLauncher.setAttribute('aria-label',`Агенты: ${data.agents.length}, в работе: ${active}`);}
    fhOverview(data.agents);
    if(fhCurrent())fhOpen.render(data,active);
    if(fhPopup?.isConnected)fhRenderPreview(data);
    clearTimeout(fhTimer);
    if(fhLive() && (active||atWork(view.state)))fhSchedule();
  }catch(err){
    if(sid!==view.session || state!==fhLast)return;
    state.time=0;
    if(fhCurrent())fhOpen.note.textContent='Не удалось обновить список';
    if(fhPopup){
      // The next response can be identical to the last good one. Never cache an error view.
      fhPopup._key=null;
      const retry=fhButton('fh-more','Повторить',()=>fhUpdate(true),'refresh');
      fhPopup.replaceChildren(el('p','fh-help','Не удалось загрузить агентов'),retry);fhPosition();
    }
  }
}
const fhModelPicker=guard(async sid=>{
  if(!sid||sid!==view.session)return;
  const url=`/api/sessions/${sid}/fh-helper-model`;
  const data=await api(url,{action:'get'});
  if(sid!==view.session)return;
  const choice=await openDialog((box,done)=>{
    const title=el('h3','','Модель новых помощников');
    const select=el('select','fh-model-select');
    select.setAttribute('aria-label',title.textContent);
    select.add(new Option(`Как в чате · ${data.parent}`,''));
    for(const id of data.models)select.add(new Option(id,id));
    if(data.model && !data.models.includes(data.model)){
      const missing=new Option(`${data.model} · нет в каталоге`,data.model);
      missing.disabled=true;select.add(missing);
    }
    select.value=data.model||'';
    const scope=data.shared?'Для этого чата во всех профилях того же сервиса.':'Только для этого чата.';
    const source=data.api_slot?`Каталог OpenAI · #${data.api_slot}. `:'Каталог Freehand. ';
    const hint=el('p','fh-help',source+scope+' Уже запущенные задачи не изменятся. Модель из ответа API видна в отчёте.');
    const row=el('div','row');
    row.append(fhButton('btn','Отмена',()=>done(null)),fhButton('btn ink','Сохранить',()=>done({model:select.value||null})));
    box.setAttribute('aria-label',title.textContent);box.append(title,select,hint,row);
  },'fh-agent-dialog');
  if(!choice||sid!==view.session||choice.model===data.model)return;
  await api(url,{action:'set',model:choice.model});
  if(sid===view.session)toast('Новые помощники: '+(choice.model||'как в чате'));
});
function fhAgents(){
  fhDismiss();
  const sid=view.session,host=el('section','fh-agents');
  const top=el('div','fh-heading'),caption=el('div'),note=el('span','fh-note',sid?'Загружаем задачи…':'Откройте диалог');
  caption.append(note);
  const refresh=fhButton('icon fh-refresh','',()=>fhUpdate(true),'refresh');
  refresh.title='Обновить';refresh.setAttribute('aria-label','Обновить список агентов');
  const picker=fhButton('btn fh-picker','Модель',()=>fhModelPicker(sid));
  picker.title='Выбрать модель новых помощников';picker.disabled=!sid;
  top.append(caption,picker,refresh);
  const list=el('div','fh-list');host.append(top,list);
  openDrawer('agents','Агенты',[],[host]);
  function card(a){
    const node=el('article','fh-job');node.dataset.status=a.status;
    node.append(fhJobRow(a,sid));
    const stats=el('details','fh-stats'),summary=el('summary');
    summary.append(icon('chev'),el('span','',`Токены: ${fhNum(a.input+a.output)}`));
    const metrics=el('dl','fh-metrics');
    for(const [label,value] of [['Вход',a.input],['Выход',a.output],['Запросы',a.calls],['Команды',a.tools]]){
      metrics.append(el('dt','',label),el('dd','',fhNum(value)));
    }
    stats.append(summary,metrics);
    const controls=el('div','fh-actions');controls.append(stats);
    if(a.status==='running'&&a.local){
      const stop=fhButton('fh-stop','Остановить',guard(async()=>{
        if(!await confirmDialog(`Остановить ${a.name}?`,'Другие задачи продолжат работу.','Остановить',{danger:true}))return;
        if(sid!==view.session || !fhCurrent() || !fhLast?.data?.agents.some(j=>fhJobKey(j)===fhJobKey(a)&&j.status==='running'))return;
        await fhAction(sid,a,'stop');stop.disabled=true;stop.textContent='Остановка…';
        setTimeout(()=>{if(fhLive()&&sid===view.session)fhUpdate(true);},450);
      }),'stop');controls.append(stop);
    } else if(a.status==='running'){
      controls.append(el('span','fh-note',`Остановка в профиле #${a.slot}`));
    }
    node.append(controls);return node;
  }
  function render({agents,slot}){
    note.textContent=agents.length?fhCounts(agents):`Профиль #${slot}`;
    if(!agents.length){
      if(list.firstElementChild?.classList.contains('fh-empty'))return;
      const empty=el('div','fh-empty');empty.append(icon('branch'),el('strong','','В этом чате пока нет агентов'),el('p','','Напишите /agent и укажите задачу. Ход работы и ответ появятся здесь.'),el('code','','/agent Проверь проект'));
      list.replaceChildren(empty);return;
    }
    // Keep an active button and its focus intact as the time counter changes.
    const prior=new Map([...list.querySelectorAll('.fh-job')].map(n=>[n.dataset.key,n]));
    const nodes=agents.map(a=>{
      const id=fhJobKey(a),old=prior.get(id),model=JSON.stringify({...a,seconds:0});
      if(old?._fhVersion===model){
        const time=old.querySelector('.fh-duration'),label=fhTime(a.seconds);
        if(time.textContent!==label)time.textContent=label;
        return old;
      }
      const n=card(a);n.dataset.key=id;n._fhVersion=model;
      if(old?.querySelector('details[open]'))n.querySelector('details').open=true;
      return n;
    });
    if(nodes.length===list.children.length && nodes.every((n,i)=>n===list.children[i]))return;
    const focus=document.activeElement,was=focus?.closest('.fh-job')?.dataset.key;
    list.replaceChildren(...nodes);
    const selected=nodes.find(n=>n.dataset.key===was);
    if(selected){
      const target=focus.matches('summary')?'summary':focus.matches('.fh-stop')?'.fh-stop':'.fh-report';
      (selected.querySelector(target)||selected.querySelector('.fh-report')).focus({preventScroll:true});
    }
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
function fhRenderPreview({agents}){
  const sid=view.session, sample=agents.slice(0,4);
  const key=JSON.stringify([sample.map(a=>({...a,seconds:0})),fhCounts(agents)]);
  if(fhPopup._key===key){
    fhPopup.querySelectorAll('.fh-duration').forEach((node,i)=>{node.textContent=fhTime(sample[i].seconds);});
    return;
  }
  fhPopup._key=key;
  const head=el('div','fh-line');
  head.append(el('strong','fh-name','Агенты'),el('span','fh-note',fhCounts(agents)));
  const items=el('div','fh-mini-list');
  for(const a of sample)items.append(fhJobRow(a,sid,true));
  if(!agents.length)items.append(el('p','fh-help','Здесь появятся задачи этого чата. Для запуска напишите /agent и задачу.'));
  const more=fhButton('fh-more',agents.length>4?`Все агенты (${agents.length})`:'Открыть панель',()=>{fhDismiss();closeMenus();fhAgentsFrom(sid);});
  more.append(icon('chev'));
  const focused=fhPopup.contains(document.activeElement) ? document.activeElement : null;
  fhPopup.replaceChildren(head,items,more);fhPosition();
  if(focused)([...items.children].find(n=>n.dataset.key && n.dataset.key===focused.dataset.key)||more).focus({preventScroll:true});
}
function fhLater(){
  clearTimeout(fhPending);clearTimeout(fhLeave);
  fhLeave=setTimeout(()=>{if(!fhPopup?.contains(document.activeElement))fhDismiss();},200);
}
function fhPreview(trigger){
  if(!view.session||document.hidden||fhCurrent()||document.querySelector('dialog[open]'))return;
  clearTimeout(fhLeave);clearTimeout(fhPending);
  if(fhAnchor===trigger&&fhPopup)return;
  if(fhPopup)fhDismiss();
  const sid=view.session;
  fhPending=setTimeout(()=>{
    fhPending=null;
    if(sid!==view.session||!trigger.isConnected||document.hidden||fhCurrent()||document.querySelector('dialog[open]'))return;
    fhAnchor=trigger;fhPopup=el('section','fh-preview');fhPopup.id='fh-peek';
    fhPopup.setAttribute('aria-label','Агенты чата');trigger.setAttribute('aria-describedby','fh-peek');
    fhPopup.append(el('p','fh-help','Загрузка…'));document.body.append(fhPopup);
    fhPopup.onpointerenter=()=>clearTimeout(fhLeave);fhPopup.onpointerleave=fhLater;
    fhPopup.onfocusin=()=>clearTimeout(fhLeave);fhPopup.onfocusout=fhLater;
    fhPosition();void fhUpdate();
  },125);
}
const fhTriggers='.fh-launch,.drawer-tabs [data-panel="agents"]';
function fhTrigger(event){return event.target.closest?.(fhTriggers);}
document.addEventListener('pointerover',e=>{
  const b=fhTrigger(e);if(!b||b.contains(e.relatedTarget)||e.pointerType==='touch')return;
  if(!b.closest('.pop') && document.querySelector('.pop'))return;
  fhPreview(b);
});
document.addEventListener('pointerout',e=>{const b=fhTrigger(e);if(b&&!b.contains(e.relatedTarget))fhLater();});
document.addEventListener('pointerdown',e=>{if(!fhPopup?.contains(e.target))fhDismiss();},true);
document.addEventListener('keydown',e=>{
  if(e.key!=='Escape')return;
  if(fhPopup){
    if(fhPopup.contains(document.activeElement))fhAnchor?.focus({preventScroll:true});
    fhDismiss();e.stopPropagation();
  }else clearTimeout(fhPending);
},true);
addEventListener('resize',fhDismiss);addEventListener('blur',fhDismiss);
function fhMount(after){
  fhLauncher=fhButton('icon fh-launch','',()=>{fhDismiss();closeMenus();window.freehandPanels.openPanel('agents');},'branch');
  fhLauncher.setAttribute('aria-label','Агенты чата');fhLauncher.hidden=!view.session;after.after(fhLauncher);
}
let fhSession;
addEventListener('freehand-state',()=>{
  if(fhSession!==view.session){
    fhSession=view.session;fhDismiss();fhLast=null;clearTimeout(fhTimer);
    if(fhLauncher){fhLauncher.hidden=!view.session;fhLauncher.classList.remove('fh-busy');fhLauncher.setAttribute('aria-label','Агенты чата');}
    if(fhOpen?.sid!==view.session)fhOpen=null;
  }
  if(fhLive())void fhUpdate();
});
function fhOnFocus(){
  if(document.hidden){clearTimeout(fhFocusTimer);fhDismiss();clearTimeout(fhTimer);return;}
  if(!view.overview)return;
  clearTimeout(fhFocusTimer);fhFocusTimer=setTimeout(()=>{
    loadOverview().catch(()=>{});if(fhLive())void fhUpdate(true);
  },150);
}
addEventListener('focus',fhOnFocus);document.addEventListener('visibilitychange',fhOnFocus);
{
  const badge=el('span','fh-profile','FH_CHAT_LABEL · #FH_ACTIVE_SLOT');
  badge.title='Чаты: FH_CHAT_LABEL. Номер окна может отличаться от активного профиля запросов.';
  document.querySelector('#side .brand-tools')?.prepend(badge);
}
