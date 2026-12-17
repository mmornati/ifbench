const DATA = JSON.parse(document.getElementById('data').textContent);
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"]/g,
  (c) => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const groups = [...new Set(DATA.records.map(r => r.group))].sort();
function fill(sel, values, label) {
  sel.innerHTML = values.map(v => `<option value="${esc(v)}">${esc(label ? label(v) : v)}</option>`).join('');
}
function render() {
  const g = $('#group').value, t = $('#task').value, e = $('#epoch').value;
  const task = DATA.tasks[t] || {};
  $('#prompt').textContent = task.prompt || '(task prompt not available)';
  const runs = DATA.records.filter(r => r.group === g && r.task_id === t &&
    (e === 'all' || String(r.epoch) === e));
  const arms = [...new Set(runs.map(r => r.arm))].sort((a, b) =>
    (a !== DATA.baseline) - (b !== DATA.baseline) || a.localeCompare(b));
  $('#runs').innerHTML = arms.map(a => runs.filter(r => r.arm === a).map(col).join('')).join('')
    || '<p class="muted">No runs for this selection.</p>';
}
function col(r) {
  const q = r.quality || {}, byCall = {};
  (q.findings || []).forEach(f => (byCall[f.call] ||= []).push(f));
  const status = r.success === true ? '<span class="badge ok">pass</span>'
    : r.success === false ? '<span class="badge bad">fail</span>' : '<span class="badge">n/a</span>';
  const extra = [r.error && `<span class="badge bad">error: ${esc(r.error)}</span>`,
    r.limit && `<span class="badge warn">limit: ${esc(r.limit)}</span>`,
    r.drift_calls ? `<span class="badge warn">drift ${r.drift_calls}</span>` : ''].filter(Boolean).join('');
  const cost = r.cost_usd == null ? 'n/a' : '$' + r.cost_usd.toFixed(4);
  const calls = (r.calls || []).map((c, i) => {
    const fs = (byCall[i] || []).map(f =>
      `<span class="badge ${f.category.startsWith('invented') || f.category.endsWith('param') || f.category === 'schema_error' ? 'bad' : 'warn'}" title="${esc(f.detail)}">${esc(f.category)}</span>`).join('');
    const a = c.arguments;
    const shell = a && typeof a === 'object' && Object.keys(a).length === 1 && (a.command || a.CommandLine);
    const args = shell ? '$ ' + shell : typeof a === 'string' ? a : JSON.stringify(a, null, 1);
    return `<div class="call ${c.failed ? 'failed' : ''}"><div class="head">${i + 1}. <code>${esc(c.tool)}</code> ${fs}</div>
      ${a === undefined ? '' : `<pre>${esc(args)}</pre>`}${c.error ? `<pre class="bad">${esc(c.error)}</pre>` : ''}
      <div class="metrics">${c.result_chars ?? 0} result chars</div></div>`;
  }).join('') || '<p class="muted">No tool calls.</p>';
  const thinking = (r.thinking || []).length ? `<details><summary>Thinking (${r.thinking.length})</summary>
    ${r.thinking.map(t => `<pre>${esc(t)}</pre>`).join('')}</details>` : '';
  const judge = q.judge && q.judge.labels ? `<p>Judge: ${q.judge.labels.map(l =>
    `<span class="badge warn">${esc(l)}</span>`).join('')} <span class="muted">${esc(q.judge.rationale)}</span></p>` : '';
  const checks = (r.checks || []).map(c =>
    `<li class="${c.passed ? 'ok' : 'bad'}">${esc(c.name)} ${esc(c.detail || '')}</li>`).join('');
  return `<div class="col"><h3><code>${esc(r.arm)}</code> ${status}${extra}</h3>
    <div class="metrics">epoch ${r.epoch} · ${r.turns} turns · ${r.tool_calls} calls ·
    ${(r.input_tokens + r.cache_read_tokens).toLocaleString()} in / ${r.output_tokens.toLocaleString()} out tokens ·
    ${cost} · ${r.total_time == null ? '' : r.total_time.toFixed(1) + ' s'}</div>
    ${judge}<details open><summary>Tool calls (${(r.calls || []).length})</summary>${calls}</details>
    ${thinking}<details><summary>Answer and checks</summary>${r.redacted
      ? '<p class="muted">Redacted: this pair reads personal data, so only numbers are published.</p>'
      : `<pre>${esc(r.answer)}</pre>`}<ul>${checks}</ul></details></div>`;
}
function onGroup() {
  const g = $('#group').value;
  const tasks = [...new Set(DATA.records.filter(r => r.group === g).map(r => r.task_id))].sort();
  fill($('#task'), tasks, (t) => t + (DATA.tasks[t] ? ' · ' + DATA.tasks[t].prompt.slice(0, 60) : ''));
  const epochs = [...new Set(DATA.records.filter(r => r.group === g).map(r => r.epoch))].sort((a, b) => a - b);
  fill($('#epoch'), ['all', ...epochs.map(String)]);
  render();
}
fill($('#group'), groups);
$('#group').onchange = onGroup; $('#task').onchange = render; $('#epoch').onchange = render;
const hash = decodeURIComponent(location.hash.slice(1));
if (groups.length) { onGroup(); }
if (hash && [...$('#task').options].some(o => o.value === hash)) { $('#task').value = hash; render(); }
// Bar tooltips: value first, then arm and context. Built with textContent only.
const tip = document.getElementById('tip');
function showTip(el, x, y) {
  const [value, ...rest] = (el.dataset.tip || '').split('|');
  tip.replaceChildren();
  const strong = document.createElement('strong'); strong.textContent = value; tip.append(strong);
  rest.forEach(line => { const d = document.createElement('div'); d.textContent = line; tip.append(d); });
  tip.style.display = 'block';
  const w = tip.offsetWidth, h = tip.offsetHeight;
  tip.style.left = Math.min(x + 14, innerWidth - w - 8) + 'px';
  tip.style.top = Math.max(8, y - h - 12) + 'px';
}
document.querySelectorAll('[data-tip]').forEach(el => {
  el.addEventListener('pointermove', e => showTip(el, e.clientX, e.clientY));
  el.addEventListener('pointerleave', () => { tip.style.display = 'none'; });
  el.addEventListener('focus', () => { const r = el.getBoundingClientRect(); showTip(el, r.right, r.top); });
  el.addEventListener('blur', () => { tip.style.display = 'none'; });
});
