'use strict';
// All server text is inserted with textContent; nothing from a task or a model is parsed as HTML.
const $ = (id) => document.getElementById(id);
const S = { status: null, task: null, poll: null, tick: null, wait: null, shown: null, elapsed: 0, follow: null, wasLive: false };
// Same wording as review.describe.
const VERDICTS = {
  recomputed: 'Done. The exact tool result matched a repeat calculation.',
  accepted_by_user: 'Done. You accepted this answer; its facts were not tested.',
  check_failed: 'The saved answer failed its check.',
};
const ACTIVE = new Set(['CREATED', 'VALIDATED', 'RUNNING', 'CANCEL_REQUESTED']);
const HINT = 'Ask something. Auto runs on this PC when it can. Nothing goes to the cloud without your yes.';

async function api(method, path, body) {
  const res = await fetch(path, {
    method, credentials: 'same-origin', cache: 'no-store',
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  });
  const data = await res.json().catch(() => ({ message: 'Omega stopped responding. Reopen it from OmegaWeb.cmd.' }));
  if (!res.ok) throw data;
  return data;
}

function el(tag, attrs = {}, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === 'class') n.className = v;
    else if (k.startsWith('on')) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  for (const k of kids) if (k != null) n.append(k);
  return n;
}

function notify(text, bad = false) {
  $('notice').textContent = text || '';
  $('notice').classList.toggle('bad', bad);
}

const mmss = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
const route = () => $('route').value;
const mode = () => document.querySelector('input[name=mode]:checked').value;
const isCloud = (r) => !!(S.status && S.status.cloud[r]);
const isTool = (r) => !!(S.status && S.status.tools[r]);
const label = (r) => (S.status && (S.status.cloud[r] || S.status.tools[r])) || r;
const firstLocal = () => Object.keys(S.status.models)[0];

/* ---------- safe Markdown: builds DOM nodes, never HTML strings ---------- */
function inline(text) {
  const out = [];
  const re = /(`[^`\n]+`|\*\*[^*\n]+\*\*)/g;
  let last = 0, m;
  while ((m = re.exec(text))) {
    if (m.index > last) out.push(text.slice(last, m.index));
    const t = m[0];
    out.push(t[0] === '`' ? el('code', {}, t.slice(1, -1)) : el('strong', {}, t.slice(2, -2)));
    last = m.index + t.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function markdown(src) {
  const root = el('div', { class: 'md' });
  const lines = src.replace(/\r\n/g, '\n').split('\n');
  let list = null, para = [];
  const flush = () => {
    if (para.length) root.append(el('p', {}, ...inline(para.join(' '))));
    para = [];
  };
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    if (line.startsWith('```')) {
      flush(); list = null;
      const body = [];
      while (++i < lines.length && !lines[i].startsWith('```')) body.push(lines[i]);
      root.append(el('pre', {}, el('code', {}, body.join('\n'))));
      continue;
    }
    const h = /^(#{1,4})\s+(.*)$/.exec(line);
    const li = /^\s*(?:[-*+]|(\d+)[.)])\s+(.*)$/.exec(line);
    if (h) { flush(); list = null; root.append(el(h[1].length <= 2 ? 'h3' : 'h4', {}, ...inline(h[2]))); }
    else if (li) {
      flush();
      const kind = li[1] ? 'ol' : 'ul';
      if (!list || list.tagName.toLowerCase() !== kind) { list = el(kind); root.append(list); }
      list.append(el('li', {}, ...inline(li[2])));
    } else if (!line.trim()) { flush(); list = null; }
    else { list = null; para.push(line.trim()); }
  }
  flush();
  return root;
}

