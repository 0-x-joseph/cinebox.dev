import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import ts from "typescript";
import { test } from "node:test";

const calls = [];
let invalidations = 0;
let fail = false;
const entry = {
  id: 1,
  media: "550_movie",
  media_title: "Fight Club",
  media_poster: "/poster.jpg",
  status: "watching",
};
const testModule = { exports: {} };
vm.runInNewContext(
  ts.transpileModule(readFileSync("lib/watchlist-api.ts", "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText,
  {
    module: testModule,
    exports: testModule.exports,
    URLSearchParams,
    require: (path) =>
      path.includes("watchlist-events")
        ? { watchlistsChanged: () => invalidations++ }
        : {
            ProfileError: class extends Error {},
            authenticatedRequest: async (path, options) => {
              calls.push({ path, options });
              if (fail) throw new Error("Connection lost");
              if (path === "watchlist/42") return { id: 42, items: [entry] };
              return { results: [], next: "?page=2", count: 2 };
            },
          },
  },
);
const { watchlistApi, watchlistArtwork } = testModule.exports;

test("discovery parameters preserve server ordering and by-media keeps the backend key", async () => {
  await watchlistApi.browse("trending", { days: 30, limit: 100 });
  assert.equal(calls.at(-1).path, "watchlist/trending?limit=100&days=30");
  await watchlistApi.browse("public", { days: 7, limit: 50 });
  assert.equal(calls.at(-1).path, "watchlist/public?limit=50");
  const result = await watchlistApi.byMedia("550_movie", 2);
  assert.equal(calls.at(-1).path, "watchlist/by-media/550_movie/?page=2");
  assert.equal(result.next, "?page=2");
});
test("add defaults to plan_to_watch and sends an explicit status when selected", async () => {
  await watchlistApi.add(42, "550_movie");
  assert.equal(calls.at(-1).options.json.status, "plan_to_watch");
  await watchlistApi.add(42, "1396_tv", "completed");
  assert.equal(calls.at(-1).options.json.status, "completed");
  assert.equal(calls.at(-1).options.json.media_id, "1396_tv");
});
test("toggle options match backend and uncertain mutation failures invalidate views", async () => {
  await watchlistApi.toggle("550_movie", { watchlist_id: 42, status: "watching" });
  assert.equal(calls.at(-1).options.json.watchlist_id, 42);
  const before = invalidations;
  fail = true;
  await assert.rejects(watchlistApi.removeItem(42, "550_movie"), /Connection lost/);
  fail = false;
  assert.equal(invalidations, before + 1);
});
test("artwork reuses loaded detail data instead of requesting all items again", async () => {
  await watchlistApi.detail(42);
  const before = calls.length;
  const posters = await watchlistArtwork(42);
  assert.equal(posters[0].media_poster, "/poster.jpg");
  assert.equal(calls.length, before);
});
