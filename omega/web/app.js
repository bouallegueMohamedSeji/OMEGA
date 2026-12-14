'use strict';
// All server text is inserted with textContent; nothing from a task or a model is parsed as HTML.
const $ = (id) => document.getElementById(id);
const S = { status: null, task: null, poll: null, tick: null, wait: null, shown: null, elapsed: 0 };
// Same wording as review.describe.
const VERDICTS = {
  recomputed: 'Done. The exact tool result matched a repeat calculation.',
  accepted_by_user: 'Done. You accepted this answer; its facts were not tested.',
  check_failed: 'The saved answer failed its check.',
};
const ACTIVE = new Set(['CREATED', 'VALIDATED', 'RUNNING', 'CANCEL_REQUESTED']);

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

/* ---------- this PC and the route picker ---------- */
async function loadStatus() {
  const first = !S.status;
  S.status = await api('GET', '/api/status');
  const g = S.status.gpu, chips = [];
  const gib = (m) => (m == null ? '?' : (m / 1024).toFixed(1));
  chips.push([`GPU memory free ${gib(g.vram)} GiB`, g.vram != null && g.vram < 4096]);
  chips.push([g.resident ? `${g.resident} large model loaded` : 'No large model loaded', !!g.resident]);
  for (const [name, p] of Object.entries(S.status.providers)) {
    if (S.status.cloud[name]) chips.push([`${S.status.cloud[name]}: ${p.block ? 'paused' : p.installed ? 'ready' : 'not installed'}`, !!p.block || !p.installed]);
  }
  if (S.status.busy) chips.push(['Working on a task', false]);
  $('machine').replaceChildren(...chips.map(([t, warn]) => el('span', { class: warn ? 'chip warn' : 'chip' }, t)));
  if (first) {
    const groups = [
      ['On this PC', Object.keys(S.status.models).map((k) => [k, `${k} (${S.status.models[k].tag.split(':')[0]})`])],
      ['Exact tools (no model)', Object.entries(S.status.tools)],
      ['Cloud (asks you every time)', Object.entries(S.status.cloud)],
    ];
    for (const [label, items] of groups) {
      const og = el('optgroup', { label });
      for (const [value, text] of items) og.append(el('option', { value }, text));
      $('route').append(og);
    }
    routeChanged();
  }
}

function capFor(r) {
  if (!S.status) return 24000;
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
  $('send').textContent = cloud ? 'Review and send' : 'Send';
  meter();
  stopWaiting();
}

/* ---------- task list ---------- */
async function loadBoard() {
  const rows = await api('GET', '/api/board');
  $('board').replaceChildren(...rows.map((r) => el('li', {},
    el('button', { type: 'button', 'aria-current': String(r.id === S.task), onclick: () => openTask(r.id) },
      el('span', { class: 'title' }, r.title || '(empty)'),
      el('span', { class: 'meta' }, `${r.route} · ${r.message}`)))));
  if (!rows.length) $('board').append(el('li', { class: 'meta' }, 'No tasks yet.'));
}

/* ---------- sending ---------- */
function draft() {
  return { route: route(), mode: mode(), text: $('composer-text').value };
}

async function submit(enqueue = false) {
  stopWaiting();
  const d = draft();
  if (!d.text.trim()) { notify('Type a request first.', true); $('composer-text').focus(); return; }
  if (!S.task) document.querySelectorAll('#conversation .card').forEach((n) => n.remove());  // one plan at a time
  $('send').disabled = $('later').disabled = true;
  try {
    if (enqueue) return started(await api('POST', '/api/send', { ...d, enqueue: true }), 'Saved on this PC. Open it later and choose Run now.');
    notify('Checking where this can run…');
    const plan = await api('POST', '/api/plan', d);
    if (plan.blocked) return blocked(plan, d);
    if (plan.cloud) return confirmCloud(plan, d);
    started(await api('POST', '/api/send', d));
  } catch (e) { notify(e.message || 'Something went wrong.', true); }
  finally { $('send').disabled = false; $('later').disabled = isCloud(route()) || isTool(route()); }
}

function confirmCloud(plan, d) {
  const dlg = $('cloud');
  $('cloud-dest').textContent = plan.destination;
  $('cloud-payload').textContent = plan.payload;
  $('cloud-ok').checked = false;
  $('cloud-send').disabled = true;
  dlg.returnValue = 'no';
  dlg.onclose = async () => {
    if (dlg.returnValue !== 'yes' || !$('cloud-ok').checked) { notify('Not sent. Nothing left your PC.'); return; }
    try { started(await api('POST', '/api/send', { ...d, approved: true, approval: plan.approval })); }
    catch (e) { notify(e.message, true); }
  };
  dlg.showModal();
  $('cloud-payload').focus();
}

