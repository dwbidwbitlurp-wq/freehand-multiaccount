// Routing belongs to this conversation. Changing it never stops a running agent.
const fhRouteNotes={checking:'Ожидание свежих данных',unmetered:'Без счётчика: переключение по явному ответу API о квоте',low:'Открыт резерв. Переключение при 5% или потере данных.',
  five:'Достигнут порог 5%',signal:'После подгрузки потеряна связь с лимитами',
  quota:'API сообщил об исчерпании квоты',reserve:'Мало лимита, резервов нет',
  blocked:'Проверьте доступ к профилю',unknown:'Нет подтверждённых лимитов',error:'Проверьте очередь'};
function fhRenderAuto(){
  const b=document.getElementById('fh-auto');if(!b)return;
  const s=view.state,r=s?.fh_auto||{};
  b.hidden=!view.session||s?.id!==view.session;
  if(b.hidden)return;
  const active=r.mode==='auto', pinned=r.mode==='pin';
  b.dataset.mode=active?'auto':pinned?'pin':'';
  b.textContent=active?`Авто · ${r.current?'#'+r.current:'пауза'}${r.warm?' → #'+r.warm:''}`:pinned?`Профиль #${r.current}`:'Авто';
  b.title=(fhRouteNotes[r.reason]||'Профили для этого чата и всех его помощников')+(r.open_error?' · Не удалось открыть окно':'');
  b.setAttribute('aria-label',`${b.textContent}. ${b.title}`);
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
    const title=el('h3','','Авто · этот чат');box.setAttribute('aria-label',title.textContent);
    const rows=info.rows, list=el('div','fh-order'), bar=el('div','fh-route-actions');
    const note=el('p','fh-help',info.supported?'Выберите профили по приоритету. Первый доступный — для следующих запросов чата и всех помощников.':'Доступно только при прямом входе ChatGPT в Freehand.');
    const status=el('p','fh-route-state',info.mode==='auto'?`Авто · ${info.current?'#'+info.current:'очередь исчерпана'}${info.warm?' · резерв #'+info.warm:''}`:info.mode==='pin'?`Закреплён #${info.current}`:'Сейчас — профиль открытого окна');
    const save=fhButton('btn ink','Включить авто',()=>done({mode:'auto',order:rows.filter(p=>p.selected&&!p.blocked).map(({n,key,unknown})=>({n,key,unknown}))}));
    const label=p=>p.blocked?'Проверьте доступ':p.signal?`${p.left}%`:p.left!=null?`Кэш ${p.left}%`:'Лимит неизвестен';
    function update(){save.disabled=!info.supported||!rows.some(p=>p.selected&&!p.blocked);}
    function draw(){
      list.replaceChildren();
      rows.forEach((p,i)=>{
        const line=el('div','fh-route-line'),name=el('label'),chk=el('input');chk.type='checkbox';
        line.dataset.slot=p.n;chk.checked=p.selected&&!p.blocked;chk.disabled=p.blocked||!info.supported;
        chk.onchange=()=>{p.selected=chk.checked;p.unknown=!p.signal&&chk.checked;update();};
        name.append(chk,el('b','',`#${p.n}`),el('span','',label(p)+(p.n===info.local?' · здесь':'')+(p.spent?' · пройден':'')));
        line.append(name);
        for(const [delta,text] of [[-1,'↑'],[1,'↓']]){
          const to=i+delta,move=fhButton('btn',text,()=>{
            [rows[i],rows[to]]=[rows[to],rows[i]];draw();
            list.children[to].querySelector('input').focus();
          });
          move.title=`#${p.n} · ${delta<0?'выше':'ниже'}`;move.setAttribute('aria-label',move.title);
          move.disabled=to<0||to>=rows.length;line.append(move);
        }
        list.append(line);
      });update();
    }
    if(!info.mode||info.mode==='off')if(here&&!here.blocked&&here.signal)here.selected=true;
    draw();
    const hint=el('p','fh-help','Проверка каждые 10 с. При 10% откроется следующий профиль с этим чатом. При 5% или сбое проверки после подгрузки — переход. Без счётчика — по явному ответу API о квоте.');
    const caution=el('p','fh-help','Выбранные аккаунты получат контекст и будут расходовать свои лимиты. Запущенные команды не перезапускаются. Не останавливайте исходный сервер.');
    if(info.mode==='pin'||info.mode==='auto'){
      save.textContent='Применить с начала';
      bar.append(fhButton('btn','Выключить',()=>done({mode:'off'})));
    }
    if(info.supported&&here&&!here.blocked)bar.append(fhButton('btn',`Только #${here.n}`,()=>done(pin())));
    bar.append(fhButton('btn','Отмена',()=>done(null)),save);
    box.append(title,status,note,list,hint,caution,bar);
  },'fh-routing');
  if(!choice||sid!==view.session)return;
  const saved=await api(url,{action:'save',...choice,version:info.version});
  if(sid!==view.session)return;
  view.state.fh_auto=saved;fhRenderAuto();drawSendButton();
  toast(saved.mode==='off'?'Авто выключено':saved.current?`Следующие запросы: #${saved.current}`:'Нет доступного резерва. Проверьте очередь.');
});
{
  const b=fhButton('chip','Авто',()=>fhChooseRoute());b.hidden=true;b.id='fh-auto';
  $('model').before(b);window.addEventListener('freehand-state',fhRenderAuto);
}
