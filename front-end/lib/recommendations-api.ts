import { cookieFetch } from "./auth-session";
import { tmdbImage } from "./media-api";
import type { MediaType } from "./media-api";

export type RecommendationMethod = "description" | "cast" | "covers";

export async function getSimilarTitles(
  method: RecommendationMethod,
  tmdbId: number,
  contentType: MediaType,
  signal: AbortSignal,
): Promise<Recommendation[]> {
  const item = { tmdb_id: tmdbId, content_type: contentType };
  const response = await cookieFetch(
    `ai/recommend/by-${method}/`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(method === "covers" ? { items: [item] } : item),
      signal,
    },
    false,
  );
  const payload = await response.json().catch(() => null);
  const data = payload?.data ?? payload;
  if (!response.ok || payload?.success === false || !Array.isArray(data?.results)) {
    throw new Error("Similar titles couldn’t load. Please try again.");
  }
  const unique = new Map<string, Recommendation>();
  for (const row of data.results) {
    if (
      !row ||
      !Number.isSafeInteger(row.tmdb_id) ||
      row.tmdb_id <= 0 ||
      !["movie", "tv"].includes(row.content_type) ||
      typeof row.title !== "string"
    )
      continue;
    if (row.tmdb_id === tmdbId && row.content_type === contentType) continue;
    unique.set(`${row.content_type}:${row.tmdb_id}`, {
      tmdb_id: row.tmdb_id,
      content_type: row.content_type,
      title: row.title,
      poster_path: typeof row.poster_path === "string" ? tmdbImage(row.poster_path, "w500") : null,
      reason: typeof row.reason === "string" ? row.reason : null,
    });
  }
  return [...unique.values()];
}

export interface Recommendation {
  tmdb_id: number;
  content_type: "movie" | "tv";
  title: string;
  poster_path: string | null;
  reason: string | null;
  score?: number;
  match_type?: "similarity" | "popularity" | "cast" | "cover";
}
export interface ForYouFeed {
  results: Recommendation[];
  source: string;
  nextOffset: number;
  hasMore: boolean;
}

function mapRecommendations(rows: unknown[]): Recommendation[] {
  const unique = new Map<string, Recommendation>();
  for (const value of rows) {
    if (!value || typeof value !== "object") continue;
    const row = value as Record<string, unknown>;
    if (
      typeof row.tmdb_id !== "number" ||
      !Number.isSafeInteger(row.tmdb_id) ||
      row.tmdb_id <= 0 ||
      (row.content_type !== "movie" && row.content_type !== "tv") ||
      typeof row.title !== "string"
    )
      continue;
    unique.set(`${row.content_type}:${row.tmdb_id}`, {
      tmdb_id: row.tmdb_id,
      content_type: row.content_type,
      title: row.title,
      poster_path: typeof row.poster_path === "string" ? tmdbImage(row.poster_path, "w500") : null,
      match_type: ["similarity", "popularity", "cast", "cover"].includes(String(row.match_type))
        ? (row.match_type as Recommendation["match_type"])
        : undefined,
      reason: typeof row.reason === "string" ? row.reason : null,
      score: typeof row.score === "number" && Number.isFinite(row.score) ? row.score : undefined,
    });
  }
  return [...unique.values()];
}

async function fetchForYou(signal: AbortSignal, limit?: number, offset = 0): Promise<ForYouFeed> {
  if (limit !== undefined && (!Number.isInteger(limit) || limit < 1 || limit > 50))
    throw new Error("Recommendation limit must be between 1 and 50.");
  if (!Number.isSafeInteger(offset) || offset < 0)
    throw new Error("Recommendation offset must be a non-negative integer.");
  const query =
    limit === undefined
      ? ""
      : `?${new URLSearchParams({ limit: String(limit), offset: String(offset) })}`;
  const response = await cookieFetch(`ai/recommend/for-you/${query}`, { signal });
  if (!response.ok)
    throw new Error(
      response.status === 401
        ? "Sign in again to see your recommendations."
        : "Your recommendations couldn’t load. Please try again.",
    );
  const payload = await response.json();
  const data = payload?.data ?? payload;
  if (payload?.success === false || !Array.isArray(data?.results))
    throw new Error("Your recommendations couldn’t load. Please try again.");
  return {
    results: mapRecommendations(data.results),
    source: typeof data.source === "string" ? data.source : "",
    // Advance by backend rows, including duplicates or malformed entries, not rendered cards.
    nextOffset: offset + data.results.length,
    hasMore: data.results.length >= (limit ?? 10),
  };
}

export async function getForYou(signal: AbortSignal): Promise<Recommendation[]> {
  return (await fetchForYou(signal)).results;
}

export function getForYouFeed(signal: AbortSignal, limit = 24, offset = 0): Promise<ForYouFeed> {
  return fetchForYou(signal, limit, offset);
}
