import { authenticatedRequest, ProfileError } from "./users-api";
import type { MediaId } from "./media-api";

export interface Post {
  id: number;
  author: string;
  author_username: string | null;
  media: string;
  parent: number | null;
  root: number | null;
  path: string;
  depth: number;
  title: string;
  body: string;
  is_deleted: boolean;
  upvotes: number;
  downvotes: number;
  score: number;
  my_vote: number | null;
  replies_count: number;
  created_at: string;
  updated_at: string;
}

export interface PublicMovieComment extends Post {
  media_title: string;
  media_poster: string | null;
  media_year: number | null;
  media_type: "movie" | "tv";
  media_tmdb_id: number;
  is_spoiler?: boolean;
}

export type VoteValue = 1 | -1;
export interface VoteState {
  post_id: number;
  upvotes: number;
  downvotes: number;
  score: number;
  user_vote: VoteValue | 0 | null;
}

export function applyVoteState(post: Post, state: VoteState): Post {
  return {
    ...post,
    upvotes: state.upvotes,
    downvotes: state.downvotes,
    score: state.score,
    my_vote: state.user_vote ?? 0,
  };
}

export type PostSort = "hot" | "top" | "new";
export type PostFields = { title: string; body: string };
type PostPage = { results: Post[]; count: number; next: string | null };
type Options = Parameters<typeof authenticatedRequest>[1];
export const POSTS_PER_PAGE = 10;

async function request<T>(path: string, options?: Options): Promise<T> {
  try {
    const result = await authenticatedRequest<T>(path, options);
    if (result === null) throw new Error("The discussion response was empty. Please try again.");
    return result;
  } catch (error) {
    if (error instanceof ProfileError) {
      const message =
        error.status === 401
          ? "Sign in again to join the discussion."
          : error.status === 403
            ? "You don’t have permission to change this post."
            : error.status === 404
              ? "This discussion or title is no longer available."
              : Object.values(error.fields).join(" ") ||
                "We couldn’t load or save this discussion. Please try again.";
      throw new ProfileError(error.status, message, error.fields);
    }
    throw error;
  }
}

function postList(result: Post[] | PostPage): Post[] {
  const posts = Array.isArray(result) ? result : result?.results;
  if (!Array.isArray(posts)) throw new Error("We couldn’t read the discussion. Please try again.");
  return posts;
}

export const postsApi = {
  async byPublicAuthor(username: string, offset = 0) {
    type CommentPayload = Omit<PublicMovieComment, "media_tmdb_id" | "media_type"> & {
      tmdb_id?: number;
      media_tmdb_id?: number;
    };
    const page = await request<{ results: CommentPayload[]; count: number }>(
      `posts/user/${encodeURIComponent(username)}/movies/?include_tv=true&limit=10&offset=${offset}`,
    );
    return {
      ...page,
      results: page.results.map((comment): PublicMovieComment => {
        const tmdbId = comment.tmdb_id ?? comment.media_tmdb_id;
        if (!Number.isSafeInteger(tmdbId) || tmdbId! <= 0)
          throw new Error("This comment is missing its media identifier.");
        const mediaType = /_(movie|tv)$/.exec(String(comment.media))?.[1];
        if (mediaType !== "movie" && mediaType !== "tv")
          throw new Error("This comment is missing its media type.");
        return { ...comment, media_type: mediaType, media_tmdb_id: tmdbId! };
      }),
    };
  },
  async feed(media: MediaId, sort: PostSort, offset = 0) {
    const result = await request<Post[] | PostPage>(
      `posts/media/${encodeURIComponent(media)}/feed?sort=${sort}&limit=${POSTS_PER_PAGE}&offset=${offset}`,
      { optionalAuth: true },
    );
    const posts = postList(result);
    return {
      posts,
      count: Array.isArray(result) ? null : result.count,
      hasMore: Array.isArray(result) ? posts.length === POSTS_PER_PAGE : Boolean(result.next),
    };
  },
  async thread(id: number) {
    return postList(await request<Post[] | PostPage>(`posts/${id}/thread`, { optionalAuth: true }));
  },
  create: (media: MediaId, fields: PostFields) =>
    request<Post>("posts", { method: "POST", json: { media: String(media), ...fields } }),
  reply: (id: number, fields: PostFields) =>
    request<Post>(`posts/${id}/reply`, { method: "POST", json: { body: fields.body } }),
  edit: (id: number, fields: PostFields) =>
    request<Post>(`posts/${id}/edit`, { method: "PATCH", json: fields }),
  remove: (id: number) => request<Post>(`posts/${id}/delete`, { method: "DELETE" }),
  upvote: (id: number) => request<VoteState>(`reactions/posts/${id}/upvote/`, { method: "POST" }),
  downvote: (id: number) =>
    request<VoteState>(`reactions/posts/${id}/downvote/`, { method: "POST" }),
  setVote: (id: number, value: VoteValue) =>
    request<VoteState>(`reactions/posts/${id}/vote/`, { method: "POST", json: { value } }),
  removeVote: (id: number) =>
    request<VoteState>(`reactions/posts/${id}/vote/remove/`, { method: "DELETE" }),
  voteState: (id: number) => request<VoteState>(`reactions/posts/${id}/vote/state/`),
  async vote(post: Post, value: VoteValue): Promise<Post> {
    const state = await (post.my_vote === value
      ? postsApi.removeVote(post.id)
      : value === 1
        ? postsApi.upvote(post.id)
        : postsApi.downvote(post.id));
    return applyVoteState(post, state);
  },
};
