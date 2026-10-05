import { cookieFetch } from "./auth-session"
import { tmdbImage } from "./media-api"
import type { MediaType } from "./media-api"

export type RecommendationMethod = "description" | "cast" | "covers"

export async function getSimilarTitles(method: RecommendationMethod, tmdbId: number, contentType: MediaType, signal: AbortSignal): Promise<Recommendation[]> {
  const item = { tmdb_id: tmdbId, content_type: contentType }
  const response = await cookieFetch(`ai/recommend/by-${method}/`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(method === "covers" ? { items: [item] } : item),
    signal,
  }, false)
  const payload = await response.json().catch(() => null)
  const data = payload?.data ?? payload
  if (!response.ok || payload?.success === false || !Array.isArray(data?.results)) {
    throw new Error("Similar titles couldn’t load. Please try again.")
  }
  const unique = new Map<string, Recommendation>()
  for (const row of data.results) {
    if (!row || !Number.isSafeInteger(row.tmdb_id) || row.tmdb_id <= 0 || !["movie", "tv"].includes(row.content_type) || typeof row.title !== "string") continue
    if (row.tmdb_id === tmdbId && row.content_type === contentType) continue
    unique.set(`${row.content_type}:${row.tmdb_id}`, { tmdb_id: row.tmdb_id, content_type: row.content_type, title: row.title, poster_path: typeof row.poster_path === "string" ? tmdbImage(row.poster_path, "w500") : null, reason: typeof row.reason === "string" ? row.reason : null })
  }
  return [...unique.values()]
}

export interface Recommendation { tmdb_id: number; content_type: "movie" | "tv"; title: string; poster_path: string | null; reason: string | null }
export async function getForYou(signal: AbortSignal): Promise<Recommendation[]> {
  const response = await cookieFetch("ai/recommend/for-you/", { signal })
  if (!response.ok) throw new Error(response.status === 401 ? "Sign in again to see your recommendations." : "Your recommendations couldn’t load. Please try again.")
  const payload = await response.json()
  const data = payload?.data ?? payload
  if (!Array.isArray(data?.results)) throw new Error("Your recommendations couldn’t load. Please try again.")
  const unique = new Map<string, Recommendation>()
  for (const row of data.results) {
    if (!row || !Number.isSafeInteger(row.tmdb_id) || row.tmdb_id <= 0 || !["movie", "tv"].includes(row.content_type) || typeof row.title !== "string") continue
    unique.set(`${row.content_type}:${row.tmdb_id}`, { tmdb_id: row.tmdb_id, content_type: row.content_type, title: row.title, poster_path: typeof row.poster_path === "string" ? tmdbImage(row.poster_path, "w500") : null, reason: typeof row.reason === "string" ? row.reason : null })
  }
  return [...unique.values()]
}
