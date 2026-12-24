// Routing belongs to this conversation. Changing it never stops a running agent.
const fhRouteNotes={checking:'Ожидание свежих данных',unmetered:'Без счётчика: переключение по явному ответу API о квоте',low:'Резерв подгружен. Переход: 5% за 5 ч, 1% за неделю или потеря показаний.',
  five:'Осталось 5% или меньше за 5 часов',week:'Остался 1% или меньше за неделю',skip_week:'Пропущен резерв: меньше 4% за неделю',signal:'После подгрузки потеряна связь с лимитами',
  quota:'API сообщил об исчерпании квоты',reserve:'Мало лимита, резервов нет',
  blocked:'Проверьте доступ к профилю',unknown:'Нет подтверждённых лимитов',error:'Проверьте очередь'};
function fhRenderAuto(){
  const b=document.getElementById('fh-auto');if(!b)return;
  const s=view.state,r=s?.fh_auto||{},local=r.local||FH_ACTIVE_SLOT;
  b.hidden=!view.session||s?.id!==view.session;
  if(b.hidden)return;
  const active=r.mode==='auto', pinned=r.mode==='pin';
  const wire=(s.busy||s.elsewhere)?s.studio_wire:null;
  const live=wire?.live?wire.api_slot:null;
  const current=active||pinned?r.current:null;
  const split=live?live!==local:current&&current!==local;
  b.dataset.mode=active?'auto':pinned?'pin':'';
  const label=active?`Авто · ${current?'#'+current:'пауза'}${r.warm?' → #'+r.warm:''}`:pinned?`Профиль #${current}`:'Авто';
  b.textContent=split?`Окно #${local} · ${live?'API':'Далее'} #${live||current}`:label;
  const title=[`Окно #${local}`,live?`Запрос через API #${live}`:wire?.api_slot?`Последний запрос: #${wire.api_slot}`:'',
    current?`Следующие запросы: #${current}`:active?'Очередь на паузе':'',r.warm?`Резерв #${r.warm}`:'',
    fhRouteNotes[r.reason]||'Профили чата и помощников',r.open_error?'Не удалось открыть окно':''];
  b.title=title.filter(Boolean).join(' · ');
  b.setAttribute('aria-label',`Авто. ${b.title}`);
  const badge=document.querySelector('dialog[open].fh-routing .fh-route-state');
  if(badge && badge.dataset.sid===view.session){
    badge.textContent=`Окно #${local}`+(live?` · API #${live}`:'');badge.title=b.title;
  }
}
const fhChooseRoute=guard(async (takeHere=false)=>{
  const sid=view.session;if(!sid)return;
  const url=`/api/sessions/${sid}/fh-auto`;
  const info=await api(url,{action:'get'});
  if(sid!==view.session)return;
  const here=info.rows.find(p=>p.n===info.local);
  const pin=()=>({mode:'pin',order:[{n:here.n,key:here.key,unknown:true}]});
  let choice;
  if(takeHere){
    if(!here||here.blocked||!info.supported){notice('Проверьте вход ChatGPT в этом профиле. Работа не остановлена.');return;}
    if(!await confirmDialog(`Продолжать с профилем #${here.n}?`,
      'Следующие запросы чата и всех его помощников пойдут из этого профиля. Текущие ответы и команды не прервутся. Исходный сервер оставьте включённым. Это заменит очередь «Авто».','Продолжать здесь'))return;
    choice=pin();
  }else choice=await openDialog((box,done)=>{
    const list=el('div','fh-order'), bar=el('div','fh-route-actions');
    const title=el('h2','','Авто · этот чат'), top=el('div','fh-route-top');
    box.setAttribute('aria-label',title.textContent);
    const close=fhButton('fh-route-close','',()=>done(null),'close');
    close.title='Закрыть без сохранения';close.setAttribute('aria-label',close.title);
    const active=info.mode==='auto'||info.mode==='pin';
    const current=info.current||info.local;
    const primary=info.rows.find(p=>p.n===current);
    const rows=info.rows.filter(p=>p.n!==current);
    const status=el('span','fh-route-state');status.dataset.sid=sid;
    const live=view.state?.studio_wire;
    status.textContent=`Окно #${info.local}`+(live?.live&&live.api_slot?` · API #${live.api_slot}`:'');
    status.title=$('fh-auto').title;
    top.append(title,status,close);
    const fixed=el('div','fh-route-primary');fixed.dataset.slot=current;
    const mainLabel=info.mode==='auto'&&!info.current?'При запуске':info.mode==='pin'?'Закреплён':'Основной';
    fixed.append(el('strong','',`${mainLabel} #${current}`));
    const queue=el('div','fh-route-queue'), sequence=el('span','fh-sequence');
    sequence.setAttribute('aria-live','polite');
    queue.append(el('span','','Резерв'),sequence);
    // Show unknown balances last among selected reserves. Keep spent and
    // unavailable accounts out of the default selection, and never auto-opt in.
    const unknown=p=>p.left==null;
    const selected=()=>rows.filter(p=>p.selected&&!p.blocked).sort((a,b)=>unknown(a)-unknown(b));
    const entry=({n,key,unknown})=>({n,key,unknown});
    const save=fhButton('btn ink',info.mode==='auto'?(info.current?'Сохранить':'Запустить заново'):'Включить авто',
      ()=>done({mode:'auto',primary:entry(primary),expected_current:info.current??null,order:selected().map(entry)}));
    save.title='Основной профиль не меняется при выборе резерва';
    // Each quota window has its own thresholds. The columns and sort use
    // the actual window durations; an absent window is never assumed to be 0%.
    const heading=el('div','fh-route-head');
    const cols=[['five_hour','5 ч'],['week','Неделя']];
    const blockedText={signed_out:'Нужен вход',denied:'Нет доступа',mismatch:'Другая почта',
      banned:'Блокировка',suspended:'Приостановлен',deactivated:'Деактивирован',
      subscription_expired:'Подписка истекла',throttled:'Пауза сервиса'};
    const percent=x=>x==null?'—':`${x}%`;
    const unavailable=!primary||primary.blocked||Boolean(info.current&&!primary.selected);
    if(unavailable)fixed.append(el('span','fh-primary-error','Проверьте вход'));
    else {
      if(!primary.signal&&primary.left!=null)fixed.append(el('span','fh-cache',primary.status==='error'?'сбой':'кэш'));
      if(primary.left==null)fixed.append(el('span','', 'Нет данных о лимитах'));
      else for(const [key,caption] of cols){
        const meter=el('span','',caption+' ');meter.append(el('b','',percent(primary[key])));fixed.append(meter);
      }
    }
    const group=p=>p.blocked?4:p.reserve_low?3:unknown(p)?2:p.status!=='ok'||p.stale?1:0;
    const compare=(a,b,key)=>group(a)-group(b)||((b[key]??-1)-(a[key]??-1))||
      ((b.left??-1)-(a.left??-1))||a.n-b.n;
    let sort=info.mode==='auto'?'':'five_hour';
    function reorder(key){
      sort=key;rows.sort((a,b)=>compare(a,b,key));draw();list.scrollTop=0;
    }
    heading.append(el('span','','Профиль'));
    for(const [key,text] of cols){
      const btn=fhButton('fh-sort',text,()=>reorder(key));
      btn.dataset.key=key;btn.title=`Сначала больший остаток: ${text}`;btn.setAttribute('aria-label',btn.title);
      heading.append(btn);
    }
    heading.append(el('span','fh-priority','Порядок'));
    function details(p,name){
      const known=!p.blocked && p.left!=null && (p.five_hour!=null||p.week!=null);
      const identity=el('span','fh-identity');identity.append(el('b','',`#${p.n}`));
      if(p.n===info.warm)identity.append(el('span','fh-here','резерв'));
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
        cell.setAttribute('aria-label',cell.title);name.append(cell);
      }
    }
    function update(){
      const route=selected().map(p=>'#'+p.n).join(' → ');
      sequence.textContent=route||'Отметьте профили ниже';sequence.title=route;
      save.disabled=!info.supported||unavailable||!route;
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
            sort='';[rows[i],rows[to]]=[rows[to],rows[i]];draw();
            const row=list.querySelectorAll('.fh-route-line')[to];
            const again=row.querySelectorAll('.fh-move')[delta<0?0:1];
            (again.disabled?row.querySelector('input'):again).focus({preventScroll:true});
            row.scrollIntoView({block:'nearest'});
          },delta<0?'up':'down');
          move.title=`#${p.n} · ${delta<0?'выше':'ниже'}`;move.setAttribute('aria-label',move.title);
          move.disabled=to<0||to>=rows.length;line.append(move);
        }
        list.append(line);
      });update();
    }
    for(const p of rows)if(p.spent||info.mode!=='auto')p.selected=false;
    if(sort)reorder(sort);
    else {
      // A saved queue always wins. Sort only profiles not yet in it.
      rows.sort((a,b)=>a.selected&&b.selected?unknown(a)-unknown(b):a.selected?-1:b.selected?1:compare(a,b,'five_hour'));
      draw();
    }
    const guide=el('details','fh-route-guide');
    guide.append(el('summary','','Как работает'),
      el('p','','Без показаний — в конце очереди. Галочки и стрелки меняют только резерв. Чтобы сделать основным профиль этого окна, нажмите «Только #'+info.local+'».'),
      el('p','','Проверка каждые 10 с. Резерв → переход: 5 ч — 10% → 5%, неделя — 2% → 1%. В резерв берём от 4% за неделю.'),
      el('p','','Если после подгрузки пропали данные, переход сразу. Без счётчика — по ответу API об исчерпании квоты.'),
      el('p','','Очередь общая для чата и его помощников. Оставьте исходный сервер включённым.'));
    if(active)bar.append(fhButton('quiet fh-off','Выключить',()=>done({mode:'off'})));
    if(info.supported&&here&&!here.blocked){
      const hereOnly=fhButton('btn',`Только #${here.n}`,()=>done(pin()));
      hereOnly.title='Закрепить профиль этого окна без переключений';bar.append(hereOnly);
    }
    bar.append(save);
    box.append(top,fixed,queue,list);
    if(!rows.length)list.append(el('p','fh-no-reserve','Нет других профилей с входом в Freehand.'));
    if(!info.supported||!primary)box.append(el('p','fh-route-warning','Нужен вход в ChatGPT через Freehand.'));
    else if(info.mode==='auto'&&!info.current)box.append(el('p','fh-route-warning','Очередь исчерпана. Выберите резерв.'));
    else if(info.open_error)box.append(el('p','fh-route-warning','Не удалось открыть окно резерва.'));
    else if(info.reason==='blocked')box.append(el('p','fh-route-warning','Проверьте доступ к текущему профилю.'));
    const meta=el('div','fh-route-meta');
    meta.append(guide,el('span','','При переходе резерв получит контекст чата.'));
    box.append(meta,bar);
  },'fh-routing');
  if(!choice||sid!==view.session)return;
  const saved=await api(url,{action:'save',...choice,version:info.version});
  if(sid!==view.session)return;
  view.state.fh_auto={...saved,local:info.local};fhRenderAuto();drawSendButton();
  toast(saved.mode==='off'?'Авто выключено':saved.current?`Следующие запросы: #${saved.current}`:'Нет доступного резерва. Проверьте очередь.');
});
{
  const b=fhButton('chip','Авто',()=>fhChooseRoute());b.hidden=true;b.id='fh-auto';
  $('model').before(b);window.addEventListener('freehand-state',fhRenderAuto);
}