/* ---------- this PC, trust and the route picker ---------- */
async function loadStatus() {
  const first = !S.status;
  S.status = await api('GET', '/api/status');
  const g = S.status.gpu || {}, chips = [];
  const gib = (m) => (m == null ? '?' : (m / 1024).toFixed(1));
  chips.push(el('span', { class: g.vram != null && g.vram < 4096 ? 'chip warn' : 'chip' }, `GPU memory free ${gib(g.vram)} GiB`));
  chips.push(el('span', { class: g.resident ? 'chip warn' : 'chip' }, g.resident ? `${g.resident} large model loaded` : 'Graphics card free'));
  for (const [name, p] of Object.entries(S.status.providers)) {
    if (!S.status.cloud[name]) continue;
    const trusted = S.status.trusted.includes(name);
    const state = p.block ? 'paused' : !p.installed ? 'not installed' : trusted ? 'trusted' : 'ready';
    const chip = el('span', { class: p.block || !p.installed ? 'chip warn' : trusted ? 'chip trust' : 'chip' }, `${S.status.cloud[name]}: ${state}`);
    if (trusted) chip.append(el('button', { type: 'button', class: 'chip-x', title: `Stop trusting ${S.status.cloud[name]}`,
      'aria-label': `Stop trusting ${S.status.cloud[name]}`, onclick: () => untrust(name) }, '×'));
    chips.push(chip);
  }
  if (S.status.busy) chips.push(el('span', { class: 'chip' }, 'Working on a task'));
  $('machine').replaceChildren(...chips);
  $('autorun').checked = S.status.autorun;
  if (first) {
    const groups = [
      ['Recommended', [['auto', 'Auto (this PC first)']]],
      ['On this PC', Object.keys(S.status.models).map((k) => [k, `${k} (${S.status.models[k].tag.split(':')[0]})`])],
      ['Exact tools (no model)', Object.entries(S.status.tools)],
      ['Cloud (asks you first)', Object.entries(S.status.cloud)],
    ];
    for (const [name, items] of groups) {
      const og = el('optgroup', { label: name });
      for (const [value, text] of items) og.append(el('option', { value }, text));
      $('route').append(og);
    }
    routeChanged();
  }
}

async function untrust(name) {
  await api('POST', '/api/settings', { untrust: name });
  notify(`${label(name)} will ask again before each send.`);
  loadStatus();
}

function capFor(r) {
  if (!S.status) return 24000;
  if (r === 'auto') return Math.min(Math.max(...Object.values(S.status.models).map((m) => m.cap)), 24000);
  return S.status.models[r] ? Math.min(S.status.models[r].cap, 24000) : 24000;
}

function meter() {
  const bytes = new TextEncoder().encode($('composer-text').value).length, cap = capFor(route());
  $('meter').textContent = `${bytes.toLocaleString()} / ${cap.toLocaleString()} bytes`;
  $('meter').classList.toggle('over', bytes > cap);
}

function routeChanged() {
  const r = route(), cloud = isCloud(r), tool = isTool(r);
  for (const input of document.querySelectorAll('input[name=mode]')) {
    input.disabled = tool || (cloud && input.value === 'private');
  }
  if (cloud && mode() === 'private') document.querySelector('input[name=mode][value=balanced]').checked = true;
  $('later').disabled = cloud || tool;
  $('send').textContent = cloud && !S.status.trusted.includes(r) ? 'Review and send' : 'Send';
  meter();
  stopWaiting();
}

/* ---------- task list ---------- */
async function loadBoard() {
  const rows = await api('GET', '/api/board');
  $('board').replaceChildren(...rows.map((r) => el('li', {},
    el('button', { type: 'button', 'aria-current': String(r.id === S.task), onclick: () => openTask(r.id) },
      el('span', { class: 'title' }, el('span', { class: `dot s-${r.status.toLowerCase()}`, 'aria-hidden': 'true' }), r.title || '(empty)'),
      el('span', { class: 'meta' }, `${r.route} · ${r.message}`)))));
  if (!rows.length) $('board').append(el('li', { class: 'meta empty' }, 'No tasks yet. Your requests appear here.'));
}

/* ---------- sending ---------- */
function draft() {
  const d = { route: route(), mode: mode(), text: $('composer-text').value };
  if (S.follow) d.follow = S.follow.id;
  return d;
}

function setFollow(task) {
  S.follow = task;
  $('follow').hidden = !task;
  $('follow-title').textContent = task ? task.title : '';
  if (task) {
    if (route() !== 'auto' && isTool(route())) { $('route').value = 'auto'; routeChanged(); }
    $('composer-text').focus();
  }
}

