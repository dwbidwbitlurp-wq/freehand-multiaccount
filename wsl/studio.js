// A pending choice and the request already on the wire are independent.
function studioPaintWire() {
  const s = view.state, chip = $('model'), pop = document.querySelector('.studio-fast');
  const wire = s && s.id === view.session && (s.busy || s.elsewhere) ? s.studio_wire : null;
  const value = wire?.reported || wire?.sent;
  const different = wire?.model && wire.model !== modelNow();
  const pending = s?.pending?.reasoning_effort;
  const prefix = !wire?.live ? 'Последний запрос' : wire.reported ? 'Ответ API' : 'В запросе';
  const line = wire ? `${prefix}: ${value || 'effort не задан'}${different ? ' · ' + wire.model : ''}` : '';
  const after = pending && pending !== value ? `После завершения: ${pending}` : '';
  const title = [line, wire?.reported && wire.sent !== value ? `Запрошено: ${wire.sent || 'не задано'}` : '', after && `После завершения работы и сообщений в очереди: ${pending}`].filter(Boolean).join('\n');
  const mode = value ? (wire.live ? 'live' : 'last') : '';
  if (chip) {
    if (!chip.dataset.studioTooltip || chip.title !== chip.dataset.studioTooltip) chip.dataset.studioBase = chip.title;
    chip.title = chip.dataset.studioTooltip = [title, chip.dataset.studioBase].filter(Boolean).join('\n');
  }
  if (!pop) return;
  const info = pop.querySelector('.studio-wire-info');
  if (!info) return;
  info.hidden = !wire && !after;
  info.textContent = [line, after].filter(Boolean).join(' · ');
  info.title = title;
  info.dataset.studioWire = mode;
  for (const dot of pop.querySelectorAll('[data-level]')) {
    const mark = !different && dot.dataset.level === value ? mode : '';
    dot.dataset.studioWire = mark;
    dot.title = dot.dataset.label + (mark ? ` · ${line}` : '');
    dot.setAttribute('aria-label', dot.title);
  }
}
window.addEventListener('freehand-state', studioPaintWire);

