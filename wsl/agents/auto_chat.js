// Use service timestamps exclusively. A past timestamp is not evidence that a
// quota was renewed. All dates in the popover use the browser's local zone.
function fhQuotaDate(seconds){
  if(!Number.isFinite(seconds)||seconds<=0)return '';
  const date=new Date(seconds*1000), now=new Date();
  if(!Number.isFinite(date.getTime()))return '';
  const time=date.toLocaleTimeString('ru-RU',{hour:'2-digit',minute:'2-digit'});
  return date.toDateString()===now.toDateString()?time:
    date.toLocaleDateString('ru-RU',{day:'2-digit',month:'2-digit'})+' '+time;
}
function fhResetLabel(p,key){
  const epoch=p.resets?.[key],full=fhQuotaDate(epoch);
  if(!full)return null;
  const minutes=Math.ceil((epoch*1000-Date.now())/60000);
  const small=minutes<=0?'обновл.':minutes<60?`${minutes}м`:minutes<1440?
    `${Math.floor(minutes/60)}ч ${minutes%60}м`:`${Math.floor(minutes/1440)}д ${Math.floor(minutes%1440/60)}ч`;
  const reset=el('small','fh-reset',small);
  reset.title=`Сброс: ${full} · местное время`;
  return reset;
}
// Routing belongs to this conversation. Changing it never stops a running agent.
const fhRouteNotes={waiting:'Ждём сброса лимитов',login:'Пропущен профиль без входа',unavailable:'Пропущен недоступный профиль',reset:'Лимиты восстановились',checking:'Ожидание свежих данных',unmetered:'Без счётчика: переключение по явному ответу API о квоте',low:'Резерв подгружен. Переход: 5% за 5 ч, 1% за неделю или потеря показаний.',
  five:'Осталось 5% или меньше за 5 часов',week:'Остался 1% или меньше за неделю',skip_week:'Пропущен резерв: меньше 4% за неделю',signal:'После подгрузки потеряна связь с лимитами',
  quota:'API сообщил об исчерпании квоты',reserve:'Мало лимита, резервов нет',
  blocked:'Проверьте доступ к профилю',unknown:'Нет подтверждённых лимитов',error:'Проверьте очередь'};