async function submit(enqueue = false) {
  stopWaiting();
  const d = draft();
  if (!d.text.trim()) { notify('Type a request first.', true); $('composer-text').focus(); return; }
  if (!S.task) document.querySelectorAll('#conversation .card').forEach((n) => n.remove());  // one plan at a time
  $('send').disabled = $('later').disabled = true;
  try {
    if (enqueue) {
      if (d.route === 'auto') d.route = firstLocal();
      return started(await api('POST', '/api/send', { ...d, enqueue: true }), 'Saved on this PC. Turn on auto-run, or open it later and choose Run now.');
    }
    notify('Checking where this can run…');
    const plan = await api('POST', '/api/plan', d);
    const resolved = { ...d, route: plan.route };
    if (plan.blocked) return blocked(plan, resolved);
    if (plan.cloud && !plan.trusted) return confirmCloud(plan, resolved);
    const via = plan.auto ? ` Auto chose ${label(plan.route)}.` : '';
    const res = await api('POST', '/api/send', resolved);
    started(res, res.queued ? 'Omega was busy with another task, so this one is saved. It runs next with auto-run, or press Run now.'
      : (plan.cloud ? `Sent to ${label(plan.route)} (trusted this session).` : 'Started.') + via);
  } catch (e) { notify(e.message || 'Something went wrong.', true); }
  finally { $('send').disabled = false; $('later').disabled = isCloud(route()) || isTool(route()); }
}

function confirmCloud(plan, d) {
  const dlg = $('cloud');
  $('cloud-dest').textContent = plan.destination;
  $('cloud-payload').textContent = plan.payload;
  $('cloud-ok').checked = false;
  $('cloud-trust').checked = false;
  $('cloud-trust-name').textContent = label(d.route);
  $('cloud-send').disabled = true;
  dlg.returnValue = 'no';
  dlg.onclose = async () => {
    if (dlg.returnValue !== 'yes' || !$('cloud-ok').checked) { notify('Not sent. Nothing left your PC.'); return; }
    const trust = $('cloud-trust').checked;
    try {
      started(await api('POST', '/api/send', { ...d, approved: true, approval: plan.approval, trust }),
        trust ? `Sent. ${label(d.route)} is trusted until you close Omega; the × on its chip at the top undoes this.` : 'Sent.');
      if (trust) { await loadStatus(); routeChanged(); }
    } catch (e) { notify(e.message, true); }
  };
  dlg.showModal();
  $('cloud-payload').focus();
}

function started(res, text) {
  $('composer-text').value = '';
  setFollow(null);
  meter();
  notify(text || 'Started.');
  openTask(res.id);
}

/* A blocked plan becomes a card with the next steps that make sense for that reason. */
function blocked(plan, d) {
  const b = plan.blocked, buttons = [];
  const local = !isCloud(d.route) && !isTool(d.route);
  if (b.action === 'busy_card' && local) {
    if (b.code !== 'local_context_budget') buttons.push(el('button', { type: 'button', class: 'primary', onclick: () => startWaiting() }, 'Wait, then run'));
    const cloud = Object.entries(S.status.providers).find(([n, p]) => S.status.cloud[n] && p.installed && !p.block);
    if (cloud && mode() !== 'private') buttons.push(el('button', { type: 'button', onclick: () => useCloud(cloud[0]) }, `Ask ${S.status.cloud[cloud[0]]} instead`));
    if (b.code !== 'local_context_budget') buttons.push(el('button', { type: 'button', class: 'quiet', onclick: () => submit(true) }, 'Save for later'));
  }
  const where = plan.auto ? ' (checked every model on this PC)' : '';
  showCard(b.message + where, 'warn', buttons);
  notify('Nothing has started.');
}

function useCloud(name) {
  $('route').value = name;
  routeChanged();
  submit();
}

function startWaiting() {
  stopWaiting();
  const d = draft();
  const check = async () => {
    if ($('composer-text').value !== d.text || route() !== d.route) return stopWaiting();
    try {
      const plan = await api('POST', '/api/plan', d);
      if (!plan.blocked && !plan.cloud) { stopWaiting(); return started(await api('POST', '/api/send', { ...d, route: plan.route }), 'This PC is ready. Started.'); }
      notify(plan.blocked ? `Still waiting: ${plan.blocked.message} Checked ${new Date().toLocaleTimeString()}.` : 'This PC is still busy; waiting.');
    } catch (e) { stopWaiting(); notify(e.message, true); }
  };
  S.wait = setInterval(check, 15000);
  notify('Waiting. Omega checks every 15 seconds and starts when this PC is ready. Editing the request stops waiting.');
}

function stopWaiting() {
  if (S.wait) { clearInterval(S.wait); S.wait = null; }
}

/* ---------- one task ---------- */
function showCard(text, kind, buttons = [], extra = null) {
  const card = el('div', { class: `card ${kind || ''}` }, el('p', {}, text), extra, buttons.length ? el('div', { class: 'row' }, ...buttons) : null);
  $('conversation').append(card);
  return card;
}

