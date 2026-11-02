import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

test("socket cleanup waits for the handshake and suppresses callbacks and retries", async () => {
  const source = readFileSync(new URL("../lib/messaging-socket.ts", import.meta.url), "utf8").replace(
    'import { cookieFetch } from "./auth-session";',
    "const cookieFetch = () => { throw new Error('Unexpected refresh'); };",
  );
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  const { connectMessagingSocket } = await import(
    `data:text/javascript;base64,${Buffer.from(js).toString("base64")}`
  );
  const original = {
    WebSocket: globalThis.WebSocket,
    window: globalThis.window,
    location: globalThis.location,
  };
  const sockets = [];
  class Socket {
    static OPEN = 1;
    readyState = 0;
    closes = 0;
    constructor() {
      sockets.push(this);
    }
    close() {
      assert.equal(this.readyState, Socket.OPEN);
      this.closes++;
    }
  }
  globalThis.WebSocket = Socket;
  globalThis.window = { location: { href: "http://localhost:3000/chat-user" } };
  globalThis.location = { protocol: "http:" };
  try {
    const events = [], states = [];
    let connected = 0;
    const canceled = connectMessagingSocket("/ws/presence/", () => {}, () => {});
    canceled.close();
    await new Promise((resolve) => setTimeout(resolve, 10));
    assert.equal(sockets.length, 0);
    const client = connectMessagingSocket(
      "/ws/presence/",
      (event) => events.push(event),
      (state) => states.push(state),
      () => connected++,
    );
    await new Promise((resolve) => setTimeout(resolve, 10));
    const socket = sockets[0];
    client.close();
    assert.equal(socket.closes, 0);
    socket.readyState = Socket.OPEN;
    socket.onopen();
    socket.onmessage({ data: '{"type":"presence"}' });
    socket.onclose({ code: 1006 });
    assert.equal(socket.closes, 1);
    assert.equal(client.send({ action: "heartbeat" }), false);
    assert.equal(connected, 0);
    assert.deepEqual(events, []);
    assert.deepEqual(states, ["connecting"]);
  } finally {
    for (const [key, value] of Object.entries(original)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});
