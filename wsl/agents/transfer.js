// A follow-up is held only by its originating page. No stop, background timer,
// credential forwarding, automatic retries or new prompt on a failed turn.
let fhMoving=null,fhFollow=null,fhConfirming=false;
function fhPlainText(){
  const text=$('input').value.trim();
  return text && !/^[!/]/.test(text) && !view.images.length && !view.files.length &&
    !pendingAttachments().length && !attachmentReads.some(r=>r.key===draftKey() && r.error) ? text : '';
}
function fhInterceptFollow(){
  if(fhConfirming || fhFollow || fhMoving)return true;
  if(view.state?.fh_action?.kind!=='transfer' || !fhPlainText())return false;
  void fhArmFollow();return true;
}
async function fhArmFollow(){
  if(fhFollow||fhConfirming||fhMoving||view.sending)return;
  const sid=view.session, a=view.state?.fh_action, text=fhPlainText();
  if(!sid || !text || a?.kind!=='transfer')return;
  fhConfirming=true;
  try {
    const ok=await confirmDialog(`Отправить после ответа профиля #${a.source}?`,
      'Ответ и помощники продолжат работу там. Сообщение отправится только после успешного ответа. Если выбрана очередь чата, применяется она. Оставьте этот чат открытым. Редактирование текста отменит ожидание.', 'После ответа');
    if(!ok||sid!==view.session||text!==fhPlainText()||view.sending)return;
    if(view.state?.fh_action?.revision!==a.revision){toast('Состояние изменилось. Проверьте ответ перед отправкой.');return;}
    fhFollow={sid,source:a.source,revision:a.revision,text};drawSendButton();
  }finally{fhConfirming=false;}
}
async function fhFollowState(){
  const item=fhFollow, s=view.state;
  if(!item)return;
  const {sid,text,source,revision}=item;
  if(view.session!==sid||s?.id!==sid||text!==fhPlainText()||s.busy||s.stopping||view.sending||
      (s.fh_action && s.fh_action.revision!==revision)){
    fhFollow=null;drawSendButton();return;
  }
  if(s.elsewhere || s.fh_action?.kind==='transfer')return;
  fhFollow=null;fhMoving=sid;view.sending=true;drawSendButton();
  try {
    const reply=await api(at('fh-recover'),{kind:'after',source,revision,text});
    if(view.session!==sid || reply.result!=='started')return;
    rememberSent(text);
    if(fhPlainText()===text){$('input').value='';grow();}
    toast('Сообщение отправлено');
  }catch(err){if(view.session===sid)notice(err.message);}
  finally{fhMoving=null;view.sending=false;drawSendButton();}
}
window.addEventListener('freehand-state',fhFollowState);
window.addEventListener('pagehide',()=>{fhFollow=null;});
function fhDrawRecovery(send, typed) {
  const s=view.state, a=s?.fh_action;
  let button=document.getElementById('fh-recover');
  if (!button) {
    button=el('button','fh-recover');button.type='button';button.id='fh-recover';
    send.before(button);button.addEventListener('click',()=>{
      if(fhFollow){fhFollow=null;drawSendButton();toast('Ожидание отменено');return;}
      if(fhPlainText()){void fhArmFollow();return;}
      void fhRecover();
    });
  }
  if(fhFollow && (fhFollow.sid!==view.session || fhPlainText()!==fhFollow.text))fhFollow=null;
  const moving=Boolean(fhMoving && fhMoving===view.session);
  const transfer=a?.kind==='transfer';
  const after=typed && transfer && !!fhPlainText();
  const visible=!s?.busy && (moving || fhFollow || (a && s.id===view.session && (!typed || after)));
  send.hidden=!!visible;button.hidden=!visible;
  if(!visible)return;
  button.disabled=moving;
  button.textContent=moving?'Отправка…':fhFollow?'Отменить ожидание':after?'После ответа':
    transfer?(typeof fhChooseRoute==='function'?'Продолжать здесь':'Прервать и продолжить здесь'):'Продолжить безопасно';
  button.title=fhFollow?'Оставить текст черновиком':after?`Отправить отсюда после завершения ответа #${a.source}`:
    transfer?'Изменить профиль следующих запросов без остановки работы':
    'Продолжить после ошибки с проверкой уже выполненных действий';
}
async function fhRecover(){
  const sid=view.session,a=view.state?.fh_action;
  if(fhMoving||!sid||!a||view.sending)return;
  const transfer=a.kind==='transfer';
  if(transfer && typeof fhChooseRoute==='function'){await fhChooseRoute(true);return;}
  if(transfer && !await confirmDialog(`Передать задачу из #${a.source}?`,
    'Freehand запросит остановку предыдущего ответа и его помощников. Только после подтверждения он продолжит чат с моделью этого профиля. Уже выполненные действия не отменяются.', 'Остановить и продолжить'))return;
  if(view.session!==sid || view.state?.fh_action?.revision!==a.revision || fhMoving || $('input').value.trim() || view.images.length || view.files.length || pendingAttachments().length)return;
  fhMoving=sid;drawSendButton();
  try {
    await api(at('fh-recover'),{kind:a.kind,revision:a.revision});
    if(view.session===sid)toast(transfer?'Задача передана этому профилю':'Продолжаю с проверкой выполненных действий');
  }catch(err){if(view.session===sid)notice(err.message);}
  finally{fhMoving=null;drawSendButton();}
}
