import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

const load = async (file) => {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  const js = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 },
  }).outputText;
  return import(
    `data:text/javascript;base64,${Buffer.from(js).toString("base64")}#${crypto.randomUUID()}`
  );
};

test("optional session probes represent guests without changing protected HTTP errors", async () => {
  const originalFetch = globalThis.fetch;
  const originalOrigin = process.env.BACKEND_ORIGIN;
  process.env.BACKEND_ORIGIN = "http://backend.test";
  try {
    const proxy = await load("../app/backend/[...path]/route.ts");
    let backendStatus = 401;
    globalThis.fetch = async (_url, init) => {
      assert.equal(init.headers.has("x-cinebox-session-probe"), false);
      return Response.json(
        { detail: "Not authenticated" },
        {
          status: backendStatus,
          headers: { "Set-Cookie": "access-token=; Path=/; Max-Age=0; HttpOnly" },
        },
      );
    };
    const call = (path, method = "GET", optional = true) =>
      proxy[method](
        new Request(`http://frontend.test/backend/${path}`, {
          method,
          headers: optional ? { "X-Cinebox-Session-Probe": "1" } : {},
        }),
        { params: Promise.resolve({ path: path.split("/") }) },
      );
    const guest = await call("api/v1/users/me");
    assert.equal(guest.status, 204);
    assert.equal(guest.headers.get("x-cinebox-session-state"), "guest");
    assert.equal(guest.headers.get("cache-control"), "no-store");
    assert.match(guest.headers.get("set-cookie"), /Max-Age=0/);
    assert.equal((await call("api/v1/users/me", "GET", false)).status, 401);
    assert.equal((await call("api/v1/notifications/unread-count")).status, 401);
    assert.equal((await call("api/v1/auth/token", "POST")).status, 401);
    assert.equal((await call("api/v1/auth/token/refresh", "POST")).status, 204);
    for (const status of [400, 403, 429, 500]) {
      backendStatus = status;
      assert.equal((await call("api/v1/users/me")).status, status);
      assert.equal((await call("api/v1/auth/token/refresh", "POST")).status, status);
    }
  } finally {
    globalThis.fetch = originalFetch;
    if (originalOrigin === undefined) delete process.env.BACKEND_ORIGIN;
    else process.env.BACKEND_ORIGIN = originalOrigin;
  }
});

test("concurrent session callers share a probe and renew an expired cookie once", async () => {
  const originalFetch = globalThis.fetch;
  const originalDocument = globalThis.document;
  globalThis.document = { cookie: "csrftoken=test-csrf" };
  try {
    for (const renewed of [false, true]) {
      const { getSession } = await load("../lib/auth-session.ts");
      const calls = [];
      globalThis.fetch = async (url, init) => {
        calls.push(url);
        assert.equal(init.headers.get("X-Cinebox-Session-Probe"), "1");
        if (url.includes("/refresh/")) {
          assert.equal(init.headers.get("X-CSRFToken"), "test-csrf");
          return renewed
            ? Response.json({ data: {} })
            : new Response(null, { status: 204, headers: { "x-cinebox-session-state": "guest" } });
        }
        if (calls.length === 3) return Response.json({ data: { id: 1, username: "test-user" } });
        return new Response(null, { status: 204, headers: { "x-cinebox-session-state": "guest" } });
      };
      const results = await Promise.all([getSession(), getSession(), getSession()]);
      assert.equal(calls.length, renewed ? 3 : 2);
      for (const user of results)
        assert.deepEqual(user, renewed ? { id: 1, username: "test-user" } : null);
    }
    const { getSession } = await load("../lib/auth-session.ts");
    globalThis.fetch = async () => Response.json({ detail: "Unavailable" }, { status: 503 });
    await assert.rejects(getSession(), /could not check your session/);
  } finally {
    globalThis.fetch = originalFetch;
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});

test("login replaces a pending session probe and discards its stale result", async () => {
  const originals = { fetch: globalThis.fetch, window: globalThis.window, localStorage: globalThis.localStorage };
  globalThis.window = new EventTarget();
  globalThis.localStorage = { removeItem() {}, setItem() {} };
  try {
    const { getSession, sessionChanged } = await load("../lib/auth-session.ts");
    const finish = [];
    globalThis.fetch = () => new Promise((resolve) => finish.push(resolve));
    const oldProbe = getSession();
    sessionChanged();
    const newProbe = getSession();
    assert.notEqual(oldProbe, newProbe);
    finish[0](Response.json({ data: { id: 1, username: "old-account" } }));
    await new Promise((resolve) => setImmediate(resolve));
    assert.equal(getSession(), newProbe);
    finish[1](Response.json({ data: { id: 2, username: "current-account" } }));
    for (const user of await Promise.all([oldProbe, newProbe]))
      assert.deepEqual(user, { id: 2, username: "current-account" });
    assert.equal(finish.length, 2);
  } finally {
    for (const [key, value] of Object.entries(originals)) {
      if (value === undefined) delete globalThis[key];
      else globalThis[key] = value;
    }
  }
});