async function openTask(id) {
  stopPolling();
  S.task = id;
  S.shown = null;
  S.wasLive = false;
  await refreshTask();
  loadBoard().catch(() => {});
}

function stopPolling() {
  clearTimeout(S.poll); clearInterval(S.tick); S.poll = S.tick = null;
}

async function refreshTask() {
  const id = S.task;
  if (!id) return;
  let t;
  try { t = await api('GET', `/api/task/${encodeURIComponent(id)}`); }
  catch (e) { notify(e.message, true); return; }
  if (id !== S.task) return;
  const live = t.running || ACTIVE.has(t.status);
  // Fetch a ready answer straight away: one less click, and acceptance still needs it shown.
  if (!live && S.wasLive && ['VERIFYING', 'COMPLETED'].includes(t.status) && !S.shown) {
    S.wasLive = false;
    return show(t.id, true);
  }
  render(t);
  if (live) { S.wasLive = true; S.poll = setTimeout(refreshTask, 1200); }
  else if (S.status && S.status.autorun && ['QUEUED', 'WAITING_RESOURCE'].includes(t.status)) {
    S.wasLive = true;  // auto-run may start it: keep watching, slowly
    S.poll = setTimeout(refreshTask, 5000);
  }
  else { loadBoard().catch(() => {}); loadStatus().catch(() => {}); }
}

function render(t) {
  $('view-title').textContent = t.title || 'Task';
  const c = $('conversation');
  c.replaceChildren(el('div', { class: 'bubble you' }, t.title || ''));
  clearInterval(S.tick);
  if (t.running) {
    S.elapsed = t.elapsed || 0;
    const timer = el('span', { class: 'timer', role: 'timer' }, '');
    const draw = () => { timer.textContent = `${mmss(S.elapsed)} of ${mmss(t.limit)} max`; };
    draw();
    S.tick = setInterval(() => { S.elapsed += 1; draw(); }, 1000);
    showCard(`${t.message.message} ${t.model ? `(${label(t.source)} · ${t.model})` : ''}`, '', [el('button', { type: 'button', class: 'danger', title: 'Ctrl+.', onclick: stop }, 'Stop')], timer);
  } else if (t.status === 'VERIFYING' || t.status === 'COMPLETED') {
    const verdict = t.status === 'COMPLETED' ? (VERDICTS[t.verdict] || 'Done.') : t.message.message;
    if (S.shown && S.shown.id === t.id) answer(t, verdict);
    else showCard(verdict, '', [el('button', { type: 'button', class: 'primary', onclick: () => show(t.id) }, 'Show answer')]);
  } else {
    const kind = ['RECOVERY_REQUIRED', 'FAILED'].includes(t.status) ? 'bad' : 'warn';
    const buttons = [];
    if (t.local_resume && ['QUEUED', 'WAITING_RESOURCE', 'RETRY_WAIT', 'PAUSED'].includes(t.status)) {
      buttons.push(el('button', { type: 'button', class: 'primary', onclick: () => act('resume') }, 'Run now'));
    }
    if (!['COMPLETED', 'CANCELLED', 'FAILED', 'CANCEL_REQUESTED'].includes(t.status)) {
      buttons.push(el('button', { type: 'button', class: 'quiet', onclick: () => act('cancel') }, 'Cancel task'));
    }
    const why = t.reason_message ? ` ${t.reason_message.message}` : '';
    const tip = t.status === 'RECOVERY_REQUIRED' ? ' Run "omega recover" in a console before retrying.' : '';
    showCard(t.message.message + why + tip, kind, buttons);
  }
  if (t.worker_error) showCard(t.worker_error.message, 'bad');
  $('events').replaceChildren(...t.events.map((e) => el('li', {}, el('time', {}, new Date(e.at).toLocaleTimeString()), e.type.replaceAll('.', ' ').replaceAll('_', ' '))));
}

async function show(id, arrived = false) {
  try {
    if (arrived) S.shown = null;
    S.shown = await api('GET', `/api/task/${encodeURIComponent(id)}/result`);
    if (arrived && document.hidden) document.title = '● Answer ready · Omega';
    await refreshTask();
    if (arrived) document.querySelector('#conversation .bubble.answer')?.focus();
  } catch (e) {
    notify(e.message, true);
    if (arrived) { S.shown = null; api('GET', `/api/task/${encodeURIComponent(id)}`).then(render).catch(() => {}); }
  }
}