function fhRenderAuto(){
  const b=document.getElementById('fh-auto');if(!b)return;
  const s=view.state,r=s?.fh_auto||{},local=r.local||FH_ACTIVE_SLOT;
  b.hidden=!view.session||s?.id!==view.session;
  if(b.hidden)return;
  const active=r.mode==='auto';
  const wire=(s.busy||s.elsewhere)?s.studio_wire:null;
  const live=wire?.live?wire.api_slot:null;
  const current=active?r.current:null;
  const split=live?live!==local:current&&current!==local;
  b.dataset.mode=active?'auto':'';
  const when=fhQuotaDate(r.next_check);
  const label=active?(current?`#${current}${r.warm?' → #'+r.warm:''}`:when?'ждём '+when:'пауза'):'Авто';
  const detail=split?`Окно #${local} · ${live?'API':'Далее'} #${live||current}`:label;
  const content=(active?'Авто · ':'')+detail;
  if(b.textContent!==content){
    if(active)b.replaceChildren(el('span','fh-auto-glow','Авто'),document.createTextNode(' · '+detail));
    else b.textContent=content;
  }
  const title=[`Окно #${local}`,live?`Запрос через API #${live}`:wire?.api_slot?`Последний запрос: #${wire.api_slot}`:'',
    current?`Следующие запросы: #${current}`:active?'Очередь на паузе':'',r.warm?`Резерв #${r.warm}`:'',
    when?`Проверка ${when}`:'',r.skipped?.length?'Пропущены: '+r.skipped.map(n=>'#'+n).join(', '):'',
    fhRouteNotes[r.reason]||'Профили чата и помощников',r.open_error?'Не удалось открыть окно':''];
  b.title=title.filter(Boolean).join(' · ');
  b.setAttribute('aria-label',`Авто. ${b.title}`);
  const badge=document.querySelector('dialog[open].fh-routing .fh-route-state');
  if(badge && badge.dataset.sid===view.session){
    badge.textContent=`Окно #${local}`+(live?` · API #${live}`:'');badge.title=b.title;
  }
}
const fhChooseRoute=guard(async ()=>{
  const sid=view.session;if(!sid)return;
  const url=`/api/sessions/${sid}/fh-auto`;
  const info=await api(url,{action:'get'});
  if(sid!==view.session)return;
  const choice=await openDialog((box,done)=>{
    const list=el('div','fh-order'), bar=el('div','fh-route-actions');
    const title=el('h2','','Авто · этот чат'), top=el('div','fh-route-top');
    box.setAttribute('aria-label',title.textContent);
    const close=fhButton('fh-route-close','',()=>done(null),'close');
    close.title='Закрыть без сохранения';close.setAttribute('aria-label',close.title);
    const active=info.mode==='auto';
    const current=info.current||info.local;
    const primary=info.rows.find(p=>p.n===current);
    const rows=info.rows.filter(p=>p.n!==current);
    const status=el('span','fh-route-state');status.dataset.sid=sid;
    const live=view.state?.studio_wire;
    status.textContent=`Окно #${info.local}`+(live?.live&&live.api_slot?` · API #${live.api_slot}`:'');
    status.title=$('fh-auto').title;
    top.append(title,status,close);
    const fixed=el('div','fh-route-primary');fixed.dataset.slot=current;
    const mainLabel=info.mode==='auto'&&!info.current?'При запуске':'Основной';
    fixed.append(el('strong','',`${mainLabel} #${current}`));
    const queue=el('div','fh-route-queue'), sequence=el('span','fh-sequence');
    sequence.setAttribute('aria-live','polite');
    queue.append(el('span','','Резерв'),sequence);
    // Show unknown balances last among selected reserves. Keep spent and
    // unavailable accounts out of the default selection, and never auto-opt in.
    const unknown=p=>p.left==null;
    const selected=()=>rows.filter(p=>p.selected&&!p.blocked);
    const entry=({n,key,unknown})=>({n,key,unknown});
    const mode=el('div','fh-cycle'),description=el('p','fh-cycle-explain');
    const cycle=el('input');cycle.type='checkbox';cycle.checked=[5,10].includes(info.interval);
    cycle.disabled=!info.supported;cycle.id='fh-wait-reset';
    const switchLabel=el('label');switchLabel.append(cycle,el('b','','Ждать сброса'));
    const minutes=el('select','fh-interval');minutes.setAttribute('aria-label','Период проверки лимитов');
    for(const n of [5,10])minutes.add(new Option(`Раз в ${n} мин`,n));
    minutes.value=String(info.interval||5);
    mode.append(switchLabel,minutes);cycle.onchange=update;minutes.onchange=update;
    const toggle=el('input');toggle.type='checkbox';toggle.id='fh-check-all';
    toggle.title='Выбрать все резервы, включая ожидающие сброса';toggle.setAttribute('aria-label',toggle.title);
    const all=el('label','fh-all');all.append(toggle,el('span','','Все'));
    toggle.onchange=()=>{
      for(const p of rows)if(!p.blocked){p.selected=toggle.checked;p.unknown=!p.signal&&p.selected;}
      draw();
    };
    queue.append(all);
    const waiting=el('div','fh-waiting');waiting.hidden=true;
    const save=fhButton(active?'btn fh-save':'btn ink fh-enable',active?'Сохранить':'Включить авто',
      ()=>done({mode:'auto',primary:entry(primary),priority:sort,expected_current:info.current??null,interval:cycle.checked?Number(minutes.value):0,order:selected().map(entry)}));
    save.title='Основной профиль не меняется при выборе резерва';
    // Each quota window has its own thresholds. The columns and sort use
    // the actual window durations; an absent window is never assumed to be 0%.
    const heading=el('div','fh-route-head');
    const cols=[['five_hour','5 ч'],['week','Неделя']];
    const blockedText={duplicate:'Повтор аккаунта',signed_out:'Нужен вход',denied:'Нет доступа',mismatch:'Другая почта',
      banned:'Блокировка',suspended:'Приостановлен',deactivated:'Деактивирован',
      subscription_expired:'Подписка истекла',throttled:'Пауза сервиса'};
    const percent=x=>x==null?'—':`${x}%`;
    const unavailable=!primary||primary.blocked||Boolean(info.current&&!primary.selected);
    if(unavailable)fixed.append(el('span','fh-primary-error','Проверьте вход'));
    else {
      if(!primary.signal&&primary.left!=null)fixed.append(el('span','fh-cache',primary.status==='error'?'сбой':'кэш'));
      if(primary.left==null)fixed.append(el('span','', 'Нет данных о лимитах'));
      else for(const [key,caption] of cols){
        const meter=el('span','fh-meter',caption+' ');meter.append(el('b','',percent(primary[key])));
        const reset=fhResetLabel(primary,key);if(reset)meter.append(reset);fixed.append(meter);
      }
    }
    const paused=p=>p.reserve_low||Boolean(info.interval&&p.spent);
    const group=p=>p.blocked?3:paused(p)?2:unknown(p)?1:0;
    const now=Date.now()/1000;
    const resetAt=(p,key)=>p.resets?.[key]>now?p.resets[key]:Infinity;
    const due=p=>p.waiting_for?.length?Math.max(...p.waiting_for.map(key=>resetAt(p,key))):Infinity;
    function compare(a,b,key){
      const diff=group(a)-group(b);
      if(diff)return diff;
      if(paused(a)&&paused(b))return due(a)-due(b)||a.n-b.n;
      if(key==='manual'||a.blocked||unknown(a))return 0;
      const col=key==='auto'?'five_hour':key.replace(/_reset$/,'');
      const reset=resetAt(a,col)-resetAt(b,col)||0;
      const balance=(b[col]??-1)-(a[col]??-1);
      if(key==='auto')return Number(b[col]===100)-Number(a[col]===100)||reset||balance||b.left-a.left||a.n-b.n;
      return (key.endsWith('_reset')?reset||balance:balance||reset)||b.left-a.left||a.n-b.n;
    }
    let sort=info.priority||'auto';
    function reorder(key){
      sort=key;rows.sort((a,b)=>compare(a,b,key));draw();list.scrollTop=0;
    }
    const smart=fhButton('fh-sort','Приоритет',()=>reorder('auto'));
    smart.dataset.key='auto';smart.title='Полные 5 ч, затем ближайший сброс. Недоступные — отдельно.';heading.append(smart);
    for(const [key,text] of cols){
      const btn=fhButton('fh-sort',text,()=>reorder(key));
      btn.dataset.key=key;btn.title=`Сначала больший остаток: ${text}`;btn.setAttribute('aria-label',btn.title);
      const col=el('div','fh-sort-column'),sortReset=fhButton('fh-sort fh-sort-reset','Сброс',()=>reorder(key+'_reset'));
      sortReset.dataset.key=key+'_reset';sortReset.title=`Сначала ближайший сброс: ${text}`;
      sortReset.setAttribute('aria-label',sortReset.title);col.append(btn,sortReset);heading.append(col);
    }
    heading.append(el('span','fh-priority','Порядок'));
    function details(p,name){
      const known=!p.blocked && p.left!=null && (p.five_hour!=null||p.week!=null);
      const identity=el('span','fh-identity');identity.append(el('b','',`#${p.n}`));
      if(p.reserve_low){
        const stamp=due(p);const tag=el('span','fh-was',p.waiting_for.includes('week')?'мало за неделю':'мало за 5 ч');
        tag.title=Number.isFinite(stamp)?'Ожидаемый сброс: '+fhQuotaDate(stamp):'Не подходит для резерва';identity.append(tag);
      }else if(p.n===info.warm)identity.append(el('span','fh-here','резерв'));
      else if(p.n===info.local && p.n!==current)identity.append(el('span','fh-here','здесь'));
      else if(p.spent)identity.append(el('span','fh-was','пройден'));
      if(known && !p.signal){
        const stamp=el('span','fh-cache',p.status==='error'?'сбой':p.age>=60?`кэш ${p.age<3600?Math.floor(p.age/60)+'м':Math.floor(p.age/3600)+'ч'}`:'кэш');
        stamp.title=p.measured?`Последняя удачная проверка: ${new Date(p.measured*1000).toLocaleString('ru-RU')}`:'Нет свежих данных';
        identity.append(stamp);
      }
      name.append(identity);
      if(!known){
        const msg=p.blocked?(blockedText[p.status]||'Проверьте доступ'):
          p.status==='error'?'Сбой проверки':p.left!=null?`Другое окно: ${percent(p.left)}`:'Нет данных';
        name.append(el('span','fh-quota-missing',msg));return;
      }
      for(const [key,caption] of cols){
        const value=p[key],cell=el('span','fh-quota',percent(value));
        cell.dataset.limit=key;
        const weekly=key==='week';
        cell.dataset.level=value==null?'missing':value<=(weekly?1:5)?'empty':
          (weekly?value<4:value<=10)?'low':'ok';
        cell.title=`${caption}: ${value==null?'нет данных':`осталось ${percent(value)}`}`;
        if(weekly && value!=null && value<4)cell.title+=' · Не берём в резерв при остатке меньше 4%';
        const meter=el('span','fh-meter'),reset=fhResetLabel(p,key);
        if(reset)cell.title+=' · '+reset.title;
        cell.setAttribute('aria-label',cell.title);meter.append(cell);if(reset)meter.append(reset);name.append(meter);
      }
    }
    let initial;
    function update(){
      const route=selected().filter(p=>!paused(p)).map(p=>'#'+p.n).join(' → ');
      const wait=selected().filter(paused).map(p=>'#'+p.n).join(' → ');
      sequence.textContent=route||(wait?'Нет готовых':'Отметьте профили ниже');sequence.title=route;
      waiting.hidden=!wait;waiting.textContent=wait?'Ждут сброса: '+wait:'';
      const total=rows.filter(p=>!p.blocked).length,count=selected().length;
      toggle.checked=total>0&&count===total;toggle.indeterminate=count>0&&count<total;
      toggle.disabled=!info.supported||!total;
      minutes.disabled=!cycle.checked||!info.supported;
      description.textContent=cycle.checked?'Цикл: после исчерпания ждём сброса и проверяем очередь по порядку.':'Один проход: когда лимиты закончатся, задача остановится.';
      const signature=JSON.stringify([sort,cycle.checked?minutes.value:null,selected().map(p=>p.n)]);
      if(initial===undefined)initial=signature;
      save.hidden=active&&signature===initial;
      save.disabled=!info.supported||unavailable||(!route&&!cycle.checked);
    }
    function draw(){
      for(const btn of heading.querySelectorAll('button'))btn.setAttribute('aria-pressed',String(btn.dataset.key===sort));
      list.replaceChildren(heading);
      rows.forEach((p,i)=>{
        const line=el('div','fh-route-line'),name=el('label'),chk=el('input');chk.type='checkbox';
        line.dataset.slot=p.n;
        if(p.blocked)line.dataset.blocked='true';
        if(!p.blocked && p.left==null)line.title='Без подтверждённых лимитов: переход по ответу API о квоте';
        chk.setAttribute('aria-label',`Профиль #${p.n}`);chk.checked=p.selected&&!p.blocked;chk.disabled=p.blocked||!info.supported;
        chk.onchange=()=>{p.selected=chk.checked;p.unknown=!p.signal&&chk.checked;update();};
        name.append(chk);details(p,name);
        line.append(name);
        for(const delta of [-1,1]){
          const to=i+delta,move=fhButton('fh-move','',()=>{
            sort='manual';[rows[i],rows[to]]=[rows[to],rows[i]];draw();
            const row=list.querySelectorAll('.fh-route-line')[to];
            const again=row.querySelectorAll('.fh-move')[delta<0?0:1];
            (again.disabled?row.querySelector('input'):again).focus({preventScroll:true});
            row.scrollIntoView({block:'nearest'});
          },delta<0?'up':'down');
          move.title=`#${p.n} · ${delta<0?'выше':'ниже'}`;move.setAttribute('aria-label',move.title);
          move.disabled=to<0||to>=rows.length||group(p)>0||group(rows[to])!==group(p);line.append(move);
        }
        list.append(line);
      });update();
    }
    for(const p of rows)if(info.mode!=='auto'||(p.spent&&!info.interval))p.selected=false;
    reorder(sort);
    const guide=el('details','fh-route-guide');
    guide.append(el('summary','','Как работает'),
      el('p','','«Все» сохраняет и ожидающих сброса. Они остаются отмеченными и возвращаются в резерв после подтверждения лимитов.'),
      el('p','','Приоритет: полные 5 ч, затем ближайший сброс. Без показаний — после готовых. Если не хватает обоих лимитов, ждём обоих сбросов. Галочки и стрелки меняют только резерв. После выключения каждый агент использует аккаунт своего сервера.'),
      el('p','','Проверка каждые 10 с. Резерв → переход: 5 ч — 10% → 5%, неделя — 2% → 1%. В резерв берём от 4% за неделю.'),
      el('p','','Если после подгрузки пропали данные, переход сразу. Без счётчика — по ответу API об исчерпании квоты.'),
      el('p','','«Сброс» сортирует по ближайшему времени. При наведении — точная дата. Без счётчика для повторного входа нужен срок сброса от сервиса.'),
      el('p','','Очередь общая для чата и его помощников. Оставьте исходный сервер включённым.'));
    bar.append(save);
    if(active){
      const off=fhButton('btn fh-off','Выключить авто',async()=>{
        if(off.disabled)return;
        off.disabled=true;
        try{
          const yes=await stackedDialog((ask,resolve)=>{
            const heading=el('h2','','Выключить авто?');
            ask.setAttribute('aria-label',heading.textContent);
            const detail=el('p','','Очередь и ожидание сброса для этого чата отключатся. Текущий ответ не прервётся. Следующие запросы каждого агента пойдут через его исходный профиль.');
            const actions=el('div','fh-route-actions');
            actions.append(fhButton('btn fh-cancel','Отмена',()=>resolve(false)),
                           fhButton('btn fh-off','Выключить авто',()=>resolve(true)));
            ask.append(heading,detail,actions);
          },'fh-off-confirm');
          if(yes&&sid===view.session&&box.open)done({mode:'off'});
        }finally{off.disabled=false;}
      });
      bar.append(off);
    }
    box.append(top,fixed,queue,waiting,list);
    if(!rows.length)list.append(el('p','fh-no-reserve','Нет других профилей с входом в Freehand.'));
    if(!info.supported||!primary)box.append(el('p','fh-route-warning','Нужен вход в ChatGPT через Freehand.'));
    else if(info.next_check)box.append(el('p','fh-waiting','Ждём сброса · следующая проверка '+fhQuotaDate(info.next_check)));
    else if(info.mode==='auto'&&!info.current)box.append(el('p','fh-route-warning','Очередь исчерпана. Выберите резерв.'));
    else if(info.open_error)box.append(el('p','fh-route-warning','Не удалось открыть окно резерва.'));
    else if(info.reason==='blocked')box.append(el('p','fh-route-warning','Проверьте доступ к текущему профилю.'));
    const meta=el('div','fh-route-meta');
    meta.append(guide,el('span','','При переходе резерв получит контекст чата.'));
    if(info.skipped?.length)box.append(el('p','fh-route-warning','Недоступны: '+info.skipped.map(n=>'#'+n).join(', ')));
    box.append(mode,description,meta,bar);
  },'fh-routing');
  if(!choice||sid!==view.session)return;
  const saved=await api(url,{action:'save',...choice,version:info.version});
  if(sid!==view.session)return;
  view.state.fh_auto={...saved,local:info.local};fhRenderAuto();drawSendButton();
  toast(saved.mode==='off'?'Авто выключено':saved.current?`Следующие запросы: #${saved.current}`:saved.next_check?'Ждём сброса · проверка '+fhQuotaDate(saved.next_check):'Нет доступного резерва. Проверьте очередь.');
});
{
  const b=fhButton('chip','Авто',()=>fhChooseRoute());b.hidden=true;b.id='fh-auto';
  $('model').before(b);window.addEventListener('freehand-state',fhRenderAuto);
}
