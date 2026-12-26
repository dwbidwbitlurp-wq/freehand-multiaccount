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
  const small=minutes<=0?'проверка':minutes<60?`${minutes}м`:minutes<1440?
    `${Math.floor(minutes/60)}ч ${minutes%60}м`:`${Math.floor(minutes/1440)}д ${Math.floor(minutes%1440/60)}ч`;
  const reset=el('small','fh-reset',small);
  reset.title=`Сброс: ${full} · местное время`;
  return reset;
}
// Routing belongs to this conversation. Changing it never stops a running agent.
const fhRouteNotes={disabled:'Профиль выключен в Studio',waiting:'Ждём сброса лимитов',login:'Пропущен профиль без входа',unavailable:'Пропущен недоступный профиль',reset:'Лимиты восстановились',checking:'Ожидание свежих данных',unmetered:'Без счётчика · по ответу API',low:'Резерв выбран. Переход: 2% за 5 ч, 1% за неделю или потеря показаний.',
  five:'Осталось 2% или меньше за 5 часов',week:'Остался 1% или меньше за неделю',skip_week:'Пропущен резерв: меньше 4% за неделю',signal:'После выбора резерва потеряны данные о лимитах',
  quota:'API сообщил об исчерпании квоты',temporary:'Временная ошибка профиля — переключено',reserve:'Мало лимита, резервов нет',
  blocked:'Проверьте доступ к профилю',unknown:'Нет подтверждённых лимитов',error:'Проверьте очередь'};
