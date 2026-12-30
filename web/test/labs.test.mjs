// Tests of the browser toolchain and the labs, run in node on a built dist/.
//
//   node web/test/labs.test.mjs <dist> [--golden] [--only=name,name]
//
// 1. Every lab: its starter must not pass the check, its solution
//    (web/test/solutions/<lab>.amae) must pass on the first three runs, and
//    every extra wrong answer (web/test/wrong/<lab>.amae) must not pass.
// 2. With --golden, the browser toolchain against the recordings: every golden
//    program the wasm platform runs (tests/wasm/programs.py, eligible()) is
//    compiled by the browser's compiler and Clang, run by the browser's host
//    with the arguments of tests/golden.sh, and must say exactly what the
//    recording says, on run 0 and run 1. This is what shows that a program in
//    the lab lives the same life as on the command line.
import fs from 'node:fs';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { pathToFileURL, fileURLToPath } from 'node:url';

const here = path.dirname(fileURLToPath(import.meta.url));
const repo = path.resolve(here, '../..');
const dist = path.resolve(process.argv[2] || 'dist');
const golden = process.argv.includes('--golden');
const onlyArg = process.argv.find((a) => a.startsWith('--only='));
const only = onlyArg ? onlyArg.slice(7).split(',') : null;

const { createToolchain } = await import(pathToFileURL(path.join(dist, 'toolchain.js')).href);
const { runModule } = await import(pathToFileURL(path.join(dist, 'host.js')).href);
const { LABS } = await import(pathToFileURL(path.join(dist, 'labs.js')).href);

const tc = await createToolchain({
  load: async (p) => new Uint8Array(fs.readFileSync(path.join(dist, p))),
  loadText: async (p) => fs.readFileSync(path.join(dist, p), 'utf8'),
  importModule: (p) => import(pathToFileURL(path.join(dist, p)).href),
});

let passed = 0;
let failed = 0;
function report(ok, text, detail) {
  if (ok) { passed++; console.log(`  ✅ ${text}`); } else {
    failed++; console.log(`  ❌ ${text}`);
    if (detail) console.log(String(detail).split('\n').slice(0, 12).map((l) => `     ${l}`).join('\n'));
  }
}

async function attempt(source, runs, extra = {}) {
  const c = await tc.compile(source, { name: extra.name || 'lab.amae' });
  if (!c.ok) return { compiled: false, compiler: c.compiler + (c.stderr || ''), code: c.code, stdout: '', stderr: '' };
  const r = await runModule(c.wasm, { runs, seed: 1n, args: extra.args || [], env: extra.env || {}, world: extra.world ?? '' });
  return { compiled: true, compiler: c.compiler, ...r };
}

console.log('Labs');
for (const lab of LABS) {
  if (only && !only.includes(lab.id)) continue;
  const start = await attempt(lab.starter, 0);
  const v0 = lab.check(start, lab.starter);
  report(!v0.ok, `${lab.id}: the starter does not pass (${v0.message.split('\n')[0]})`);
  const solution = fs.readFileSync(path.join(here, 'solutions', `${lab.id}.amae`), 'utf8');
  for (const runs of [0, 1, 2]) {
    const r = await attempt(solution, runs);
    const v = lab.check(r, solution);
    report(v.ok, `${lab.id}: the solution passes on run ${runs}`, v.ok ? '' : `${v.message}\n${r.compiler}\n${r.stdout}\n${r.stderr}`);
  }
  const wrong = path.join(here, 'wrong', `${lab.id}.amae`);
  if (fs.existsSync(wrong)) {
    const src = fs.readFileSync(wrong, 'utf8');
    const v = lab.check(await attempt(src, 0), src);
    report(!v.ok, `${lab.id}: a wrong answer does not pass (${v.message.split('\n')[0]})`);
  }
}

if (golden) {
  console.log('\nGolden programs through the browser toolchain');
  const names = JSON.parse(execFileSync('python3', ['-c',
    'import json, sys; sys.path.insert(0, "tests/wasm"); import programs; print(json.dumps([p.name for p in programs.eligible()]))'],
  { cwd: repo, encoding: 'utf8' }));
  let compared = 0;
  for (const name of names) {
    if (only && !only.includes(name)) continue;
    const dir = path.join(repo, 'tests/golden', name);
    const source = fs.readFileSync(path.join(dir, 'prog.amae'), 'utf8');
    const args = ['--feelings'];
    if (fs.existsSync(path.join(dir, 'patience'))) args.push('--patience=' + fs.readFileSync(path.join(dir, 'patience'), 'utf8').trim());
    const env = {};
    if (fs.existsSync(path.join(dir, 'environment'))) {
      for (const l of fs.readFileSync(path.join(dir, 'environment'), 'utf8').split('\n').filter(Boolean)) {
        const i = l.indexOf('=');
        env[l.slice(0, i)] = l.slice(i + 1);
      }
    }
    const rec = (part) => fs.readFileSync(path.join(dir, part), 'utf8');
    const c = await tc.compile(source, { name: 'source.amae' });
    if (!c.ok) {
      const same = c.stage === 'amae' && c.compiler === rec('err0') && String(c.code) === rec('code0') && rec('out0') === '';
      report(same, `${name}: the compile error equals the recording`, same ? '' : `${c.stage}\n${c.compiler}${c.stderr || ''}`);
      compared++;
      continue;
    }
    for (const runs of [0, 1]) {
      // The world stays open, as in the reference hosts without --world.
      const r = await runModule(c.wasm, { runs, args, env, world: null, timeLimitMs: 120000 });
      const same = r.stdout === rec(`out${runs}`) && r.stderr === rec(`err${runs}`) && String(r.code) === rec(`code${runs}`);
      report(same, `${name}: run ${runs} equals the recording`,
        same ? '' : `code ${r.code} (recorded ${rec(`code${runs}`)})\n--- out\n${r.stdout.slice(-400)}\n--- err\n${r.stderr.slice(-400)}`);
    }
    compared++;
  }
  report(only || compared === names.length, `${compared} of ${names.length} eligible golden programs compared`);
}

console.log(`\nTotal: passed ${passed}, failed ${failed}`);
process.exit(failed ? 1 : 0);
