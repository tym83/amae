// The Amae WebAssembly host for the browser (and for node, in the tests).
//
// A module built with `bin/tc --platform=wasm` imports seven functions from
// "amae" and exports amae_init, amae_alloc and amae_step. This host does for
// one instance what tests/wasm/common/host.c does without a broker: it feeds
// the module the events of the operating system's contract (shared/spec.md,
// section 6) one per amae_step, answers its imports, gives streams 1 and 2 to
// the caller and ends with the program's own exit code.
//
// The order of events is the reference host's: the start first and alone;
// then answers, letters, space, presence, the world, due timers, continue.
// Without a broker every machine request (lineage, slots) is answered with
// -ENOSYS, there being no lineage, and letters to other instances are taken
// and never delivered, there being no other instance. Time is real time: a
// soul that waits three seconds waits three seconds, as it does on hosted.

const ENOSYS = 38;
const EINVAL = 22;
const EAGAIN = 11;
const QUEUE = 16;
const LETTER_MAX = 4096;
const EXIT_BASE = 256;
const MORE = 1;
const EV = { START: 1, LETTER: 2, SPACE: 3, TIMER: 4, ANSWER: 5, PRESENCE: 6, CONTINUE: 7, WORLD: 64, WORLD_END: 65 };
const WORLD_PIECE = 4096;

// The reference hosts' defaults (tests/wasm/common/host.c, tests/limits.json).
export const DEFAULTS = Object.freeze({
  memoryPages: 29,              // wasm_memory_limit_pages, what one snapshot slot carries
  budget: 10000,                // SO_AMAE_DEFAULT_BUDGET
  absenceNs: 2000000000n,       // DEFAULT_ABSENCE_NS
});

const OOM_LINE = 'amae: out of memory\n';

class Writer {
  constructor() { this.buf = new Uint8Array(256); this.n = 0; }
  room(k) {
    if (this.n + k <= this.buf.length) return;
    const b = new Uint8Array(Math.max(this.buf.length * 2, this.n + k + 64));
    b.set(this.buf.subarray(0, this.n));
    this.buf = b;
  }
  u32(x) { this.room(4); new DataView(this.buf.buffer).setUint32(this.n, x >>> 0, true); this.n += 4; }
  i32(x) { this.room(4); new DataView(this.buf.buffer).setInt32(this.n, x | 0, true); this.n += 4; }
  u64(x) { this.room(8); new DataView(this.buf.buffer).setBigUint64(this.n, BigInt.asUintN(64, BigInt(x)), true); this.n += 8; }
  bytes(b) { this.room(b.length); this.buf.set(b, this.n); this.n += b.length; }
  pad() { while (this.n % 4) { this.room(1); this.buf[this.n++] = 0; } }
  string(s) { const b = typeof s === 'string' ? new TextEncoder().encode(s) : s; this.u32(b.length); this.bytes(b); this.pad(); }
  header(kind, timeNs) { this.n = 0; this.u32(kind); this.u32(0); this.u64(timeNs); }
  done() { return this.buf.slice(0, this.n); }
}

export class ModuleFault extends Error {}

function defaultClock() {
  const origin = typeof performance !== 'undefined' ? performance : { now: () => Date.now() };
  return () => BigInt(Math.floor(origin.now() * 1e6));
}

function randomSeed() {
  const b = new BigUint64Array(1);
  if (globalThis.crypto && globalThis.crypto.getRandomValues) globalThis.crypto.getRandomValues(b);
  else b[0] = BigInt(Math.floor(Math.random() * 2 ** 32)) << 32n | BigInt(Math.floor(Math.random() * 2 ** 32));
  return b[0];
}

class OutOfMemory extends Error {}

/**
 * Runs one Amae module to its end.
 *
 * options:
 *   args       program arguments after its name, e.g. ['--feelings']
 *   env        {NAME: value} given in the start event
 *   world      bytes or text the program hears with `hear world`, then the
 *              world ends; null keeps the world open (a soul that hears it waits)
 *   runs       how many times this program has run before (`first time`)
 *   seed, wallNs   chance and the wall clock; random and now by default
 *   onOutput(stream, text)   stream 1 is standard output, 2 standard error
 *              (the log, stream 3, goes to 2, as the reference hosts do)
 *   timeLimitMs   stop the run after this long (0: no limit)
 *   signal     an AbortSignal that stops the run
 *
 * Gives back {code, stdout, stderr}; code is the program's exit code. A
 * module that breaks the contract throws ModuleFault.
 */
