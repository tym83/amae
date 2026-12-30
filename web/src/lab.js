// The lab page: pick a lab, edit the program, run it, check it.
import { LABS } from './labs.js';

const $ = (id) => document.getElementById(id);
const store = {
  get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* full or disabled: the lab still works */ } },
};
const RUN_LIMIT_MS = 60000;

let current = null;
let compiler = null;
let runner = null;
let stopRun = null;
let pending = new Map();
let seq = 0;

function compileWorker() {
  if (compiler) return compiler;
  compiler = new Worker(new URL('./compile-worker.js', import.meta.url), { type: 'module' });
  compiler.onmessage = ({ data }) => {
    if (data.type === 'progress') { status(`Loading ${data.what}…`); return; }
    const p = pending.get(data.id);
    if (!p) return;
    pending.delete(data.id);
    data.type === 'compiled' ? p.resolve(data.result) : p.reject(new Error(data.message));
  };
  return compiler;
}

function compile(source, name) {
  const id = ++seq;
  return new Promise((resolve, reject) => {
    pending.set(id, { resolve, reject });
    compileWorker().postMessage({
      id, source, name,
      memory: store.get('amae:compiler-memory'), history: store.get('amae:compiler-history'),
    });
  });
}

async function sha256(text) {
  const d = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(text));
  return [...new Uint8Array(d)].map((b) => b.toString(16).padStart(2, '0')).join('');
}

function status(text) { $('status').textContent = text; }
function print(text, cls) {
  const span = document.createElement('span');
  if (cls) span.className = cls;
  span.textContent = text;
  $('output').append(span);
  $('output').scrollTop = $('output').scrollHeight;
}
function verdict(v) {
  const el = $('verdict');
  el.className = 'verdict' + (v ? (v.ok ? ' ok' : ' bad') : '');
  el.textContent = v ? v.message : '';
}

function busy(on) {
  $('run').disabled = on; $('check').disabled = on; $('reset').disabled = on;
  $('stop').disabled = !on;
}

function run(wasm, runs, args) {
  return new Promise((resolve) => {
    runner = new Worker(new URL('./run-worker.js', import.meta.url), { type: 'module' });
    stopRun = () => { runner.terminate(); runner = null; stopRun = null; resolve({ stopped: 'stopped' }); };
    runner.onmessage = ({ data }) => {
      if (data.type === 'output') print(data.text, data.stream === 2 ? 'stderr' : '');
      else if (data.type === 'done') { runner.terminate(); runner = null; stopRun = null; resolve(data.result); }
      else if (data.type === 'fault') { runner.terminate(); runner = null; stopRun = null; resolve({ fault: data.message }); }
    };
    runner.postMessage({ wasm, runs, args, world: '', timeLimitMs: RUN_LIMIT_MS }, [wasm.buffer]);
  });
}

async function attempt(checking) {
  const source = $('source').value;
  $('output').textContent = '';
  verdict(null);
  busy(true);
  const t0 = performance.now();
  try {
    status('Compiling…');
    const name = `${current.id}.amae`;
    const c = await compile(source, name);
    if (c.memory) store.set('amae:compiler-memory', c.memory);
    if (c.history) store.set('amae:compiler-history', c.history);
    if (c.compiler) print(c.compiler, 'stderr');
    if (!c.ok) {
      if (c.stderr) print(c.stderr, 'stderr');
      status(`The compiler said no (${c.stage}).`);
      if (checking) verdict(current.check({ compiled: false, compiler: c.compiler, code: c.code, stdout: '', stderr: '' }, source));
      return;
    }
    const key = 'amae:runs:' + await sha256(source);
    const runs = Number(store.get(key) || 0);
    store.set(key, String(runs + 1));
    const compiled = performance.now();
    status(`Compiled in ${((compiled - t0) / 1000).toFixed(1)} s; running (run ${runs + 1} of this program)…`);
    const args = $('feelings').checked ? ['--feelings'] : [];
    const r = await run(c.wasm, runs, args);
    if (r.fault) { print(`\n${r.fault}\n`, 'stderr'); status('The module failed.'); return; }
    if (r.stopped) { print(`\n(${r.stopped})\n`, 'meta'); status('Stopped.'); return; }
    print(`\nexit ${r.code}\n`, 'meta');
    status(`Ran in ${((performance.now() - compiled) / 1000).toFixed(1)} s.`);
    if (checking) {
      const v = current.check({ compiled: true, compiler: c.compiler, ...r }, source);
      verdict(v);
      if (v.ok) { store.set(`amae:done:${current.id}`, '1'); list(); }
    }
  } catch (e) {
    print(String(e.message || e), 'stderr');
    status('Something went wrong.');
  } finally {
    busy(false);
  }
}

function list() {
  const box = $('labs');
  box.textContent = '';
  for (const lab of LABS) {
    const b = document.createElement('button');
    b.dataset.lab = lab.id;
    if (current && lab.id === current.id) b.className = 'current';
    const t = document.createElement('span');
    t.textContent = lab.title;
    b.append(t);
    if (store.get(`amae:done:${lab.id}`)) {
      const d = document.createElement('span');
      d.className = 'done'; d.textContent = '✓'; d.title = 'done';
      b.append(d);
    }
    b.onclick = () => open(lab.id);
    box.append(b);
  }
}

function open(id) {
  if (current) store.set(`amae:source:${current.id}`, $('source').value);
  current = LABS.find((l) => l.id === id) || LABS[0];
  history.replaceState(null, '', `#${current.id}`);
  $('title').textContent = current.title;
  $('goal').textContent = current.goal;
  $('steps').textContent = '';
  for (const s of current.steps) { const li = document.createElement('li'); li.textContent = s; $('steps').append(li); }
  $('source').value = store.get(`amae:source:${current.id}`) ?? current.starter;
  $('output').textContent = '';
  verdict(null);
  status('');
  list();
}

$('run').onclick = () => attempt(false);
$('check').onclick = () => attempt(true);
$('stop').onclick = () => { if (stopRun) stopRun(); };
$('reset').onclick = () => { $('source').value = current.starter; store.set(`amae:source:${current.id}`, current.starter); verdict(null); };
$('source').addEventListener('input', () => store.set(`amae:source:${current.id}`, $('source').value));
$('source').addEventListener('keydown', (e) => {
  if (e.key === 'Tab') { e.preventDefault(); document.execCommand('insertText', false, '    '); }
  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); attempt(false); }
});
open(location.hash.slice(1));
