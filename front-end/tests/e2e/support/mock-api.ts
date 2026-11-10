import { test as base, expect } from "@playwright/test";
import type { WatchItem, Watchlist } from "../../../lib/watchlist-api";
import type { Post } from "../../../lib/posts-api";

export const movie = {
  id: "550_movie",
  tmdb_id: 550,
  media_type: "movie",
  title: "Fight Club",
  genres: [],
  overview: "An unexpected friendship changes everything.",
  vote_average: 8.4,
  poster_path: null,
  backdrop_path: null,
  release_date: "1999-10-15",
  adult: false,
};
export const member = {
  id: 42,
  username: "e2e-viewer",
  display_name: "Test Viewer",
  bio: "Stories worth sharing.",
  followers_count: 7,
  following_count: 0,
  avatar: null,
  timezone: "UTC",
  created_at: "2026-01-01T00:00:00Z",
};
export const publicMember = {
  ...member,
  id: 43,
  username: "e2e-public",
  display_name: "Public Member",
};
export const collection = {
  id: 71,
  name: "E2E public collection",
  description: "A fixture collection",
  owner_username: publicMember.username,
  visibility: "public",
  is_default: false,
  item_count: 0,
  items: [],
};
type MockState = { signedIn: boolean; posts: Post[]; unexpected: string[]; requests: string[] };
export const test = base.extend<{ api: MockState }>({
  api: [
    async ({ context, baseURL }, use) => {
      const state: MockState = { signedIn: false, posts: [], unexpected: [], requests: [] };
      let nextId = 1;
      const lists: (Watchlist & { items: WatchItem[] })[] = [];
      await context.addCookies([{ name: "csrftoken", value: "mock-csrf", url: baseURL! }]);
      await context.addInitScript(() => localStorage.setItem("cinebox:intro-seen", "1"));
      await context.route("**/backend/api/v1/**", async (route) => {
        const request = route.request();
        const path = new URL(request.url()).pathname
          .replace("/backend/api/v1/", "")
          .replace(/\/$/, "");
        state.requests.push(`${request.method()} ${path}`);
        const send = (data: unknown, status = 200) =>
          route.fulfill({ status, json: { success: status < 400, data } });
        if (path === "users/me") {
          if (!state.signedIn && request.headers()["x-cinebox-session-probe"] === "1")
            return route.fulfill({ status: 204, headers: { "x-cinebox-session-state": "guest" } });
          return send(member, state.signedIn ? 200 : 401);
        }
        if (path === "auth/token/refresh")
          return route.fulfill({ status: 204, headers: { "x-cinebox-session-state": "guest" } });
        if (path === "auth/account-confirm-email") return send({});
        if (path === "media/movies/550") return send(movie);
        if (path === "media/genres") return send({ movies: [], tv: [] });
        if (/^media\/(trending|discover\/movies|discover\/tv|search)/.test(path))
          return send({ results: [movie], page: 1, total_pages: 1 });
        if (path === "watchlist/toggle/550_movie")
          return send(
            { in_watchlist: false, watchlist_id: null, status: null },
            state.signedIn ? 200 : 401,
          );
        if (path === "reactions/media/550_movie/state")
          return send({ user_reaction: null }, state.signedIn ? 200 : 401);
        if (path === "preferences/media/top-rated") return send([]);
        if (path === "preferences/media/550_movie/stats")
          return send({ average: null, count: 0, distribution: {} });
        if (path === "preferences/media/550_movie/my-rate") return route.fulfill({ status: 204 });
        if (path === "ai/recommend/for-you")
          return send({
            results: [
              {
                tmdb_id: 550,
                content_type: "movie",
                title: "Fight Club",
                poster_path: "/e2e-poster.svg",
              },
            ],
            source: "content",
          });
        if (path === "ai/recommend/by-description") return send({ results: [] });
        if (path === "notifications/unread-count") return send({ unread_count: 0 });
        if (path === "posts/media/550_movie/feed")
          return send(state.posts.filter((p) => p.parent === null));
        if (path === "posts" && request.method() === "POST") {
          const id = nextId++;
          const post: Post = {
            id,
            author: String(member.id),
            author_username: member.username,
            media: movie.id,
            parent: null,
            root: id,
            path: String(id),
            depth: 0,
            title: "",
            body: "",
            is_deleted: false,
            upvotes: 0,
            downvotes: 0,
            score: 0,
            my_vote: 0,
            replies_count: 0,
            created_at: "2026-01-01T00:00:00Z",
            updated_at: "2026-01-01T00:00:00Z",
            ...request.postDataJSON(),
          };
          state.posts.unshift(post);
          return send(post, 201);
        }
        const match = /^posts\/(\d+)\/(edit|delete|thread|reply)$/.exec(path);
        if (match) {
          const post = state.posts.find((p) => p.id === Number(match[1]))!;
          if (!post) return send({}, 404);
          if (match[2] === "thread") return send(state.posts.filter((p) => p.root === post.root));
          if (match[2] === "reply") {
            const id = nextId++;
            const reply = {
              ...post,
              id,
              parent: post.id,
              title: "",
              body: request.postDataJSON().body,
              depth: post.depth + 1,
              path: `${post.path}.${id}`,
            };
            state.posts.push(reply);
            post.replies_count++;
            return send(reply, 201);
          }
          if (match[2] === "edit")
            Object.assign(post, request.postDataJSON(), { updated_at: "2026-01-02T00:00:00Z" });
          if (match[2] === "delete") Object.assign(post, { is_deleted: true, title: "", body: "" });
          return send(post);
        }
        if (path === `users/${publicMember.username}`) return send(publicMember);
        if (path === `watchlist/user/${publicMember.username}/public`) return send([collection]);
        if (path === `watchlist/user/${member.username}`) {
          if (request.method() === "POST") {
            const list = {
              id: 100,
              ...request.postDataJSON(),
              owner_username: member.username,
              is_default: false,
              items: [],
            };
            lists.push(list);
            return send(list, 201);
          }
          return send(lists);
        }
        if (path === "watchlist/public" || path === "watchlist/trending") return send([collection]);
        if (path.startsWith("watchlist/by-media/"))
          return send({ results: [collection], count: 1, next: null });
        if (path === "watchlist/mine") return send(lists);
        const listMatch = /^watchlist\/(100)(?:\/(items|stats|items\/add|items\/550_movie))?$/.exec(
          path,
        );
        if (listMatch) {
          const list = lists.find((item) => item.id === Number(listMatch[1]));
          if (!list) return send({}, 404);
          if (listMatch[2] === "items/add") {
            list.items.push({
              id: 1,
              media: movie.id,
              media_title: movie.title,
              media_poster: null,
              media_tmdb_id: movie.tmdb_id,
              media_type: "movie",
              status: request.postDataJSON().status || "plan_to_watch",
            });
            return send(list.items[0], 201);
          }
          if (listMatch[2] === "items/550_movie" && request.method() === "DELETE") {
            list.items = [];
            return send({});
          }
          if (listMatch[2] === "items") return send(list.items);
          if (listMatch[2] === "stats")
            return send({
              total: list.items.length,
              plan_to_watch: list.items.length,
              watching: 0,
              completed: 0,
              dropped: 0,
            });
          if (request.method() === "DELETE") {
            lists.splice(lists.indexOf(list), 1);
            return send({});
          }
          return send(list);
        }
        if (path === "watchlist/71") return send(collection);
        if (path === `posts/user/${publicMember.username}/movies`)
          return send({ results: [], count: 0 });
        if (path.startsWith("social/followers/") && path.endsWith("/count"))
          return send({ followers: 0 });
        if (path.startsWith("social/followers/") || path.startsWith("social/followings/"))
          return send({ results: [], count: 0, next: null });
        if (path.includes("blocks/") && path.endsWith("/status"))
          return send({ is_blocked: false, has_blocked: false, is_blocked_by: false });
        state.unexpected.push(`${request.method()} ${path}`);
        return send({ detail: `Unmocked endpoint: ${path}` }, 501);
      });
      await use(state);
      expect(state.unexpected, "Every API request must have an explicit mock").toEqual([]);
    },
    { auto: true },
  ],
});
export { expect };
