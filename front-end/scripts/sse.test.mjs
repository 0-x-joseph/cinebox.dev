import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";
const source = readFileSync(new URL("../lib/sse.ts", import.meta.url), "utf8");
const js = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
}).outputText;
const { readServerEvents } = await import(
  `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
);
test("SSE handles split UTF-8, CRLF, comments, multiple data lines, and final frame", async () => {
  const bytes = new TextEncoder().encode(
    ": heartbeat\r\nevent: token\r\nid: 7\r\ndata: café 🎬\r\ndata: next line\r\n\r\ndata: [DONE]",
  );
  const stream = new ReadableStream({
    start(controller) {
      for (const byte of bytes) controller.enqueue(new Uint8Array([byte]));
      controller.close();
    },
  });
  const events = [];
  await readServerEvents(stream, (event) => events.push(event));
  assert.deepEqual(events, [
    { event: "token", id: "7", data: "café 🎬\nnext line" },
    { event: "message", id: "7", data: "[DONE]" },
  ]);
});
test("SSE cancellation interrupts a waiting reader", async () => {
  let cancelled = false;
  const stream = new ReadableStream({
    cancel() {
      cancelled = true;
    },
  });
  const controller = new AbortController();
  const pending = readServerEvents(stream, () => {}, controller.signal);
  controller.abort();
  await assert.rejects(pending, { name: "AbortError" });
  assert(cancelled);
});