export async function runModule(wasmBytes, options = {}) {
  const now = options.clock || defaultClock();
  const sleep = options.sleep || ((ms) => new Promise((r) => setTimeout(r, ms)));
  const out = { 1: [], 2: [] };
  const decoders = { 1: new TextDecoder(), 2: new TextDecoder() };
  const emit = (stream, bytes) => {
    const s = stream === 1 ? 1 : 2;
    const text = decoders[s].decode(bytes, { stream: true });
    out[s].push(text);
    if (options.onOutput && text) options.onOutput(s, text);
  };

  const debt = { now: 0n, timers: [], requests: [], more: false };
  let memory = null;
  let oomArmed = false;
  const view = (p, n) => {
    const m = new Uint8Array(memory.buffer);
    return p >= 0 && n >= 0 && p + n <= m.length ? m.subarray(p, p + n) : null;
  };

  const imports = {
    amae: {
      // letter_send(to, kind, ptr, len): taken, and never delivered
      letter_send(to, kind, ptr, len) {
        oomArmed = false;
        if (kind !== 1 || len > LETTER_MAX || !view(ptr, len)) return -EINVAL;
        return 1;
      },
      timer_set(deadline) {
        oomArmed = false;
        const d = BigInt.asUintN(64, deadline);
        if (debt.timers.includes(d)) return 0;
        if (debt.timers.length === QUEUE) return -EAGAIN;
        debt.timers.push(d);
        return 0;
      },
      lineage_read(request) { return request_(request, 2, 0, 0); },
      lineage_write(request, ptr, len) { return request_(request, 3, ptr, len); },
      slot_stop(request) { return request_(request, 4, 0, 0); },
      slot_start(request) { return request_(request, 5, 0, 0); },
      console(stream, ptr, len) {
        const b = view(ptr, len);
        oomArmed = false;
        if (b && stream >= 1 && stream <= 3) {
          emit(stream === 1 ? 1 : 2, b.slice());
          if (stream === 2 && len >= OOM_LINE.length) {
            oomArmed = new TextDecoder().decode(b.slice(len - OOM_LINE.length)) === OOM_LINE;
          }
        }
      },
    },
  };
  function request_(id, op, ptr, len) {
    oomArmed = false;
    if (op === 3 && (!view(ptr, len) || len > LETTER_MAX - 12)) return -EINVAL;
    if (debt.requests.length === QUEUE) return -EAGAIN;
    if (debt.requests.includes(id >>> 0)) return -EINVAL;
    debt.requests.push(id >>> 0);
    return 0;
  }

  const { instance } = await WebAssembly.instantiate(wasmBytes, imports);
  const ex = instance.exports;
  for (const name of ['memory', 'amae_init', 'amae_alloc', 'amae_step']) {
    if (!ex[name]) throw new ModuleFault(`the module has no export ${name}`);
  }
  memory = ex.memory;
  const initialPages = memory.buffer.byteLength / 65536;
  const limitPages = options.memoryPages ?? DEFAULTS.memoryPages;
  if (limitPages < initialPages) {
    throw new ModuleFault(`the memory limit of ${limitPages} pages is below the module's ${initialPages}`);
  }

  // A trap right after "amae: out of memory" is the program ending with 1.
  const call = (fn, ...args) => {
    try { return fn(...args) >>> 0; } catch (e) {
      if (oomArmed) throw new OutOfMemory();
      throw new ModuleFault(`the module trapped: ${e.message}`);
    }
  };

  try {
    return await drive();
  } catch (e) {
    if (e instanceof OutOfMemory) return { code: 1, stdout: out[1].join(''), stderr: out[2].join('') };
    throw e;
  }

  async function drive() {
  if (call(ex.amae_init) !== 0) throw new ModuleFault('amae_init returned an error');

  let world = options.world ?? null;
  if (typeof world === 'string') world = new TextEncoder().encode(world);
  let worldSent = 0;
  let worldOpen = world !== null;

  const w = new Writer();
  const time = () => { const t = now(); return t < debt.now ? debt.now : t; };

  function deliver(bytes) {
    const ptr = call(ex.amae_alloc, bytes.length);
    const dst = view(ptr, bytes.length);
    if (!dst || ptr & 3) throw new ModuleFault(`amae_alloc(${bytes.length}) returned ${ptr}, outside memory or unaligned`);
    dst.set(bytes);
    const r = call(ex.amae_step, ptr, bytes.length);
    if (r >= 2 && r < EXIT_BASE) throw new ModuleFault(`amae_step returned error ${r}`);
    if (r > EXIT_BASE + 255) throw new ModuleFault(`amae_step returned ${r}, beyond 256 + 255`);
    settle(bytes);
    debt.more = r === MORE;
    return r;
  }
  function settle(bytes) {
    const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
    const kind = dv.getUint32(0, true);
    if (kind === EV.ANSWER) {
      const id = dv.getUint32(16, true);
      const i = debt.requests.indexOf(id);
      if (i >= 0) debt.requests.splice(i, 1);
    } else if (kind === EV.TIMER) {
      const d = dv.getBigUint64(16, true);
      const i = debt.timers.indexOf(d);
      if (i >= 0) debt.timers.splice(i, 1);
    }
    debt.now = dv.getBigUint64(8, true);
  }

  async function nextEvent() {
    let t = time();
    if (debt.requests.length) {
      w.header(EV.ANSWER, t);
      w.u32(debt.requests[0]); w.u32(4); w.i32(-ENOSYS);
      return w.done();
    }
    if (worldOpen) {
      if (worldSent === world.length) {
        w.header(EV.WORLD_END, t); w.u32(0);
        worldOpen = false;
        return w.done();
      }
      const n = Math.min(WORLD_PIECE, world.length - worldSent);
      w.header(EV.WORLD, t); w.u32(0); w.u32(n);
      w.bytes(world.subarray(worldSent, worldSent + n)); w.pad();
      worldSent += n;
      return w.done();
    }
    let earliest = null;
    for (const d of debt.timers) if (earliest === null || d < earliest) earliest = d;
    if (earliest !== null && earliest <= t) {
      w.header(EV.TIMER, t); w.u64(earliest);
      return w.done();
    }
    if (debt.more) { w.header(EV.CONTINUE, t); return w.done(); }
    if (earliest === null) return null;
    while ((t = now()) < earliest) {
      if (options.signal && options.signal.aborted) return 'aborted';
      const ms = Number((earliest - t + 999999n) / 1000000n);
      await sleep(Math.min(ms, 250));
    }
    w.header(EV.TIMER, time()); w.u64(earliest);
    return w.done();
  }

  const finish = (code) => ({ code, stdout: out[1].join(''), stderr: out[2].join('') });

  // The start event: arguments, then the tail, then the environment.
  const args = options.args || [];
  const env = Object.entries(options.env || {});
  w.header(EV.START, time());
  w.u32(1); w.u32(args.length);
  for (const a of args) w.string(a);
  w.u32(options.runs || 0); w.u32(options.budget ?? DEFAULTS.budget); w.u32(limitPages);
  w.u64(options.absenceNs ?? DEFAULTS.absenceNs);
  w.u64(options.seed ?? randomSeed());
  w.u64(options.wallNs ?? BigInt(Date.now()) * 1000000n);
  w.u32(env.length);
  for (const [k, v] of env) { w.string(k); w.string(String(v)); }

  const started = Date.now();
  const limit = options.timeLimitMs || 0;
  let r = deliver(w.done());
  let steps = 0;
  while (r < EXIT_BASE) {
    if (options.signal && options.signal.aborted) return { ...finish(null), stopped: 'stopped' };
    if (limit && Date.now() - started > limit) return { ...finish(null), stopped: 'time limit' };
    const e = await nextEvent();
    if (e === 'aborted') return { ...finish(null), stopped: 'stopped' };
    if (e === null) throw new ModuleFault('every soul waits for an event, and none can come');
    r = deliver(e);
    // Give the page a moment to draw between long stretches of rounds.
    if (++steps % 64 === 0) await sleep(0);
  }
  return finish(r - EXIT_BASE);
  }
}
