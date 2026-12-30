// Runs one compiled program; the page ends the worker to stop it.
import { runModule } from './host.js';

onmessage = async ({ data }) => {
  try {
    const r = await runModule(data.wasm, {
      args: data.args, runs: data.runs, world: data.world, timeLimitMs: data.timeLimitMs,
      onOutput: (stream, text) => postMessage({ type: 'output', stream, text }),
    });
    postMessage({ type: 'done', result: r });
  } catch (e) {
    postMessage({ type: 'fault', message: String(e && e.message || e) });
  }
};
