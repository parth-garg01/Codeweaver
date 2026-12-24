// Keep one process alive so each trial pays for generation and IPC, not startup.
import { createInterface } from "node:readline";
import { createRequire } from "node:module";

const fc = createRequire(import.meta.url)(process.argv[2]);
const lines = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
while (true) {
  const command = await lines.next();
  if (command.done) break;
  const { rows, seed } = JSON.parse(command.value);
  let stopped = false;
  const candidates = fc.noShrink(fc.integer({ min: 0, max: rows.length - 1 }));
  const test = fc.asyncProperty(candidates, async index => {
    if (stopped) return false;
    console.log(index);
    const reply = await lines.next();
    stopped = !JSON.parse(reply.value);
    return !stopped;
  });
  try {
    await fc.assert(test, { seed, numRuns: 4096 });
  } catch (error) {
    if (!stopped) throw error;
  }
  console.log("null");
}
