// Compiles the wasm runtime of runtime/ with the browser's own Clang and
// writes toolchain.json, which tells web/src/toolchain.js what to load.
//
//   node web/tools/build-runtime.mjs <repo> <clang bundle.js> <dist>
//
// The flags are not written down a second time: they are read out of bin/tc,
// the script that builds wasm modules on the command line, so a change there
// reaches the browser with the next build. If bin/tc stops looking the way
// this parser expects, the build fails instead of guessing.
import fs from 'node:fs';
import path from 'node:path';
import { pathToFileURL } from 'node:url';

const [repo, bundle, dist] = process.argv.slice(2);
if (!repo || !bundle || !dist) {
  console.error('usage: build-runtime.mjs <repo> <clang bundle.js> <dist>');
  process.exit(64);
}
const tc = fs.readFileSync(path.join(repo, 'bin/tc'), 'utf8');

function need(re, what) {
  const m = tc.match(re);
  if (!m) { console.error(`build-runtime: bin/tc no longer says ${what} the way this script reads it`); process.exit(1); }
  return m;
}
const words = (s) => s.replace(/\\\n/g, ' ').trim().split(/\s+/).filter(Boolean);

const wflags = words(need(/wflags="([^"]+)"/, 'the wasm flags')[1].replace('${AMAE_WASM_OPT:--O2}', '-O2'));
const compileLine = need(/"\$wcc" (-std=\S+) \$wflags (.*?) -I"\$rt" -c "\$src"/, 'how each source is compiled');
const cflags = [compileLine[1], ...wflags, ...words(compileLine[2]), '-Iruntime'];
const sources = words(need(/for src in ([\s\S]*?); do/, 'the runtime sources')[1])
  .map((s) => s.replace(/"/g, ''))
  .filter((s) => s !== '$work/program.c')
  .map((s) => { if (!s.startsWith('$rt/')) { console.error(`build-runtime: unexpected source ${s}`); process.exit(1); } return s.slice(4); });
const entryLine = need(/"\$wcc" (--target=\S+ -mcpu=\S+) -c "\$rt\/(wasm\/entry\.s)"/, 'how entry.s is assembled');
const ldflags = words(need(/"\$wld" ([\s\S]*?) \$objects/, 'the link flags')[1]);

const { runClang } = await import(pathToFileURL(path.resolve(bundle)).href);

// Every header the generated C or the runtime may include; the runtime's own
// sources include one another too (wasm/alloc.c includes bare/alloc.c), so
// the whole tree goes to Clang, and the headers alone to the browser.
const headers = [];
const sourcesAll = [];
(function walk(dir, rel) {
  for (const e of fs.readdirSync(dir, { withFileTypes: true })) {
    const p = path.join(dir, e.name);
    const r = rel ? `${rel}/${e.name}` : e.name;
    if (e.isDirectory()) walk(p, r);
    else if (e.name.endsWith('.h')) headers.push(`runtime/${r}`);
    else if (/\.(c|s|S)$/.test(e.name)) sourcesAll.push(`runtime/${r}`);
  }
})(path.join(repo, 'runtime'), '');
headers.sort();

const input = {};
const put = (rel) => {
  const parts = rel.split('/');
  let d = input;
  for (const p of parts.slice(0, -1)) d = d[p] ??= {};
  d[parts.at(-1)] = fs.readFileSync(path.join(repo, rel));
};
for (const h of headers) put(h);
for (const s of sourcesAll) put(s);

const out = path.join(dist, 'rt');
fs.mkdirSync(out, { recursive: true });
const objects = [];
let files = input;
for (const s of sources) {
  // bin/tc names an object after its directory and file: core-runtime.o
  const obj = `${path.basename(path.dirname(s))}-${path.basename(s, '.c')}.o`;
  const t0 = Date.now();
  files = await runClang(['clang', ...cflags, '-c', `runtime/${s}`, '-o', obj], files);
  fs.writeFileSync(path.join(out, obj), files[obj]);
  objects.push(obj);
  console.log(`  rt/${obj}  ${Date.now() - t0} ms`);
}
files = await runClang(['clang', ...words(entryLine[1]), '-c', `runtime/${entryLine[2]}`, '-o', 'entry.o'], files);
fs.writeFileSync(path.join(out, 'entry.o'), files['entry.o']);
objects.push('entry.o');
for (const h of headers) {
  fs.mkdirSync(path.join(out, path.dirname(h)), { recursive: true });
  fs.copyFileSync(path.join(repo, h), path.join(out, h));
}

const lib = fs.readdirSync(path.join(repo, 'lib')).filter((f) => f.endsWith('.amae')).sort();
const manifest = {
  compiler: { module: 'tc/tc-core.js', wasm: 'tc/tc-core.wasm' },
  clang: { module: 'clang/bundle.js' },
  cflags,
  ldflags,
  runtime: { headers, objects },
  lib,
};
fs.writeFileSync(path.join(dist, 'toolchain.json'), JSON.stringify(manifest, null, 2) + '\n');
console.log(`  toolchain.json: ${objects.length} objects, ${headers.length} headers, ${lib.length} library files`);