let fhAutoBusySid=null,fhAutoFailureSid=null,fhAutoFailureStamp=null;
function fhMarkAutoFailure(sid){
  fhAutoFailureSid=sid;fhAutoFailureStamp=JSON.stringify(view.state?.fh_auto);
}
function fhRenderAuto(event){
  if(typeof redrawMeter==='function')redrawMeter();
  if(event?.type==='freehand-state'&&fhAutoFailureSid===view.session&&
      JSON.stringify(view.state?.fh_auto)!==fhAutoFailureStamp)fhAutoFailureSid=null;
  const b=document.getElementById('fh-auto');if(!b)return;
  const s=view.state,r=s?.fh_auto||{},local=r.local||FH_ACTIVE_SLOT;
  b.hidden=!view.session||s?.id!==view.session;
  if(b.hidden)return;
  const loading=fhAutoBusySid===view.session,failed=fhAutoFailureSid===view.session||r.reason==='error';
  const known=!loading&&!failed&&(r.mode==='auto'||r.mode==='off');
  const active=known&&r.mode==='auto';
  const wire=(s.busy||s.elsewhere)?s.studio_wire:null;
  const live=wire?.live?wire.api_slot:null;
  const current=active?r.current:null;
  const split=live?live!==local:current&&current!==local;
  b.dataset.mode=active?'auto':'';
  const when=(s?.busy||s?.elsewhere)?fhQuotaDate(r.next_check):'';
  const label=active?(current?`#${current}${r.warm?' → #'+r.warm:''}`:when?'ждём '+when:r.next_check?'включено':'пауза'):known?'Авто':failed?'Авто · сбой':'Авто · …';
  const pause=r.service_pause;
  const detail=!known?label:active&&pause?.plan_limit&&!live&&pause.until*1000>Date.now()?`Лимит #${pause.slot} · ${fhQuotaDate(pause.until)}`:active&&pause&&!live?(pause.until*1000>Date.now()?'повтор '+fhQuotaDate(pause.until):`повтор #${pause.slot}`):split?`Окно #${local} · ${live?'API':'Далее'} #${live||current}`:label;
  const content=(active?'Авто · ':'')+detail;
  if(b.textContent!==content){
    if(active)b.replaceChildren(el('span','fh-auto-glow','Авто'),document.createTextNode(' · '+detail));
    else b.textContent=content;
  }
  b.setAttribute('aria-pressed',String(active));
  b.setAttribute('aria-busy',String(!known&&!failed));
  const title=[loading?'Читаем подтверждённые настройки':failed?'Не удалось подтвердить настройки':'',r.source==='chat'?'Свои настройки чата':'Общие настройки Studio',`Окно #${local}`,live?`Запрос через API #${live}`:wire?.api_slot?`Последний запрос: #${wire.api_slot}`:'',
    current?`Следующие запросы: #${current}`:active?'Очередь на паузе':'',r.warm?`Резерв #${r.warm}`:'',
    when?`Проверка ${when}`:'',r.skipped?.length?'Пропущены: '+r.skipped.map(n=>'#'+n).join(', '):'',
    fhRouteNotes[r.reason]||'Профили чата и помощников'];
  b.title=title.filter(Boolean).join(' · ');
  b.setAttribute('aria-label',`Авто. ${b.title}`);
  const badge=document.querySelector('dialog[open].fh-routing .fh-route-state');
  if(badge && badge.dataset.sid===view.session){
    const caption=`Окно #${local}`+(live?` · API #${live}`:'');
    if(badge.textContent!==caption)badge.textContent=caption;
    badge.title=b.title;
  }
}
const fhChooseRoute=guard(async ()=>{
  const sid=view.session;if(!sid||fhAutoBusySid)return;
  const url=`/api/sessions/${sid}/fh-auto`;
  const beforeOpen=JSON.stringify(view.state?.fh_auto);
  fhAutoBusySid=sid;fhAutoFailureSid=null;fhRenderAuto();
  let info;
  try{info=await api(url,{action:'get'});}
  catch(error){if(sid===view.session)fhMarkAutoFailure(sid);throw error;}
  finally{fhAutoBusySid=null;fhRenderAuto();}
  if(sid!==view.session)return;
  const latest=view.state?.fh_auto;
  if(JSON.stringify(latest)!==beforeOpen&&latest?.version!==info.version){
    toast('Настройки изменились. Откройте «Авто» ещё раз.');return;
  }
  if(JSON.stringify(latest)===beforeOpen){
    const {rows,...publicInfo}=info;
    view.state.fh_auto=publicInfo;fhRenderAuto();
  }
  let stop;
  const choice=await openDialog((box,done)=>{
    const list=el('div','fh-order'), bar=el('div','fh-route-actions');
    const title=el('h2','','Авторежим'), top=el('div','fh-route-top');
    box.setAttribute('aria-label',title.textContent);
    const close=fhButton('fh-route-close','',()=>done(null),'close');
    close.title='Закрыть без сохранения';close.setAttribute('aria-label',close.title);
    const active=info.mode==='auto';
    // Keep consent, identity and order in the draft. Only the readings are live.
    const hasSaved=info.version!=null;
    const draft=(p,selected=false)=>({n:p.n,key:p.key,data:p,selected,authorized:hasSaved&&!!p.selected,unknown:!!p.unknown});
    const freshMeter=p=>Boolean((p?.signal||(p?.status==='ok'&&p?.left!=null))&&!p?.stale);
    const order=info.rows.map(p=>draft(p,active||hasSaved?!!p.selected:(p.available!==false&&!!p.key)));
    if(!active)for(const r of order)if(r.selected)r.unknown=!freshMeter(r.data);
    let state=info,sort=info.priority||'auto';
    const mainSlot=()=>state.current||state.primary||(hasSaved?order.find(r=>r.selected)?.n:null)||info.local;
    const primary=()=>order.find(r=>r.n===mainSlot());
    const reserves=()=>order.filter(r=>r.n!==mainSlot());
    const available=r=>!!r?.key&&r.data?.available!==false&&r.data?.key===r.key;
    const retained=r=>r?.authorized&&r.key&&r.data?.key===r.key;
    const selected=()=>reserves().filter(r=>r.selected&&(available(r)||retained(r)));
    const entry=({n,key,unknown})=>({n,key,unknown});
    function select(r,checked){
      if((!available(r)&&!(retained(r)&&!checked))||checked===r.selected)return;
      r.selected=checked;r.unknown=checked&&!freshMeter(r.data);
    }
    const status=el('span','fh-route-state');status.dataset.sid=sid;
    const live=view.state?.studio_wire;
    status.textContent=`Окно #${info.local}`+(live?.live&&live.api_slot?` · API #${live.api_slot}`:'');
    status.title=$('fh-auto').title;
    top.append(title,close);
    const fixed=el('div','fh-route-primary');
    const queue=el('div','fh-route-queue'), sequence=el('span','fh-sequence');
    sequence.setAttribute('aria-live','polite');
    queue.append(el('span','','Резерв'),sequence);
    const card=el('div','fh-auto-card'),powerActions=el('div','fh-route-actions fh-auto-power-actions');
    const cardInfo=el('p','fh-auto-cardinfo'),cardStatus=el('p','fh-auto-cardstatus');
    cardInfo.id='fh-auto-summary';cardStatus.setAttribute('role','status');
    const scope=el('span','fh-auto-scope'),advancedHead=el('div','fh-auto-advanced-head');
    advancedHead.append(scope,status);
    const consent=el('p','fh-auto-consent','При переходе выбранный профиль получит контекст чата. Используйте только разрешённые аккаунты.');
    card.append(powerActions,cardInfo,cardStatus);
    let powerOff,inheritBtn,readFailed=false;
    const mode=el('div','fh-cycle'),description=el('p','fh-cycle-explain');
    const defaultInterval=hasSaved&&[0,5,10].includes(info.interval)?info.interval:5;
    const cycle=el('input');cycle.type='checkbox';cycle.checked=defaultInterval>0;
    cycle.disabled=!info.supported;cycle.id='fh-wait-reset';
    const switchLabel=el('label');switchLabel.append(cycle,el('b','','Ждать сброса'));
    const minutes=el('select','fh-interval');minutes.setAttribute('aria-label','Период проверки лимитов');
    for(const n of [5,10])minutes.add(new Option(`Раз в ${n} мин`,n));
    minutes.value=String(defaultInterval||5);
    mode.append(switchLabel,minutes);cycle.onchange=update;minutes.onchange=update;
    const toggle=el('input');toggle.type='checkbox';toggle.id='fh-check-all';
    toggle.title='Выбрать все резервы, включая ожидающие сброса';toggle.setAttribute('aria-label',toggle.title);
    const all=el('label','fh-all');all.append(toggle,el('span','','Все'));
    toggle.onchange=()=>{
      for(const r of reserves())if(available(r)||(!toggle.checked&&retained(r)))select(r,toggle.checked);
      draw();
    };
    const waiting=el('div','fh-waiting'),notice=el('p','fh-route-warning');
    let pendingCheck=false,checkClock;
    const checkNow=fhButton('btn fh-now','Проверить сейчас',guard(async()=>{
      if(pendingCheck||checkNow.disabled||!state.next_check||sid!==view.session)return;
      pendingCheck=true;showCheck();
      try{
        const result=await api(url,{action:'check_now',version:info.version,next_check:state.next_check});
        if(!closed&&sid===view.session&&box.open){apply(result);void refresh();}
      }finally{pendingCheck=false;if(!closed)showCheck();}
    }));
    function showCheck(){
      clearTimeout(checkClock);
      checkNow.hidden=!active||!cycle.checked||!state.next_check;
      if(checkNow.hidden)return;
      const left=Math.max(0,Math.ceil((state.manual_until||0)-Date.now()/1000));
      const running=pendingCheck||state.next_check*1000<=Date.now();
      checkNow.disabled=conflict||readFailed||!save.hidden||running||left>0;
      text(checkNow,running?'Проверяем…':left?`Через ${left} с`:'Проверить сейчас');
      checkNow.title=!save.hidden?'Сначала сохраните очередь':'Одна проверка в минуту на весь чат. Если есть работа, она продолжится.';
      if(left&&!running)checkClock=setTimeout(showCheck,1000);
    }

    queue.append(all,waiting);
    const save=fhButton(active?'btn fh-save':'btn ink fh-enable fh-auto-power',active?'Сохранить':'Включить авто',()=>{
      if(save.disabled)return;
      done({mode:'auto',verified_only:true,primary:entry(primary()),priority:sort,expected_current:state.current??null,
        interval:cycle.checked?Number(minutes.value):0,order:selected().map(entry)});
    });
    save.title='Основной профиль не меняется при выборе резервов. Выбранные профили получат контекст чата.';
    save.setAttribute('aria-describedby','fh-auto-summary');
    const heading=el('div','fh-route-head');
    const cols=[['five_hour','5 ч'],['week','Неделя']];
    const blockedText={disabled:'Выключен',duplicate:'Повтор аккаунта',signed_out:'Нужен вход',denied:'Нет доступа',mismatch:'Другая почта',
      banned:'Блокировка',suspended:'Приостановлен',deactivated:'Деактивирован',
      subscription_expired:'Подписка истекла',throttled:'Пауза сервиса'};
    const percent=x=>x==null?'—':`${x}%`;
    const checking=p=>state.retryable?.includes(p.n);
    const skipped=p=>state.skipped?.includes(p.n);
    const pending=p=>checking(p)||skipped(p)||p.blocked;
    const paused=p=>p.reserve_low||p.spent;
    const verified=p=>p.ready===true&&freshMeter(p)&&!p.blocked;
    const noMeter=p=>p.ready===true&&p.unmetered&&!p.blocked;
    const usable=p=>verified(p)||noMeter(p);
    const group=p=>pending(p)?3:paused(p)?2:verified(p)?0:1;
    function reorder(key){
      sort=key;
      const now=Date.now()/1000;
      const resetAt=(p,col)=>p.resets?.[col]>now?p.resets[col]:Infinity;
      const due=p=>p.waiting_for?.length?Math.max(...p.waiting_for.map(k=>resetAt(p,k))):Infinity;
      const col=key==='auto'?'five_hour':key.replace(/_reset$/,'');
      const rows=reserves();
      // Only “Приоритет” groups by readiness. A column click compares that
      // column across the whole queue, including exhausted and waiting rows.
      if(key!=='manual')rows.sort((x,y)=>{
        if(!available(x)||!available(y))return Number(available(y))-Number(available(x));
        const a=x.data,b=y.data;
        if(key==='auto'){
          const diff=group(a)-group(b);
          if(diff)return diff;
          if(group(a)===2)return due(a)-due(b)||a.n-b.n;
          if(group(a)!==0)return 0;
        }
        const reset=resetAt(a,col)-resetAt(b,col)||0;
        const balance=(b[col]??-1)-(a[col]??-1);
        if(key==='auto')return Number(b[col]===100)-Number(a[col]===100)||reset||balance||b.left-a.left||a.n-b.n;
        return (key.endsWith('_reset')?reset||balance:balance||reset)||0;
      });
      let i=0;
      for(let j=0;j<order.length;j++)if(order[j].n!==mainSlot())order[j]=rows[i++];
      draw();
    }
    const smart=fhButton('fh-sort','Приоритет',()=>reorder('auto'));
    smart.dataset.key='auto';smart.title='Полные 5 ч, затем ближайший сброс. Ожидающие — в конце.';heading.append(smart);
    for(const [key,text] of cols){
      const btn=fhButton('fh-sort',text,()=>reorder(key));
      btn.dataset.key=key;btn.title=`Сначала больший остаток: ${text}`;btn.setAttribute('aria-label',btn.title);
      const col=el('div','fh-sort-column'),sortReset=fhButton('fh-sort fh-sort-reset','Сброс',()=>reorder(key+'_reset'));
      sortReset.dataset.key=key+'_reset';sortReset.title=`Сначала ближайший сброс: ${text}`;
      sortReset.setAttribute('aria-label',sortReset.title);col.append(btn,sortReset);heading.append(col);
    }
    heading.append(el('span','fh-priority','Порядок'));
    function text(node,value){
      if(node.textContent!==value)node.textContent=value;
    }
    function reason(p,main){
      if(p.needs_login)return 'Нужен вход';
      if(checking(p))return 'Ждёт проверки';
      if(skipped(p))return 'Временно пропущен';
      if(p.blocked||p.status==='error')return p.status==='signed_out'?'Сбой авторизации':blockedText[p.status]||'Сбой проверки';
      if(p.spent)return !active?'Сохранено ограничение':state.interval?'Ждёт сброса':'Исчерпан';
      if(noMeter(p)||state.trial?.includes(p.n))return 'Без счётчика';
      if(p.reserve_low&&(!main||!state.current)){
        const windows=p.waiting_for||[];
        return windows.length>1?'Ждёт обоих сбросов':windows.includes('week')?'Мало за неделю':'Мало за 5 ч';
      }
      if(p.n===state.warm)return 'Резерв';
      if(!main&&p.n===info.local)return 'Это окно';
      if(p.left==null)return 'Нет подтверждённых лимитов';
      return main&&active&&!state.current?'На паузе':verified(p)?'Готов':'Ждём подтверждения';
    }
    // The label, inputs, meters and buttons keep their DOM identity across polls.
    function readout(parent,main=false){
      const identity=el('span','fh-identity'),number=el(main?'strong':'b');
      const tag=el('span','fh-was'),cache=el('span','fh-cache');
      identity.append(number,tag,cache);parent.append(identity);
      const meters=cols.map(([key,caption])=>{
        const meter=el('span','fh-meter'),cell=el('span','fh-quota');
        cell.dataset.limit=key;
        if(main)meter.append(caption+' ');
        meter.append(cell);parent.append(meter);
        return p=>{
          const value=p[key],weekly=key==='week';
          text(cell,percent(value));
          cell.dataset.level=value==null?'missing':value<=(weekly?1:2)?'empty':
            (weekly?value<4:value<=10)?'low':'ok';
          const reset=fhResetLabel(p,key),old=meter.querySelector('.fh-reset');
          if(!reset)old?.remove();
          else if(!old)meter.append(reset);
          else {text(old,reset.textContent);old.title=reset.title;}
          cell.title=`${caption}: ${value==null?'нет данных':`осталось ${percent(value)}`}`;
          if(weekly&&value!=null&&value<4)cell.title+=' · Не берём в резерв при остатке меньше 4%';
          if(reset)cell.title+=' · '+reset.title;
          cell.setAttribute('aria-label',cell.title);
        };
      });
      const missing=el('span','fh-quota-missing');parent.append(missing);
      return r=>{
        const p=r?.data,ok=available(r),known=ok&&(p.five_hour!=null||p.week!=null);
        const label=active&&!state.current?'При запуске':'Основной';
        text(number,(main?label+' ':'')+'#'+(r?.n??mainSlot()));
        const why=ok?reason(p,main):p?.key&&p.key!==r.key?'Аккаунт сменился':blockedText[p?.status]||'Нужен вход';
        text(tag,why);tag.hidden=!why;
        tag.className=main&&!ok?'fh-primary-error':ok&&p.n===state.warm&&!pending(p)?'fh-here':'fh-was';
        const age=known&&!freshMeter(p)?p.age:null;
        const cached=known&&!freshMeter(p)?'кэш'+(age>=3600?` ${Math.floor(age/3600)}ч`:age>=60?` ${Math.floor(age/60)}м`:''):'';
        text(cache,cached);cache.hidden=!cached;
        identity.title=[why,ok&&skipped(p)&&blockedText[p.status],cached,p?.measured&&ok?'Проверка: '+new Date(p.measured*1000).toLocaleString('ru-RU'):''].filter(Boolean).join(' · ');
        missing.hidden=known;
        text(missing,!ok?'—':p?.status==='error'?'Сбой проверки':p.left!=null?`Другое окно: ${percent(p.left)}`:'Нет данных');
        for(const meter of parent.querySelectorAll('.fh-meter'))meter.hidden=!known;
        if(known)for(const render of meters)render(p);
      };
    }
    const renderPrimary=readout(fixed,true);
    let initial,conflict=false;
    function update(){
      const rows=reserves(),chosen=selected();
      const ready=chosen.filter(r=>available(r)&&!pending(r.data)&&!paused(r.data)&&usable(r.data));
      const unknown=chosen.filter(r=>available(r)&&!pending(r.data)&&!paused(r.data)&&!verified(r.data));
      const wait=chosen.filter(r=>available(r)&&!pending(r.data)&&paused(r.data));
      const names=items=>items.map(r=>'#'+r.n).join(' → ');
      const route=names(ready);
      const main=primary(),primarySelected=Number(!!(available(main)||retained(main)));
      const chosenCount=chosen.length+primarySelected;
      const eligibleCount=rows.filter(available).length+Number(available(main));
      const selectedEligible=chosen.filter(available).length+Number(available(main));
      const allEligible=eligibleCount>0&&selectedEligible===eligibleCount&&chosenCount===eligibleCount;
      const plural=n=>n%100>=11&&n%100<=14?'профилей':n%10===1?'профиль':n%10>=2&&n%10<=4?'профиля':'профилей';
      const pool=allEligible?(order.every(available)?'Все профили':'Все доступные профили'):`${chosenCount} ${plural(chosenCount)}`;
      text(cardInfo,pool+' · '+(cycle.checked?`Проверка каждые ${minutes.value} мин`:'Один проход'));
      cardInfo.title=[`Выбрано: ${chosenCount}`,wait.length?`Мало лимита: ${wait.length}`:null,unknown.length?`Без подтверждённых лимитов: ${unknown.length}`:null].filter(Boolean).join(' · ');
      text(scope,info.source==='chat'?'Этот чат':'Общие · Studio');
      text(sequence,route||(chosen.length?'Пока нет готовых':'Отметьте профили ниже'));sequence.title=route;
      const delay=wait.length?(!active?'Мало лимита: ':!state.interval&&wait.some(r=>r.data.spent)?'Исчерпаны: ':'Ждут сброса: ')+names(wait):'';
      waiting.hidden=!delay;text(waiting,delay);waiting.title=delay;
      const total=rows.filter(available).length,count=chosen.length,availableCount=chosen.filter(available).length;
      toggle.checked=total>0&&availableCount===total;toggle.indeterminate=availableCount>0&&availableCount<total;
      toggle.disabled=!state.supported||!total;
      cycle.disabled=!state.supported;minutes.disabled=!cycle.checked||!state.supported;
      text(description,cycle.checked?'Если очередь исчерпана, ждём следующей проверки.':'Один проход: когда лимиты закончатся, задача остановится.');
      const chosenIds=order.filter(r=>r.selected).map(r=>r.n);
      const signature=JSON.stringify([sort,cycle.checked?minutes.value:null,sort==='manual'?chosenIds:chosenIds.sort((a,b)=>a-b)]);
      if(initial===undefined)initial=signature;
      const dirty=active&&signature!==initial;
      save.hidden=active&&!dirty;
      card.dataset.mode=active&&!conflict&&!readFailed&&!dirty?'auto':'off';
      // Never promote an account first discovered by a background read.
      const original=info.rows.find(p=>p.n===mainSlot());
      const idleWait=active&&state.next_check&&!view.state?.busy&&!view.state?.elsewhere;
      const invalid=(!available(main)&&!retained(main))||!original||
        (active&&(state.current||state.primary)&&(!original.selected||!main.data.selected));
      const pause=state.service_pause;
      const planWait=active&&pause?.plan_limit&&pause.until*1000>Date.now();
      const message=conflict?'Настройки изменились в другом окне. Откройте «Авто» заново.':
        !state.supported?'Нужен вход в ChatGPT через Freehand.':invalid?'Проверьте вход в основной профиль.':
        planWait?`Лимит Subscription Sharing · #${pause.slot}. Повтор на том же аккаунте в ${fhQuotaDate(pause.until)}. Это время проверки, не гарантированный сброс.`:
        pause?(!active?'Сохранена пауза сервиса':pause.until*1000>Date.now()?`Пауза сервиса${pause.status>=400?' · '+pause.status:''} · повтор через #${pause.slot} в ${fhQuotaDate(pause.until)}`:`Возобновляем через #${pause.slot}…`):
        idleWait?'Проверим очередь при следующем запросе.':
        state.next_check?'Ожидание лимитов · следующая проверка '+fhQuotaDate(state.next_check):
        active&&!state.current?'Очередь исчерпана. Выберите резерв.':'';
      notice.hidden=!message;text(notice,message);
      const shortIssue=conflict?'Настройки изменились в другом окне':
        readFailed?'Не удалось подтвердить настройки':
        !state.supported?'Недоступно для этого подключения':
        invalid&&!active?'Нет доступного основного профиля':
        dirty?'Изменения не сохранены':
        planWait?`Лимит #${pause.slot} · повтор в ${fhQuotaDate(pause.until)}`:
        active&&pause?'Пауза сервиса'+(pause.until*1000>Date.now()?' · '+fhQuotaDate(pause.until):''):
        idleWait?'Проверим очередь при следующем запросе.':
        active&&state.next_check?'Ожидание · '+(fhQuotaDate(state.next_check)||'проверка'):
        active&&!state.current?'Нет готовых профилей':'';
      const feedback=shortIssue||(active&&state.current?(view.state?.busy||view.state?.elsewhere?`Работает #${state.current} · резервов готово: ${ready.length}`:`Выбран #${state.current} · резервов готово: ${ready.length}`):'');
      text(cardStatus,feedback);cardStatus.hidden=!feedback;
      save.disabled=conflict||readFailed||!state.supported||invalid||(!count&&!cycle.checked);
      if(powerOff)powerOff.disabled=conflict||readFailed||!state.supported;
      if(inheritBtn)inheritBtn.disabled=conflict||readFailed;
      showCheck();
    }
    function createRow(r){
      const line=el('div','fh-route-line'),name=el('label'),chk=el('input');chk.type='checkbox';
      line.dataset.slot=r.n;
      chk.setAttribute('aria-label',`Профиль #${r.n}`);
      chk.onchange=()=>{select(r,chk.checked);update();};
      name.append(chk);line.append(name);
      const render=readout(name);
      const moves=[-1,1].map(delta=>{
        const move=fhButton('fh-move','',()=>{
          const rows=reserves(),other=rows[rows.indexOf(r)+delta];
          if(!other)return;
          const i=order.indexOf(r),j=order.indexOf(other);
          sort='manual';[order[i],order[j]]=[order[j],order[i]];draw();
          (move.disabled?chk:move).focus({preventScroll:true});
          line.scrollIntoView({block:'nearest'});
        },delta<0?'up':'down');
        move.title=`#${r.n} · ${delta<0?'выше':'ниже'}`;move.setAttribute('aria-label',move.title);
        line.append(move);return move;
      });
      return {line,refresh(i,length){
        const ok=available(r);
        if(!ok)line.dataset.blocked='true';else delete line.dataset.blocked;
        line.dataset.ready=String(!!(ok&&usable(r.data)&&!pending(r.data)&&!paused(r.data)));
        line.title=ok&&noMeter(r.data)?'Без счётчика · по ответу API':ok&&r.data.left==null?reason(r.data,false):'';
        chk.checked=(ok||retained(r))&&r.selected;chk.disabled=(!ok&&!(retained(r)&&r.selected))||!state.supported;
        moves[0].disabled=i===0;moves[1].disabled=i===length-1;
        render(r);
      }};
    }
    const empty=el('p','fh-no-reserve','Нет других профилей с входом в Freehand.');
    list.append(heading,empty);
    function draw(){
      const focus=document.activeElement,focused=list.contains(focus);
      const scroll=list.scrollTop,outer=box.scrollTop;
      for(const btn of heading.querySelectorAll('button'))btn.setAttribute('aria-pressed',String(btn.dataset.key===sort));
      const main=primary(),rows=reserves();
      fixed.dataset.slot=mainSlot();renderPrimary(main);
      main?.ui?.line.remove();
      empty.hidden=rows.length>0;
      let previous=heading;
      rows.forEach((r,i)=>{
        r.ui??=createRow(r);
        const {line,refresh}=r.ui;
        if(previous.nextSibling!==line)list.insertBefore(line,previous.nextSibling);
        previous=line;refresh(i,rows.length);
      });
      update();
      if(focused&&document.activeElement!==focus){
        const fallback=focus.isConnected&&!focus.disabled?focus:focus.closest('.fh-route-line')?.querySelector('button:enabled,input:enabled');
        (fallback?.isConnected?fallback:smart).focus({preventScroll:true});
      }
      if(list.scrollTop!==scroll)list.scrollTop=scroll;
      if(box.scrollTop!==outer)box.scrollTop=outer;
    }
    reorder(sort);
    const guide=el('details','fh-route-guide');
    guide.append(el('summary','','Как работает'),
      el('p','','«Все» включает и ожидающих. Сбой или временный пропуск не снимает галочку. Стрелки задают ручной порядок независимо от статуса.'),
      el('p','','Приоритет: полные 5 ч, затем ближайший сброс. Без показаний — после готовых. Если не хватает обоих лимитов, ждём обоих сбросов. Галочки и стрелки меняют только резерв. После выключения каждый агент использует аккаунт своего сервера.'),
      el('p','','Окно читает кэш примерно раз в 10 с, без отдельной проверки лимитов. Резерв → переход: 5 ч — 10% → 2%, неделя — 2% → 1%. В резерв берём от 4% за неделю.'),
      el('p','','Переход без открытия новых вкладок. Если после выбора резерва пропали данные, переход сразу. Без счётчика используется ответ API на реальную задачу.'),
      el('p','','Нажмите на лимит, чтобы отсортировать по остатку, или на «Сброс» — по ближайшему времени. При наведении — точная дата. При сбое подключённого счётчика ждём проверки. Если сервис указал срок сброса, ждём до него.'),
      el('p','','Очередь общая для чата и его помощников. Оставьте исходный сервер включённым.'));
    if(active)bar.append(save);else powerActions.append(save);
    if(info.source==='chat'){
      const inherit=fhButton('btn fh-inherit','Вернуть общие',async()=>{
        if(inherit.disabled)return;
        const yes=await stackedDialog((ask,resolve)=>{
          const heading=el('h2','','Вернуть общие настройки?');
          ask.setAttribute('aria-label',heading.textContent);
          ask.append(heading,el('p','','Для этого чата снова будут действовать настройки Studio, в том числе включение авторежима и выбранные профили.'));
          const actions=el('div','fh-route-actions');
          actions.append(fhButton('btn','Отмена',()=>resolve(false)),fhButton('btn ink','Вернуть',()=>resolve(true)));
          ask.append(actions);
        },'fh-off-confirm');
        if(yes&&sid===view.session&&box.open&&!conflict&&!readFailed)done({action:'inherit'});
      });
      inherit.title='Удалить только индивидуальные настройки чата';
      inheritBtn=inherit;bar.append(inherit);
    }
    if(active){
      const off=fhButton('btn fh-off fh-auto-power','Выключить авто',async()=>{
        if(off.disabled)return;
        off.disabled=true;
        try{
          const yes=await stackedDialog((ask,resolve)=>{
            const heading=el('h2','','Выключить авто?');
            ask.setAttribute('aria-label',heading.textContent);
            const detail=el('p','','Авто для этого чата выключится. Настройки очереди и сохранённые ограничения останутся. Текущий запрос не прервётся.');
            const actions=el('div','fh-route-actions');
            actions.append(fhButton('btn fh-cancel','Отмена',()=>resolve(false)),
                           fhButton('btn fh-off','Выключить авто',()=>resolve(true)));
            ask.append(heading,detail,actions);
          },'fh-off-confirm');
          if(yes&&sid===view.session&&box.open&&!conflict&&!readFailed)done({mode:'off'});
        }finally{off.disabled=conflict||readFailed||!state.supported;}
      });
      powerOff=off;off.setAttribute('aria-describedby','fh-auto-summary');powerActions.append(off);
    }
    const meta=el('div','fh-route-meta');
    meta.append(guide);
    const advanced=el('details','fh-route-advanced');
    const summary=el('summary','','Подробнее');
    advanced.append(summary,advancedHead,fixed,queue,list,notice,mode,description,checkNow,consent,meta,bar);
    box.append(top,card,advanced);
    update();

    // State events can change the active account during a cache read. Never
    // let that older response rewind the route or replace the draft/version.
    let busy=false,closed=false;
    const liveState=()=>view.state?.id===sid?view.state.fh_auto:null;
    let last=JSON.stringify(liveState());
    function apply(next){
      if((next.version??null)!==(info.version??null)||(next.mode==='auto')!==active||(next.source&&info.source&&next.source!==info.source)){
        conflict=true;fhMarkAutoFailure(sid);fhRenderAuto();
      }
      if(!conflict)state={...state,...next};
      draw();
    }
    function changed(){
      if(sid!==view.session)return stop();
      const live=liveState(),stamp=JSON.stringify(live);
      if(!live||last===stamp)return;
      last=stamp;apply(live);
    }
    async function refresh(){
      if(closed||!box.open||sid!==view.session)return stop();
      if(busy||document.hidden)return;
      const before=last;
      busy=true;
      try{
        const next=await api(url,{action:'get'});
        if(closed||!box.open||sid!==view.session)return;
        if(!Array.isArray(next.rows))throw Error('Нет подтверждённых данных');
        readFailed=false;if(!conflict){fhAutoFailureSid=null;fhRenderAuto();}
        const fresh=new Map(next.rows.map(p=>[p.n,p]));
        for(const r of order){r.data=fresh.get(r.n);fresh.delete(r.n);}
        for(const p of fresh.values())order.push(draft(p));
        if(before===last)apply(next);else draw();
        if(!conflict&&sort!=='manual'&&!list.contains(document.activeElement)&&!list.matches(':hover'))reorder(sort);
      }catch{
        // Retain drafts but do not present stale config as confirmed.
        if(!closed&&sid===view.session){readFailed=true;fhMarkAutoFailure(sid);fhRenderAuto();draw();}
      }
      finally{busy=false;}
    }
    const timer=setInterval(refresh,10000);
    stop=()=>{
      closed=true;clearInterval(timer);clearTimeout(checkClock);
      window.removeEventListener('freehand-state',changed);
    };
    window.addEventListener('freehand-state',changed);
  },'fh-routing').finally(()=>stop?.());
  if(!choice||sid!==view.session)return;
  const beforeSave=JSON.stringify(view.state?.fh_auto);
  fhAutoBusySid=sid;fhAutoFailureSid=null;fhRenderAuto();
  let saved;
  try{saved=await api(url,{action:'save',...choice,version:info.version});}
  catch(error){if(sid===view.session)fhMarkAutoFailure(sid);throw error;}
  finally{fhAutoBusySid=null;fhRenderAuto();}
  if(sid!==view.session)return;
  if(JSON.stringify(view.state?.fh_auto)!==beforeSave&&view.state?.fh_auto?.version!==saved.version){
    toast('Настройки изменились в другом окне. Откройте «Авто» заново.');return;
  }
  view.state.fh_auto={...saved,local:info.local};fhRenderAuto();drawSendButton();
  toast(choice.action==='inherit'?'Действуют общие настройки Studio':saved.mode==='off'?'Авто выключено':saved.current?`Следующие запросы: #${saved.current}`:saved.next_check?'Ждём сброса · проверка '+fhQuotaDate(saved.next_check):'Нет доступного резерва. Проверьте очередь.');
});
{
  const b=fhButton('chip','Авто',()=>fhChooseRoute());b.hidden=true;b.id='fh-auto';
  $('model').before(b);window.addEventListener('freehand-state',fhRenderAuto);
}
