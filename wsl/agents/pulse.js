// Appended after panel.js. show(ev) forwards live events before Freehand renders them.
const fhPulseEvent = (() => {
  const key = 'freehand.fhPulse.v1';
  const prefs = {enabled:true, helpers:false, volume:80};
  try {
    const stored = JSON.parse(localStorage.getItem(key));
    if (stored) {
      if (typeof stored.enabled === 'boolean') prefs.enabled = stored.enabled;
      prefs.helpers = stored.helpers === true;
      if (Number.isInteger(stored.volume) && stored.volume > 0 && stored.volume <= 100) prefs.volume = stored.volume;
    }
  } catch {} // Private windows can deny storage.

  const ring = fhButton('fh-context', '', showContext);
  const value = el('span');
  ring.append(value);
  const sound = fhButton('icon fh-sound', '', toggle);
  const options = fhButton('icon fh-sound-options', '', settings, 'down');
  options.title = 'Настройки звука';
  options.setAttribute('aria-label', options.title);
  const controls = el('div', 'fh-pulse');
  const audioButtons = el('div', 'fh-audio');
  audioButtons.append(sound, options);
  controls.append(ring, audioButtons);
  document.querySelector('#head .head-tools').prepend(controls);

  // This is the last request size, not the chat transcript or a lifetime total.
  let detail;
  function context() {
    if (detail && detail.sid !== view.session) {
      detail.close(null);
      detail = null;
    }
    const state = view.session && view.state?.id === view.session ? view.state : null;
    const n = state?.context_tokens, max = state?.context_window;
    const count = Number.isFinite(n) && n > 0;
    const capacity = Number.isFinite(max) && max > 0;
    const known = count && capacity;
    const percent = known ? n / max * 100 : 0;
    const label = !known ? '—' : percent < 1 ? '<1%' : `${Math.floor(percent)}%`;
    ring.hidden = !view.session;
    value.textContent = label;
    ring.style.setProperty('--load', Math.min(100, percent) + '%');
    ring.dataset.level = !known ? 'unknown' : percent >= 95 ? 'high' : percent >= 80 ? 'warm' : 'normal';
    ring.title = known ? `Контекст чата: ${fhNum(n)} из ${fhNum(max)} токенов (${label})` : 'Контекст чата · нет оценки';
    ring.setAttribute('aria-label', ring.title);
    if (!detail) return;
    detail.pct.textContent = label;
    detail.track.dataset.level = ring.dataset.level;
    detail.fill.style.width = Math.min(100, percent) + '%';
    detail.used.textContent = count ? fhNum(n) : '—';
    detail.limit.textContent = capacity ? fhNum(max) : '—';
    detail.left.textContent = known ? fhNum(Math.max(0, max - n)) : '—';
    detail.hint.textContent = !count ? 'Пока нет данных о размере запроса.' : !capacity ? 'Размер окна модели не указан.' :
      'Здесь показан размер последнего запроса. Длинную переписку модель может получать в сокращённом виде.';
  }
  function closeRow(done) {
    const row = el('div','row');
    row.append(fhButton('btn ink','Закрыть',()=>done(null)));
    return row;
  }
  async function showContext() {
    if (!view.session) return;
    const current = {sid:view.session};
    await openDialog((box, done) => {
      box.setAttribute('aria-label', 'Контекст чата');
      const header = el('div','fh-context-header');
      const pct = el('strong','fh-percent');
      header.append(el('h2','','Контекст чата'), pct);
      const track = el('div','fh-track'), fill = el('span');
      track.append(fill);
      const list = el('dl','fh-token-counts');
      function item(label) {
        const number = el('dd');
        list.append(el('dt','',label), number);
        return number;
      }
      const hint = el('p','fh-context-hint');
      detail = Object.assign(current, {pct, track, fill, close:done, hint,
        used:item('Последний запрос'), limit:item('Окно модели'), left:item('Осталось примерно')});
      box.append(header, track, el('div','fh-token-unit','Токены'), list, hint, closeRow(done));
      context();
    }, 'fh-context-dialog');
    if (detail === current) detail = null;
  }

  // A soft plucked pair, a low falling third and a syncopated call. Helpers answer higher and quieter.
  const tunes = {
    done: [[0, 440], [.105, 659]],
    error: [[0, 349], [.145, 277]],
    attention: [[0, 523], [.095, 698], [.26, 587]],
  };
  let audio;
  function paint() {
    const on = prefs.enabled;
    const ready = audio?.state === 'running';
    sound.title = !on ? 'Включить звуки' : ready ? 'Выключить звуки' : 'Звук включён · нажмите на страницу для активации';
    sound.setAttribute('aria-label', sound.title);
    sound.setAttribute('aria-pressed', String(on));
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('aria-hidden', 'true');
    const path = document.createElementNS(svg.namespaceURI, 'path');
    path.setAttribute('d', 'M3 9h4l5-4v14l-5-4H3z ' + (on ? 'M16 9q3 3 0 6M19 6q6 6 0 12' : 'M16 10l5 5m0-5-5 5'));
    svg.append(path);
    sound.replaceChildren(svg);
  }
  // Never create/resume from an event stream, or replay sounds missed before a gesture.
  function unlock() {
    if (audio?.state === 'running') return;
    try {
      if (!audio) {
        audio = new (window.AudioContext || window.webkitAudioContext)();
        audio.onstatechange = paint;
      }
      return audio.resume();
    } catch (err) { return Promise.reject(err); }
  }
  function arm() {
    if (prefs.enabled) unlock()?.catch(() => {});
  }
  document.addEventListener('click', arm, true);
  document.addEventListener('keydown', arm, true);
  function play(kind, helper = false) {
    if (audio?.state !== 'running') return;
    for (const [delay, hz] of tunes[kind]) {
      const osc = audio.createOscillator(), env = audio.createGain();
      const start = audio.currentTime + .012 + delay;
      osc.frequency.value = hz * (helper ? 1.25 : 1);
      env.gain.setValueAtTime(0, start);
      env.gain.linearRampToValueAtTime(prefs.volume * (helper ? .00075 : .0012), start + .018);
      env.gain.exponentialRampToValueAtTime(.00001, start + .34);
      osc.connect(env).connect(audio.destination);
      osc.start(start);
      osc.stop(start + .36);
    }
  }
  function save() {
    try { localStorage.setItem(key, JSON.stringify(prefs)); } catch {}
    paint();
  }
  function toggle() {
    prefs.enabled = !prefs.enabled;
    if (prefs.enabled) arm();
    else {
      cancel();
      if (audio) { audio.close().catch(() => {}); audio = null; }
    }
    save();
    update();
  }
  function settings() {
    openDialog((box, done) => {
      box.setAttribute('aria-label', 'Настройки звука');
      box.append(el('h2','','Звуковые уведомления'));
      function check(text, checked, change) {
        const label = el('label','fh-pulse-line'), input = el('input');
        input.type = 'checkbox'; input.checked = checked; input.onchange = change;
        label.append(input, text); box.append(label);
      }
      check('Уведомления в открытом чате', prefs.enabled, toggle);
      check('Включать уведомления агентов', prefs.helpers, () => {
        prefs.helpers = !prefs.helpers;
        if (pending?.helper) cancel();
        save(); update();
      });
      const line = el('label','fh-pulse-line'), slider = el('input'), level = el('output','',prefs.volume + '%');
      slider.type = 'range'; slider.min = '1'; slider.max = '100'; slider.value = prefs.volume;
      slider.oninput = () => { prefs.volume = Number(slider.value); level.textContent = prefs.volume + '%'; save(); };
      line.append('Громкость', slider, level);
      box.append(line, closeRow(done));
    }, 'fh-audio-dialog');
  }

  // One short burst -> one sound; an error or a limit outranks normal completion.
  const prompts = ['needs_input','waiting_for_input','approval_required'];
  let pending, timer, quietUntil = 0;
  function cancel() { clearTimeout(timer); pending = null; }
  function signal(status, helper = false) {
    if (!prefs.enabled || !view.session || audio?.state !== 'running') return;
    let kind;
    if (status === 'replied' || status === 'done') kind = 'done';
    else if (status === 'error') kind = 'error';
    else if (['context_full','stopped_usage_limit','stopped_max_turns','stopped_max_cost',
              'stopped_refusal', ...prompts].includes(status)) kind = 'attention';
    else return; // manual stops, retries and unknown statuses are silent
    const rank = ({done:1, attention:3, error:5})[kind] + (helper ? 0 : 1);
    if (pending && pending.rank >= rank) return;
    const sid = view.session;
    if (!pending) {
      const wait = quietUntil - Date.now();
      if (wait > 0 && helper && kind === 'done') return;
      timer = setTimeout(() => {
        const next = pending;
        pending = null;
        if (sid !== view.session || !prefs.enabled || !next) return;
        quietUntil = Date.now() + 2400;
        play(next.kind, next.helper);
      }, Math.max(320, wait));
    }
    pending = {kind, helper, rank};
  }

  // A baseline at turn start, then only while the turn or observed helpers run.
  // Reuse panel reads, including in-flight ones. Never announce historical jobs.
  let watch, session, lastSeq;
  async function poll(w) {
    if (w !== watch || w.sid !== view.session) return;
    const final = !atWork(view.state);
    try {
      const cache = fhLast?.sid === w.sid ? fhLast : null;
      const data = await (cache?.wait || (cache?.data && Date.now() - cache.time < 1200 ? cache.data : fhJobs(w.sid)));
      if (w !== watch || w.sid !== view.session) return;
      const seen = new Map();
      let running = false;
      for (const a of data.agents) {
        const id = `${a.slot}:${a.legacy}:${a.name}:${a.started}`;
        seen.set(id, a.status);
        if (w.seen && w.seen.get(id) !== a.status) signal(a.status, true);
        running ||= a.status === 'running';
      }
      w.seen = seen;
      w.running = running;
      w.failures = 0;
    } catch { if (++w.failures >= 3) w.running = false; }
    if (watch !== w || w.sid !== view.session) return;
    if (atWork(view.state) || w.running || !final) {
      w.timer = setTimeout(() => poll(w), atWork(view.state) || w.running ? 3600 : 1300);
    } else watch = null;
  }
  function update() {
    context();
    if (session !== view.session) {
      session = view.session; lastSeq = null; quietUntil = 0; cancel();
    }
    if (watch && (watch.sid !== session || !prefs.enabled || !prefs.helpers)) {
      clearTimeout(watch.timer); watch = null;
    }
    if (!watch && session && view.state?.id === session && prefs.enabled && prefs.helpers && atWork(view.state)) {
      watch = {sid:session, failures:0};
      void poll(watch);
    }
  }
  addEventListener('freehand-state', update);
  paint(); update();
  return ev => {
    if (view.replaying || !prefs.enabled || !view.session || (ev.state?.id && ev.state.id !== view.session)) return;
    if (ev.type === 'hello' && !ev.resumed) lastSeq = null;
    if (ev.type !== 'turn_end' && !(ev.type === 'external' && ev.done) &&
        !(ev.type === 'idle' && ev.problem) && !prompts.includes(ev.type)) return;
    if (session !== view.session) update();
    if (Number.isSafeInteger(ev.seq)) {
      if (lastSeq != null && ev.seq <= lastSeq) return;
      lastSeq = ev.seq;
    }
    if (ev.type === 'external') {
      const end = ev.history?.findLast(e => ['turn_end','interrupt','user'].includes(e.type));
      signal(end?.type === 'turn_end' ? end.status : end?.type === 'interrupt' ? 'interrupted' : 'done');
    } else signal(ev.type === 'turn_end' ? ev.status : 'needs_input');
  };
})();
