// The native input keeps drafts, attachments, Enter, and Stop. Only an explicit
// click while the draft is empty starts a recovery action.
let fhMoving = null;
function fhDrawRecovery(send, typed) {
  const s=view.state, a=s?.fh_action;
  let button=document.getElementById('fh-recover');
  if (!button) {
    button=el('button','fh-recover');button.type='button';button.id='fh-recover';
    send.before(button);button.addEventListener('click',fhRecover);
  }
  const moving=Boolean(fhMoving && fhMoving===view.session);
  const visible=!typed && !s?.busy && (moving || (a && s.id===view.session));
  send.hidden=!!visible;button.hidden=!visible;
  if(!visible)return;
  button.disabled=moving;
  const transfer=a?.kind==='transfer';
  button.textContent=moving?'Ожидаю…':transfer?'Продолжить здесь':'Продолжить безопасно';
  button.title=transfer?`Запросить остановку в профиле #${a.source} и продолжить здесь`:
    'Продолжить после ошибки с проверкой уже выполненных действий';
}
async function fhRecover(){
  const sid=view.session,a=view.state?.fh_action;
  if(fhMoving||!sid||!a||view.sending)return;
  const transfer=a.kind==='transfer';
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
