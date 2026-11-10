import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

const source = (file) => readFileSync(new URL(file, import.meta.url), "utf8");
const moduleUrl = (text) =>
  `data:text/javascript;base64,${Buffer.from(ts.transpileModule(text, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText).toString("base64")}`;

test("personal rating reads accept no content but reject invalid ratings and real failures", async () => {
  const session = moduleUrl(source("../lib/auth-session.ts"));
  const users = moduleUrl(
    source("../lib/users-api.ts")
      .replace(
        '"./watchlist-events"',
        JSON.stringify(moduleUrl(source("../lib/watchlist-events.ts"))),
      )
      .replace('"@/lib/auth-session"', JSON.stringify(session)),
  );
  const { mediaRatingsApi } = await import(
    moduleUrl(source("../lib/media-ratings-api.ts").replace('"./users-api"', JSON.stringify(users)))
  );
  const originalFetch = globalThis.fetch;
  try {
    globalThis.fetch = async () => new Response(null, { status: 204 });
    assert.equal(await mediaRatingsApi.get("969681_movie"), null);
    const rating = { id: 1, media: "969681_movie", rate: 4 };
    globalThis.fetch = async () => Response.json({ data: rating });
    assert.deepEqual(await mediaRatingsApi.get("969681_movie"), rating);
    globalThis.fetch = async () => Response.json({ data: { rate: 9 } });
    await assert.rejects(mediaRatingsApi.get("969681_movie"), /could not be read/);
    for (const status of [403, 500]) {
      globalThis.fetch = async () => Response.json({ detail: "Failed" }, { status });
      await assert.rejects(mediaRatingsApi.get("969681_movie"), { status });
    }
  } finally {
    globalThis.fetch = originalFetch;
  }
});

test("proxy normalizes only missing optional rating GETs, preserving other statuses", async () => {
  const originalFetch = globalThis.fetch;
  const originalOrigin = process.env.BACKEND_ORIGIN;
  process.env.BACKEND_ORIGIN = "http://backend.test";
  try {
    const proxy = await import(moduleUrl(source("../app/backend/[...path]/route.ts")));
    let status = 404;
    globalThis.fetch = async () => Response.json({ detail: "Not found" }, { status });
    const call = (path, method = "GET") =>
      proxy[method](new Request(`http://frontend.test/backend/${path}`, { method }), {
        params: Promise.resolve({ path: path.split("/") }),
      });
    const path = "api/v1/preferences/media/969681_movie/my-rate";
    const empty = await call(path);
    assert.equal(empty.status, 204);
    assert.equal(await empty.text(), "");
    assert.equal(empty.headers.get("cache-control"), "no-store");
    assert.equal((await call(path, "POST")).status, 404);
    assert.equal(
      (await call("api/v1/preferences/media/969681_movie/rate/delete", "DELETE")).status,
      404,
    );
    assert.equal((await call("api/v1/media/movies/969681")).status, 404);
    for (const failure of [401, 403, 429, 500]) {
      status = failure;
      assert.equal((await call(path)).status, failure);
    }
  } finally {
    globalThis.fetch = originalFetch;
    if (originalOrigin === undefined) delete process.env.BACKEND_ORIGIN;
    else process.env.BACKEND_ORIGIN = originalOrigin;
  }
});
