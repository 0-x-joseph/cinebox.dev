import { authenticatedRequest } from "./users-api";
import type { MediaRating } from "./media-ratings-api";
import type { Post } from "./posts-api";

export interface BlockStatus {
  user_id: string;
  is_blocked: boolean;
  has_blocked: boolean;
  is_blocked_by: boolean;
}
export interface BlockedUser {
  user_id: string;
  username: string;
  reason: string;
  created_at: string;
}
export interface RatingStats {
  average: number | null;
  count: number;
  distribution: Record<string, number>;
}
export interface RatingSummary {
  total_rated: number;
  average_given: number | null;
}
export interface TopRated {
  id: string;
  title: string;
  avg_rate: number;
  votes: number;
}

async function get<T>(path: string): Promise<T> {
  const result = await authenticatedRequest<T>(path);
  if (result === null) throw new Error("The response was empty. Please try again.");
  return result;
}
export function mediaHref(id: string) {
  const match = /^(\d+)_(movie|tv)$/.exec(id);
  return match ? `/media/${match[2]}/${match[1]}` : null;
}
export const blocksApi = {
  status: (id: string | number) =>
    get<BlockStatus>(`social/blocks/${encodeURIComponent(id)}/status/`),
  list: (page = 1) => get<BlockedUser[]>(`social/blocks/list/?page=${page}&page_size=20`),
  block: (id: string | number) =>
    authenticatedRequest("social/blocks/", { method: "POST", json: { user_id: String(id) } }),
  unblock: (id: string | number) =>
    authenticatedRequest(`social/blocks/${encodeURIComponent(id)}/`, { method: "DELETE" }),
};
export const communityApi = {
  ratings: () => get<MediaRating[]>("preferences/ratings/me/"),
  summary: () => get<RatingSummary>("preferences/ratings/summary/"),
  stats: async (id: string | number) => {
    const result = await get<RatingStats>(`preferences/media/${encodeURIComponent(id)}/stats/`);
    if (
      !Number.isInteger(result.count) ||
      !result.distribution ||
      (result.average !== null && !Number.isFinite(result.average))
    )
      throw new Error("Invalid rating statistics.");
    return result;
  },
  top: () => get<TopRated[]>("preferences/media/top-rated/?min_votes=1&limit=12"),
  bulk: (items: { media: string; rate: number }[]) =>
    authenticatedRequest<MediaRating[]>("preferences/ratings/bulk/", {
      method: "POST",
      json: { items },
    }),
  posts: (offset = 0) =>
    get<{ results: Post[]; count: number }>(`posts/me/?limit=20&offset=${offset}`),
};
