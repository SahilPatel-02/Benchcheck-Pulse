// The troubleshooting layer, kept out of the technicians' way:
//   Ctrl+Alt+T            opens it (or tap the Pulse logo five times on a tablet)
//   Ctrl+Alt+C            switches to the text console and back (backend/hotkeys.py)
'use strict';

const openConsole = () => api('/api/console', { method: 'POST' }).catch(() => {});

TESTS.troubleshoot = () => {
  if (document.querySelector('.doctor')) return;           // already open
  const list = h('div', { class: 'checklist' });
  const msg = h('div', { class: 'statusline muted' });
  const tech = h('div');
  const say = (text, cls = 'muted') => { msg.className = 'statusline ' + cls; msg.textContent = text; };

  const act = async (name, text) => {
    say(text);
    try {
      const r = await api('/api/doctor/action', { method: 'POST', body: { name } });
      if (name === 'save-log') say(`Saved ${r.file} (${r.where}).` + (r.persistent ? '' : ' This is not on the pen drive and is lost at shutdown.'), r.persistent ? 'good' : 'warnc');
      else setTimeout(run, 4000);
    } catch (e) { say('That did not work. Try the console, or restart the unit.', 'bad'); }
  };
  const run = async () => {
    list.replaceChildren(h('p', { class: 'muted' }, 'Checking the unit and the test program…'));
    let d;
    try { d = await api('/api/doctor'); } catch (_) { list.replaceChildren(h('p', { class: 'bad' }, 'The test program is not answering. Open the console and type: logs')); return; }
    const order = { bad: 0, warn: 1, ok: 2 };
    const checks = [...d.checks].sort((a, b) => order[a.status] - order[b.status]);   // problems first
    const problems = checks.filter((c) => c.status !== 'ok').length;
    say(problems ? `${problems} thing${problems > 1 ? 's' : ''} to look at.` : 'No problems found.', problems ? 'warnc' : 'good');
    list.replaceChildren(...checks.map((c) => h('div', { class: `check ${c.status}` },
      h('span', { class: 'mark' }, { ok: '✓', warn: '!', bad: '✕' }[c.status]),
      h('div', { class: 'ctext' }, h('b', {}, c.title), h('span', {}, c.detail), c.fix ? h('div', { class: 'fix' }, c.fix) : null),
      c.action ? h('button', { onclick: () => act(c.action, 'Restarting…') }, 'Restart') : null)));
  };
  const showTech = async () => {
    tech.replaceChildren(h('p', { class: 'muted' }, 'Collecting…'));
    try {
      const d = await api('/api/doctor/details');
      tech.replaceChildren(...d.sections.map((s) => h('div', { class: 'section' }, h('h4', {}, s.title), h('p', { class: 'muted small' }, s.note), h('pre', { class: 'out' }, s.text))));
    } catch (_) { tech.replaceChildren(h('p', { class: 'bad' }, 'Could not collect the details.')); }
  };
  run();
  const body = h('div', { class: 'doctor' }, msg, list, tech);
  const ref = openModal({ title: 'Troubleshoot', body });
  ref.el.append(h('div', { class: 'mf' },
    h('button', { onclick: run }, 'Check again'), h('button', { onclick: showTech }, 'Technical details'),
    h('div', { class: 'grow' }),
    h('button', { onclick: () => act('restart-dashboard', 'Restarting the dashboard. Results that were not saved are lost.') }, 'Restart dashboard'),
    h('button', { onclick: () => act('save-log', 'Saving the support log… (up to a minute)') }, 'Save support log'),
    h('button', { class: 'primary', onclick: openConsole }, 'Open console')));
};

addEventListener('keydown', (e) => {
  if (!e.ctrlKey || !e.altKey) return;
  if (e.code === 'KeyT') { e.preventDefault(); TESTS.troubleshoot(); }
  if (e.code === 'KeyC') e.preventDefault();               // handled by backend/hotkeys.py, even if this page hangs
});
let logoTaps = [];
$('.brand').addEventListener('click', () => {
  const now = Date.now();
  logoTaps = logoTaps.filter((t) => now - t < 3000).concat(now);
  if (logoTaps.length >= 5) { logoTaps = []; TESTS.troubleshoot(); }
});
