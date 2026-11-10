// Run: node scripts/library-api.smoke.mjs (no backend writes).
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { resolve, dirname } from "node:path";
import vm from "node:vm";
import ts from "typescript";

const requests = [];
let reaction = null;
let saved = false;
let failState = false;
const storage = new Map([["access_token", "test-token"]]);
const cache = new Map();
function load(file) {
  if (cache.has(file)) return cache.get(file).exports;
  const loaded = { exports: {} };
  cache.set(file, loaded);
  const code = ts.transpileModule(readFileSync(file, "utf8"), {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText;
  vm.runInNewContext(
    code,
    {
      module: loaded,
      exports: loaded.exports,
      require: (name) =>
        load(
          name.startsWith("@/")
            ? resolve(name.slice(2) + ".ts")
            : resolve(dirname(file), name + ".ts"),
        ),
      Headers,
      Response,
      document: { cookie: "csrftoken=test-csrf" },
      URLSearchParams,
      URL,
      localStorage: { getItem: (key) => storage.get(key) ?? null },
      fetch: async (url, options = {}) => {
        requests.push({ url, ...options });
        assert(
          !url.includes("media/library") && !url.includes("media/reactions"),
          "Obsolete endpoint requested",
        );
        let data;
        if (url.endsWith("/users/me/")) data = { id: 1, username: "test-viewer" };
        else if (/\/media\/(movies|tv)\/42\/?$/.test(url))
          data = {
            id: url.includes("/tv/") ? "42_tv" : "42_movie",
            tmdb_id: 42,
            media_type: url.includes("/tv/") ? "tv" : "movie",
            title: "Test",
            poster_path: null,
            backdrop_path: null,
          };
        else if (url.includes("/watchlist/toggle/")) {
          assert.equal(options.method, "GET");
          data = { in_watchlist: saved };
        } else if (url.endsWith("/state/")) {
          if (failState) return { ok: false, status: 503, json: async () => ({}) };
          data = { user_reaction: reaction };
        } else if (url.includes("/reactions/media/")) {
          assert.equal(options.method, "POST");
          const { kind } = JSON.parse(options.body);
          reaction = reaction === kind ? null : kind;
          data = { user_reaction: reaction };
        } else throw new Error(`Unexpected request: ${url}`);
        return { ok: true, status: 200, json: async () => ({ success: true, data }) };
      },
    },
    { filename: file },
  );
  return loaded.exports;
}
const { loadMediaLibrary, toggleReaction } = load(resolve("lib/library-api.ts"));
await loadMediaLibrary("/discover");
assert.equal(requests.length, 0, "Unrelated pages must not fetch personal media state");
for (const type of ["movie", "tv"]) {
  const path = `/media/${type}/42`;
  let state = await loadMediaLibrary(path);
  assert.equal(state.saved.length, 0);
  for (const [kind, expected] of [
    ["like", "like"],
    ["dislike", "dislike"],
    ["dislike", null],
  ]) {
    await toggleReaction(`42_${type}`, kind);
    state = await loadMediaLibrary(path);
    assert.equal(state.reactions[0]?.value ?? null, expected);
  }
  saved = true;
  state = await loadMediaLibrary(path);
  assert.equal(state.saved[0].media_id, `42_${type}`);
  saved = false;
}
failState = true;
await assert.rejects(() => loadMediaLibrary("/media/tv/42"));
console.log(
  "PASS: movie/TV state, string IDs, reaction switch/clear, saved state, failure propagation, no obsolete endpoints.",
);