// The compact view doesn't fetch or render the catalog. The model name opens it.
function studioEffort() {
  syncModels();
  const anchor = $("model");
  if (toggleMenuClosed(anchor)) return;
  const model = modelNow(), offered = effortsFor(model);
  if (!offered.length) { pickModelAndEffort(); return; }
  closeMenus();
  view.menuFrom = anchor;
  anchor.setAttribute("aria-expanded", "true");
  const current = effortNow(), active = current === "persistent";
  const pop = el("div", "pop studio-fast" + (active ? " studio-active" : ""));
  pop.setAttribute("role", "dialog");
  pop.setAttribute("aria-label", "Model and reasoning effort");
  const button = (cls, title, action) => {
    const b = el("button", cls);
    b.type = "button";
    b.title = title;
    b.setAttribute("aria-label", title);
    b.addEventListener("click", action);
    return b;
  };
  const glyph = path => {
    const svg = icon("activity");
    svg.firstElementChild.setAttribute("d", path);
    return svg;
  };
  const label = effortName(current, offered);
  const header = el("div", "studio-fast-head");
  const name = button("studio-model-name", `Choose model · ${model}`, () => { closeMenus(); pickModelAndEffort(); });
  const level = el("strong", "", label);
  const sub = el("span", "studio-model-label");
  sub.append(el("span", "", modelLabel(model)), icon("chev"));
  name.append(level, sub);
  header.append(name);
  const controls = el("div", "studio-controls"), rail = el("div", "studio-rail");
  controls.setAttribute("role", "group");
  controls.setAttribute("aria-label", "Reasoning effort");
  controls.append(rail);
  pop.append(header, controls);

  // Keep the selected state visible after a single click, but never reopen a
  // menu the user dismissed while Freehand was applying the change.
  let applying = false;
  const choose = async (value, dragged = false) => {
    if (applying || model !== modelNow()) return;
    if (value !== "persistent" && !active && !dragged) {
      closeMenus();
      if (current !== value) await setEffort(value); else input.focus();
      return;
    }
    if (value === current) return;
    applying = true;
    await setEffort(value, false);
    if (!pop.isConnected) return;
    closeMenus();
    if (model === modelNow() && effortNow() === value) studioEffort();
  };
  const fixed = offered.filter(e => e !== "persistent");
  const previous = view.state?.studio_previous_effort || view.state?.reasoning_effort || view.overview?.reasoning_effort;
  const restore = fixed.includes(previous) ? previous : fitEffort("high", fixed);
  if (active && fixed.length) {
    const reset = button("studio-reset", `Вернуть ${effortName(restore, fixed)}`, () => choose(restore));
    reset.append(icon("rewind"));
    header.append(reset);
  }
  const steps = [];
  let drag, preview;
  function highlight(step) {
    if (preview === step) return;
    preview?.node.classList.remove("studio-preview");
    preview = step;
    step?.node.classList.add("studio-preview");
    level.textContent = step?.text || label;
  }
  for (const effort of fixed) {
    const text = effortName(effort, fixed);
    const dot = button("studio-dot", text, () => choose(effort));
    dot.setAttribute("aria-pressed", String(effort === current));
    const step = {node: dot, value: effort, text};
    steps.push(step);
    dot.onpointerenter = dot.onfocus = () => { if (!drag) highlight(step); };
    dot.onpointerleave = dot.onblur = () => { if (!drag) highlight(null); };
    rail.append(dot);
  }
  if (offered.includes("persistent")) {
    const infinity = button("persistent", active ? `Вернуть ${effortName(restore, fixed)}` : "Persistent", () => choose(active ? restore : "persistent"));
    infinity.append(glyph("M12 12C9.5 9 8 7.5 6.5 7.5a4.5 4.5 0 0 0 0 9C8 16.5 9.5 15 12 12s4-4.5 5.5-4.5a4.5 4.5 0 0 1 0 9C16 16.5 14.5 15 12 12Z"));
    infinity.setAttribute("aria-label", "Persistent");
    infinity.setAttribute("aria-pressed", String(active));
    steps.push({node: infinity, value: "persistent", text: "Persistent"});
    controls.append(infinity);
  }
  // Capture on the group (not a button): the browser's follow-up click
  // targets the group. Keyboard and assistive clicks still use the buttons.
  const nearest = x => steps.reduce((a, b) => Math.abs(a.x - x) < Math.abs(b.x - x) ? a : b);
  controls.onpointerdown = event => {
    if (!event.isPrimary || event.button !== 0 || applying || drag) return;
    for (const step of steps) {
      const r = step.node.getBoundingClientRect();
      step.x = r.left + r.width / 2;
    }
    controls.setPointerCapture(event.pointerId);
    const start = nearest(event.clientX);
    drag = {id: event.pointerId, start};
    controls.classList.add("dragging");
    highlight(start);
  };
  controls.onpointermove = event => {
    if (drag?.id === event.pointerId) highlight(nearest(event.clientX));
  };
  controls.onlostpointercapture = controls.onpointercancel = event => {
    if (drag?.id !== event.pointerId) return;
    controls.classList.remove("dragging");
    drag = null;
    highlight(null);
  };
  controls.onpointerup = event => {
    if (drag?.id !== event.pointerId) return;
    const end = nearest(event.clientX), moved = end !== drag.start;
    const value = active && !moved && end.value === "persistent" ? restore : end.value;
    controls.onpointercancel(event);
    void choose(value, moved);
  };
  controls.addEventListener("keydown", event => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const buttons = [...controls.querySelectorAll("button")], i = buttons.indexOf(event.target);
    const next = event.key === "Home" ? 0 : event.key === "End" ? buttons.length - 1
      : i + (event.key === "ArrowRight" ? 1 : -1);
    event.preventDefault();
    buttons[next]?.focus();
  });
  for (const step of steps) {
    step.node.dataset.level = step.value;
    step.node.dataset.label = step.node.title;
  }
  const info = el('div', 'studio-wire-info');
  info.setAttribute('role','status');
  pop.append(info);
  document.body.append(pop);
  studioPaintWire();
  const box = anchor.getBoundingClientRect();
  const left = Math.max(8, Math.min((box.left + box.right - pop.offsetWidth) / 2, innerWidth - pop.offsetWidth - 8));
  pop.style.left = `${Math.round(left)}px`;
  pop.style.top = `${Math.max(8, Math.round(box.top - pop.offsetHeight - 7))}px`;
  (controls.querySelector('[aria-pressed="true"]') || name).focus({ preventScroll: true });
  watchMenu(pop, anchor);
}
