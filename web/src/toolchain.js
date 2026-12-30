// Amae source to a WebAssembly module, in the browser.
//
// The same two steps as `bin/tc --platform=wasm`, with the same tools:
//
//   1. the compiler: build/tc-core, the compiler written in Amae, built for
//      the browser with Emscripten, turns the program into C for the wasm
//      platform (AMAE_PLATFORM=wasm);
//   2. Clang and wasm-ld, built for WebAssembly by the YoWASP project, compile
//      that C with the flags of bin/tc and link it with the wasm runtime of
//      runtime/, compiled beforehand with the same Clang (web/tools/build-runtime.mjs).
//
// toolchain.json, written by web/build.sh, says where everything lies and
// carries the flags taken from bin/tc, so the browser cannot drift from it.
//
// The caller supplies how files are read: fetch in a browser, the file system
// in node. Nothing here touches the page.

const HOME = '/home/web';
const MEMORY = `${HOME}/.amae/compiler.json`;
const HISTORY = `${HOME}/.amae/history.json`;

function tree(files) {
  const t = {};
  for (const [path, data] of Object.entries(files)) {
    const parts = path.split('/');
    let d = t;
    for (const p of parts.slice(0, -1)) d = d[p] ??= {};
    d[parts.at(-1)] = data;
  }
  return t;
}

export async function createToolchain({ load, loadText, importModule, onProgress }) {
  const manifest = JSON.parse(await loadText('toolchain.json'));
  const progress = onProgress || (() => {});

  progress('the compiler');
  const tcFactory = (await importModule(manifest.compiler.module)).default;
  const tcWasm = await WebAssembly.compile(await load(manifest.compiler.wasm));
  const lib = {};
  for (const name of manifest.lib) lib[name] = await loadText(`lib/${name}`);

  let clang = null;
  let runtime = null;
  async function clangReady() {
    if (clang) return;
    progress('Clang and the runtime');
    clang = await importModule(manifest.clang.module);
    const files = {};
    for (const h of manifest.runtime.headers) files[h] = await load(`rt/${h}`);
    const objects = {};
    for (const o of manifest.runtime.objects) objects[o] = await load(`rt/${o}`);
    runtime = { headers: files, objects };
  }

  /** Amae to C. Gives back {code, c, stderr, memory, history}. */
  async function amaeToC(source, { name = 'program.amae', memory = null, history = null } = {}) {
    const input = new TextEncoder().encode(source);
    let at = 0;
    const out = [];
    const err = [];
    const mod = await tcFactory({
      noInitialRun: true,
      stdin: () => (at < input.length ? input[at++] : null),
      stdout: (c) => out.push(c),
      stderr: (c) => err.push(c),
      instantiateWasm: (imports, done) => {
        WebAssembly.instantiate(tcWasm, imports).then((inst) => done(inst, tcWasm));
        return {};
      },
      preRun: [(m) => {
        Object.assign(m.ENV, {
          AMAE_PLATFORM: 'wasm', AMAE_DIR: '/src', AMAE_LIB: '/lib', AMAE_SOURCE: name,
          AMAE_MEMORY: MEMORY, AMAE_HISTORY: HISTORY, HOME,
        });
        const fs = m.FS;
        for (const d of ['/src', '/lib', HOME, `${HOME}/.amae`]) { try { fs.mkdir(d); } catch { /* exists */ } }
        for (const [n, text] of Object.entries(lib)) fs.writeFile(`/lib/${n}`, text);
        fs.writeFile(`/src/${name}`, source);
        if (memory) fs.writeFile(MEMORY, memory);
        if (history) fs.writeFile(HISTORY, history);
      }],
    });
    let code;
    try { code = mod.callMain(['--patience=0']); } catch (e) {
      if (e && typeof e.status === 'number') code = e.status; else throw e;
    }
    const read = (p) => { try { return mod.FS.readFile(p, { encoding: 'utf8' }); } catch { return null; } };
    return {
      code,
      c: new Uint8Array(out),
      stderr: new TextDecoder().decode(new Uint8Array(err)),
      memory: read(MEMORY),
      history: read(HISTORY),
    };
  }

  async function run(command, args, files, stderr) {
    const runner = command === 'clang' ? clang.runClang : clang.runLLVM;
    const argv = command === 'clang' ? ['clang', ...args] : ['wasm-ld', ...args];
    try {
      return await runner(argv, files, { stderr: (b) => { if (b) stderr.push(new TextDecoder().decode(b)); } });
    } catch (e) {
      if (e && typeof e.code === 'number') return { failed: e.code };
      throw e;
    }
  }

  /** C to a module. Gives back {ok, wasm, stderr}. */
  async function cToWasm(c) {
    await clangReady();
    progress('Clang');
    const stderr = [];
    let files = tree({ ...runtime.headers, 'program.c': c });
    files = await run('clang', [...manifest.cflags, '-c', 'program.c', '-o', 'program.o'], files, stderr);
    if (files.failed !== undefined) return { ok: false, stage: 'clang', stderr: stderr.join('') };
    const linkTree = { ...files, ...runtime.objects };
    const linked = await run('wasm-ld', [...manifest.ldflags, 'program.o', ...manifest.runtime.objects, '-o', 'program.wasm'],
      linkTree, stderr);
    if (linked.failed !== undefined) return { ok: false, stage: 'wasm-ld', stderr: stderr.join('') };
    return { ok: true, wasm: linked['program.wasm'], stderr: stderr.join('') };
  }

  /** Both steps. */
  async function compile(source, options = {}) {
    progress('the compiler');
    const a = await amaeToC(source, options);
    const result = { compiler: a.stderr, code: a.code, memory: a.memory, history: a.history };
    if (a.code !== 0) return { ...result, ok: false, stage: 'amae' };
    const b = await cToWasm(a.c);
    return { ...result, ...b, compiler: a.stderr };
  }

  return { manifest, amaeToC, cToWasm, compile };
}
