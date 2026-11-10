// Run with: node --test scripts/post-votes.test.mjs
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

const moduleUrl = (source) =>
  `data:text/javascript;base64,${Buffer.from(ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText).toString("base64")}`;
const session = moduleUrl(readFileSync(new URL("../lib/auth-session.ts", import.meta.url), "utf8"));
const users = moduleUrl(
  readFileSync(new URL("../lib/users-api.ts", import.meta.url), "utf8")
    .replace(
      '"./watchlist-events"',
      JSON.stringify(
        moduleUrl(readFileSync(new URL("../lib/watchlist-events.ts", import.meta.url), "utf8")),
      ),
    )
    .replace('"@/lib/auth-session"', JSON.stringify(session)),
);
const source = readFileSync(new URL("../lib/posts-api.ts", import.meta.url), "utf8").replace(
  '"./users-api"',
  JSON.stringify(users),
);
const { postsApi, applyVoteState } = await import(moduleUrl(source));

test("Swagger vote endpoints, toggle transitions, authoritative state and errors", async () => {
  const originalFetch = globalThis.fetch;
  const originalStorage = Object.getOwnPropertyDescriptor(globalThis, "localStorage");
  Object.defineProperty(globalThis, "localStorage", {
    configurable: true,
    value: { getItem: () => "test-token" },
  });
  const originalDocument = globalThis.document;
  globalThis.document = { cookie: "csrftoken=test-csrf" };
  let current = 0;
  let fail = false;
  const requests = [];
  globalThis.fetch = async (url, options) => {
    requests.push([url, options.method, options.body]);
    assert.equal(options.headers.get("Authorization"), null);
    if (options.method !== "GET") assert.equal(options.headers.get("X-CSRFToken"), "test-csrf");
    if (fail) return Response.json({ error: "Invalid vote value." }, { status: 400 });
    const action = url.split("/posts/7/")[1];
    if (action === "vote/remove/") {
      assert.equal(options.method, "DELETE");
      current = 0;
    } else if (action === "vote/state/") {
      assert.equal(options.method, "GET");
    } else {
      assert.equal(options.method, "POST");
      const value =
        action === "upvote/" ? 1 : action === "downvote/" ? -1 : JSON.parse(options.body).value;
      if (action !== "vote/") assert.equal(options.body, undefined);
      current = current === value ? 0 : value;
    }
    return Response.json({
      data: {
        post_id: 7,
        upvotes: 4 + Number(current === 1),
        downvotes: 1 + Number(current === -1),
        score: 3 + current,
        user_vote: current,
      },
    });
  };
  try {
    let post = { id: 7, body: "Keep this text", upvotes: 4, downvotes: 1, score: 3, my_vote: 0 };
    for (const [value, expected] of [
      [1, 1],
      [1, 0],
      [-1, -1],
      [-1, 0],
      [1, 1],
      [-1, -1],
      [1, 1],
    ]) {
      post = await postsApi.vote(post, value);
      assert.equal(post.my_vote, expected);
      assert.equal(post.score, 3 + expected);
      assert.equal(post.upvotes, 4 + Number(expected === 1));
      assert.equal(post.downvotes, 1 + Number(expected === -1));
      assert.equal(post.body, "Keep this text");
    }
    assert.equal((await postsApi.setVote(7, -1)).user_vote, -1);
    assert.deepEqual(requests.at(-1), [
      "/backend/api/v1/reactions/posts/7/vote/",
      "POST",
      '{"value":-1}',
    ]);
    assert.equal((await postsApi.voteState(7)).user_vote, -1);
    assert.equal((await postsApi.removeVote(7)).user_vote, 0);
    assert.equal((await postsApi.removeVote(7)).user_vote, 0);
    const state = await postsApi.voteState(7);
    assert.equal(applyVoteState(post, { ...state, user_vote: null }).my_vote, 0);
    fail = true;
    await assert.rejects(postsApi.vote(post, -1), { status: 400, message: "Invalid vote value." });
    assert.equal(post.my_vote, 1, "Failed requests leave the saved post intact");
  } finally {
    globalThis.fetch = originalFetch;
    if (originalDocument) globalThis.document = originalDocument;
    else delete globalThis.document;
    if (originalStorage) Object.defineProperty(globalThis, "localStorage", originalStorage);
    else delete globalThis.localStorage;
  }
});
