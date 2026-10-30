import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import vm from "node:vm";
import ts from "typescript";
import { test } from "node:test";

const entry = {
  id: 1,
  media: "550_movie",
  media_title: "Fight Club",
  media_poster: null,
  status: "plan_to_watch",
};
const requests = [];
const testModule = { exports: {} };
vm.runInNewContext(
  ts.transpileModule(readFileSync("lib/watchlist-api.ts", "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS },
  }).outputText,
  {
    module: testModule,
    exports: testModule.exports,
    URLSearchParams,
    require: () => ({
      authenticatedRequest: async (path) => {
        requests.push(path);
        return path === "watchlist/1"
          ? { id: 1, items: [entry] }
          : { results: [entry], count: 1, next: null };
      },
    }),
  },
);
const { normalizeWatchItem, watchlistApi } = testModule.exports;

test("Django media keys become valid movie and TV route fields without changing mutation IDs", () => {
  for (const [media, type, id] of [
    ["550_movie", "movie", 550],
    ["1396_tv", "tv", 1396],
  ]) {
    const result = normalizeWatchItem({ ...entry, media });
    assert.equal(`/media/${result.media_type}/${result.media_tmdb_id}`, `/media/${type}/${id}`);
    assert.equal(result.media, media);
  }
  const expanded = normalizeWatchItem({
    ...entry,
    media: 42,
    media_type: "tv",
    media_tmdb_id: 1396,
  });
  assert.equal(expanded.media_tmdb_id, 1396);
  for (const media of ["unknown", "0_movie", "550_person", undefined]) {
    assert.throws(() => normalizeWatchItem({ ...entry, media }), /missing media details/);
  }
});
test("detail, paginated items and search all normalize their entries", async () => {
  const detail = await watchlistApi.detail(1);
  const items = await watchlistApi.items(1, 2);
  const search = await watchlistApi.items(1, 1, "Fight");
  for (const item of [detail.items[0], items.results[0], search.results[0]]) {
    assert.equal(item.media_type, "movie");
    assert.equal(item.media_tmdb_id, 550);
  }
  assert.equal(items.count, 1);
  assert.equal(items.next, null);
  assert(requests.some((path) => path.includes("/search?")));
});