function started(res, text) {
  $('composer-text').value = '';
  meter();
  notify(text || 'Started.');
  openTask(res.id);
}

/* A blocked plan becomes a card with the next steps that make sense for that reason. */
function blocked(plan, d) {
  const b = plan.blocked, buttons = [];
  const local = !isCloud(d.route) && !isTool(d.route);
  if (b.action === 'busy_card' && local) {
    if (b.code !== 'local_context_budget') buttons.push(el('button', { type: 'button', class: 'primary', onclick: () => startWaiting(d) }, 'Wait, then run'));
    const cloud = Object.entries(S.status.providers).find(([n, p]) => S.status.cloud[n] && p.installed && !p.block);
    if (cloud) buttons.push(el('button', { type: 'button', onclick: () => useCloud(cloud[0]) }, `Ask ${S.status.cloud[cloud[0]]} instead`));
    if (b.code !== 'local_context_budget') buttons.push(el('button', { type: 'button', class: 'quiet', onclick: () => submit(true) }, 'Save for later'));
  }
  showCard(b.message, 'warn', buttons);
  notify('Nothing has started.');
}

function useCloud(name) {
  $('route').value = name;
  routeChanged();
  submit();
}

function startWaiting(d) {
  stopWaiting();
  const check = async () => {
    if ($('composer-text').value !== d.text || route() !== d.route) return stopWaiting();
    try {
      const plan = await api('POST', '/api/plan', draft());
      if (!plan.blocked) { stopWaiting(); return started(await api('POST', '/api/send', draft()), 'Resources are free. Started.'); }
      notify(`Still waiting: ${plan.blocked.message} Checked ${new Date().toLocaleTimeString()}.`);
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
  render(t);
  const live = t.running || ACTIVE.has(t.status);
  if (live) S.poll = setTimeout(refreshTask, 1500);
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
    showCard(t.message.message, '', [el('button', { type: 'button', class: 'danger', title: 'Ctrl+.', onclick: stop }, 'Stop')], timer);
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

async function show(id) {
  try {
    const r = await api('GET', `/api/task/${encodeURIComponent(id)}/result`);
    S.shown = r;
    await refreshTask();
  } catch (e) { notify(e.message, true); }
}

function answer(t, verdict) {
  $('conversation').append(el('div', { class: 'bubble answer', tabindex: '0', 'aria-label': 'Answer' }, S.shown.output));
  if (t.flagged_sensitive) showCard('Careful: this answer looks like it contains a password or key. Do not paste it anywhere public.', 'warn');
  if (t.status === 'VERIFYING') {
    showCard('Is this answer right? Accepting records that you checked it.', '', [
      el('button', { type: 'button', class: 'primary', onclick: () => act('accept') }, 'Accept'),
      el('button', { type: 'button', class: 'quiet', onclick: () => act('cancel') }, 'Discard'),
      el('button', { type: 'button', class: 'quiet', onclick: () => copy(S.shown.output) }, 'Copy'),
    ]);
  } else {
    showCard(verdict, '', [el('button', { type: 'button', class: 'quiet', onclick: () => copy(S.shown.output) }, 'Copy')]);
  }
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); notify('Copied.'); } catch { notify('Copy failed. Select the text instead.', true); }
}

async function act(verb) {
  try {
    await api('POST', `/api/task/${encodeURIComponent(S.task)}/${verb}`, {});
    notify({ accept: 'Accepted and saved.', cancel: 'Cancelled. The record stays in the journal.', resume: 'Started.' }[verb]);
    stopPolling();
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
  $('view-title').textContent = 'New request';
  $('conversation').replaceChildren(el('p', { class: 'hint' }, 'Ask something. Omega shows where it will run before anything starts, and nothing goes to the cloud without your yes.'));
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
  $('composer-text').addEventListener('input', () => { meter(); stopWaiting(); });
  $('cloud-ok').addEventListener('change', () => { $('cloud-send').disabled = !$('cloud-ok').checked; });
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
  document.addEventListener('keydown', (e) => {
    if (e.ctrlKey && e.key === 'Enter') { e.preventDefault(); submit(); }
    else if (e.ctrlKey && (e.key === 'n' || e.key === 'N')) { e.preventDefault(); newRequest(); }
    else if (e.ctrlKey && e.key === '.') { e.preventDefault(); if (S.task) stop(); }
  });
  loadStatus().then(loadBoard).catch((e) => notify(e.message || 'Could not reach Omega.', true));
  setInterval(() => { if (!S.task || !S.poll) loadStatus().catch(() => {}); }, 30000);
  $('composer-text').focus();
});