function answer(t, verdict) {
  const meta = t.model ? `${label(t.source)} · ${t.model}` : label(t.tool || t.source);
  $('conversation').append(el('div', { class: 'bubble answer', tabindex: '0', 'aria-label': `Answer from ${meta}` },
    el('div', { class: 'who' }, meta), markdown(S.shown.output)));
  if (t.flagged_sensitive) showCard('Careful: this answer looks like it contains a password or key. Do not paste it anywhere public.', 'warn');
  const copyBtn = el('button', { type: 'button', class: 'quiet', onclick: () => copy(S.shown.output) }, 'Copy');
  if (t.status === 'VERIFYING') {
    showCard('Is this answer right? Accepting records that you checked it.', '', [
      el('button', { type: 'button', class: 'primary', onclick: () => act('accept') }, 'Accept'),
      el('button', { type: 'button', class: 'quiet', onclick: () => act('cancel') }, 'Discard'), copyBtn,
    ]);
  } else {
    const buttons = [copyBtn];
    if (t.can_follow) buttons.unshift(el('button', { type: 'button', class: 'primary', onclick: () => setFollow({ id: t.id, title: t.title }) }, 'Ask a follow-up'));
    showCard(verdict, '', buttons);
  }
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); notify('Copied.'); } catch { notify('Copy failed. Select the text instead.', true); }
}

async function act(verb) {
  try {
    await api('POST', `/api/task/${encodeURIComponent(S.task)}/${verb}`, {});
    notify({ accept: 'Accepted and saved. You can ask a follow-up now.', cancel: 'Cancelled. The record stays in the journal.', resume: 'Started.' }[verb]);
    stopPolling();
    if (verb === 'resume') S.wasLive = true;
    await refreshTask();
    loadBoard().catch(() => {});
  } catch (e) { notify(e.message, true); }
}

async function stop() {
  notify('Stopping… waiting for Omega to confirm.');
  await act('cancel');
}

function newRequest() {
  stopPolling();
  S.task = S.shown = null;
  setFollow(null);
  $('view-title').textContent = 'New request';
  $('conversation').replaceChildren(el('p', { class: 'hint' }, HINT));
  $('events').replaceChildren();
  loadBoard().catch(() => {});
  $('composer-text').focus();
}

/* ---------- wiring ---------- */
document.addEventListener('DOMContentLoaded', () => {
  $('composer').addEventListener('submit', (e) => { e.preventDefault(); submit(); });
  $('later').addEventListener('click', () => submit(true));
  $('new').addEventListener('click', newRequest);
  $('route').addEventListener('change', routeChanged);
  $('follow-x').addEventListener('click', () => setFollow(null));
  $('composer-text').addEventListener('input', () => { meter(); stopWaiting(); });
  $('cloud-ok').addEventListener('change', () => { $('cloud-send').disabled = !$('cloud-ok').checked; });
  $('autorun').addEventListener('change', async (e) => {
    const on = e.target.checked;
    try {
      await api('POST', '/api/settings', { autorun: on });
      notify(on ? 'Saved local tasks will start by themselves when this PC is free (checked every 15 s while Omega is open).' : 'Auto-run is off.');
    } catch (err) { e.target.checked = !on; notify(err.message, true); }
  });
  $('attach').addEventListener('change', async (e) => {
    const f = e.target.files[0];
    if (!f) return;
    if (f.size > 24000) { notify(`${f.name} is too large (over 24,000 bytes).`, true); e.target.value = ''; return; }
    const text = await f.text();
    const box = $('composer-text');
    box.value += `${box.value ? '\n\n' : ''}--- ${f.name} ---\n${text}`;
    e.target.value = '';
    meter();
  });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) document.title = 'Omega'; });
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); submit(); }
    else if (e.ctrlKey && (e.key === 'n' || e.key === 'N')) { e.preventDefault(); newRequest(); }
    else if (e.ctrlKey && e.key === '.') { e.preventDefault(); if (S.task) stop(); }
  });
  $('conversation').replaceChildren(el('p', { class: 'hint' }, HINT));
  loadStatus().then(loadBoard).catch((e) => notify(e.message || 'Could not reach Omega.', true));
  setInterval(() => { if (!S.poll) loadStatus().catch(() => {}); }, 30000);
  setInterval(() => { if (!S.task) loadBoard().catch(() => {}); }, 20000);  // auto-run can start tasks in the background
  $('composer-text').focus();
});
