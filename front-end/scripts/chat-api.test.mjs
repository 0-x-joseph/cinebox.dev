import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";
const compile = (source) =>
  `data:text/javascript;base64,${Buffer.from(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText).toString("base64")}`;
const read = (file) => readFileSync(new URL(`../lib/${file}.ts`, import.meta.url), "utf8");
const session = compile(read("auth-session"));
const users = compile(
    read("users-api")
      .replace('"./watchlist-events"', JSON.stringify(compile(read("watchlist-events"))))
      .replace('"@/lib/auth-session"', JSON.stringify(session)),
  ),
  sse = compile(read("sse"));
const { chatApi, decodeHistory, chatSources } = await import(
  compile(
    read("chat-api")
      .replace('"./users-api"', JSON.stringify(users))
      .replace('"./sse"', JSON.stringify(sse)),
  )
);
test("documented chat protocol, continuation, validated history and errors", async () => {
  const originalFetch = globalThis.fetch;
  const originalDocument = globalThis.document;
  globalThis.document = { cookie: "csrftoken=test-csrf" };
  const storage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: { getItem: () => "access" },
  });
  const events = [],
    requests = [];
  let reply =
    'event: conversation_id\ndata: {"conversation_id":"abc"}\n\nevent: sources\ndata: [{"tmdb_id":27205,"content_type":"movie","title":"Inception"}]\n\nevent: message\ndata: {"token":"Dream "}\n\nevent: message\ndata: {"token":"movies."}\n\n';
  globalThis.fetch = async (url, options) => {
    requests.push({ url, body: JSON.parse(options.body), headers: options.headers });
    return new Response(reply, { headers: { "Content-Type": "text/event-stream" } });
  };
  const callbacks = {
    conversation: (id) => events.push(id),
    token: (token) => events.push(token),
    sources: (sources) => events.push(sources),
  };
  try {
    await chatApi.send("What should I watch?", undefined, new AbortController().signal, callbacks);
    assert.equal(requests[0].url, "/backend/api/v1/ai/chat/");
    assert.deepEqual(requests[0].body, { message: "What should I watch?" });
    assert.equal(requests[0].headers.get("Authorization"), null);
    assert.equal(
      requests[0].headers.get("Accept"),
      "text/event-stream, application/json",
      "Django must be allowed to negotiate JSON before returning SSE",
    );
    assert.equal(requests[0].headers.get("X-CSRFToken"), "test-csrf");
    assert.equal("history" in chatApi, false, "No remote history export is exposed");
    assert.equal(events[0], "abc");
    assert.equal(events.slice(2).join(""), "Dream movies.");
    await chatApi.send("More", "abc", new AbortController().signal, callbacks);
    assert.equal(requests[1].body.conversation_id, "abc");
    reply = 'event: message\ndata: {"wrong":"format"}\n\n';
    await assert.rejects(
      chatApi.send("Question", undefined, new AbortController().signal, callbacks),
      /invalid message/,
    );
    reply = ": heartbeat\n\n";
    await assert.rejects(
      chatApi.send("Question", undefined, new AbortController().signal, callbacks),
      /No reply/,
    );
    reply = 'event: error\ndata: {"message":"Service unavailable"}\n\n';
    await assert.rejects(
      chatApi.send("Question", undefined, new AbortController().signal, callbacks),
      /Service unavailable/,
    );
    const history = decodeHistory({
      data: {
        conversations: [
          {
            id: "abc",
            messages: [
              { role: "user", content: "My question" },
              { role: "assistant", content: "Answer" },
            ],
          },
        ],
      },
    });
    assert.equal(history[0].serverId, "abc");
    assert.equal(history[0].title, "My question");
    assert.throws(() => decodeHistory({ unexpected: [] }), /unavailable in this format/);
    assert.deepEqual(chatSources([{ tmdb_id: -1, content_type: "movie", title: "Invalid" }]), []);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalDocument) globalThis.document = originalDocument;
    else delete globalThis.document;
    if (storage) Object.defineProperty(globalThis, "localStorage", storage);
    else delete globalThis.localStorage;
  }
});
