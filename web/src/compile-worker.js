// Compiles Amae in a worker, so the page stays responsive while Clang works.
import { createToolchain } from './toolchain.js';

const base = new URL('./', import.meta.url);
let toolchain = null;

async function ready() {
  if (!toolchain) {
    toolchain = await createToolchain({
      load: async (p) => new Uint8Array(await (await fetch(new URL(p, base))).arrayBuffer()),
      loadText: async (p) => (await fetch(new URL(p, base))).text(),
      importModule: (p) => import(new URL(p, base).href),
      onProgress: (what) => postMessage({ type: 'progress', what }),
    });
  }
  return toolchain;
}

onmessage = async ({ data }) => {
  try {
    const tc = await ready();
    const r = await tc.compile(data.source, { name: data.name, memory: data.memory, history: data.history });
    postMessage({ type: 'compiled', id: data.id, result: r }, r.wasm ? [r.wasm.buffer] : []);
  } catch (e) {
    postMessage({ type: 'error', id: data.id, message: String(e && e.stack || e) });
  }
};
