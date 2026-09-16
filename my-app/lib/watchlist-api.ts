import { authenticatedRequest, ProfileError } from "./users-api"
import { mediaApi, type MediaItem } from "./media-api"

export const visibilityLabels = { private: "Private", followers_only: "Followers only", public: "Public" } as const
export const statusLabels = { plan_to_watch: "Want to watch", watching: "Watching", completed: "Watched", dropped: "Dropped" } as const
export type Visibility = keyof typeof visibilityLabels
export type WatchStatus = keyof typeof statusLabels
export interface Watchlist { id: number; name: string; description: string | null; visibility: Visibility; owner_username: string; item_count?: number; is_default: boolean }
export interface WatchItem { id: number; media: number; media_title: string; media_poster: string | null; media_tmdb_id: number; media_type: "movie" | "tv"; status: WatchStatus }
export interface WatchStats { total: number; plan_to_watch: number; watching: number; completed: number; dropped: number }
export interface SavedState { in_watchlist: boolean; watchlist_id: number | null; status: WatchStatus | null }
export interface Page<T> { results: T[]; next: string | null; count: number }
type Options = Parameters<typeof authenticatedRequest>[1]

export async function watchRequest<T>(path: string, options?: Options): Promise<T> {
  try { return await authenticatedRequest<T>(`watchlist/${path}`, options) as T }
  catch (error) {
    if (error instanceof ProfileError) {
      const message = error.status === 401 ? "Sign in to manage your watchlists." : error.status === 403 ? "This list is private or only available to the owner’s followers." : error.status === 404 ? "This watchlist or title is no longer available." : Object.values(error.fields).join(" ") || "We couldn’t update or load this watchlist. Please try again."
      throw new ProfileError(error.status, message)
    }
    throw error
  }
}
function query(values: Record<string, string | number | undefined>) {
  return new URLSearchParams(Object.entries(values).filter(([, value]) => value !== undefined && value !== "").map(([key, value]) => [key, String(value)])).toString()
}
export function pageOf<T>(data: Page<T> | T[]): Page<T> {
  if (Array.isArray(data)) return { results: data, count: data.length, next: null }
  if (!data || !Array.isArray(data.results)) throw new Error("The list response could not be read.")
  return data
}
export async function allMyLists() {
  const lists: Watchlist[] = []
  let page = 1
  while (true) {
    const result = await watchlistApi.mine(page)
    lists.push(...result.results)
    if (!result.next) return lists
    page++
  }
}
export async function resolveMediaId(media: MediaItem) {
  if (media.id && Number.isSafeInteger(media.id) && media.id > 0) return media.id
  const detail = await (media.media_type === "tv" ? mediaApi.tv(media.tmdb_id) : mediaApi.movie(media.tmdb_id))
  if (!Number.isSafeInteger(detail.id) || detail.id <= 0) throw new Error("This title isn’t available to save yet.")
  return detail.id
}
export const watchlistApi = {
  mine: async (page = 1) => pageOf(await watchRequest<Page<Watchlist>>(`mine?page=${page}`)),
  browse: async (kind: "public" | "trending") => pageOf(await watchRequest<Watchlist[]>(kind, { optionalAuth: true })),
  user: async (username: string, page = 1, q = "") => pageOf(await watchRequest<Page<Watchlist>>(`user/${encodeURIComponent(username)}${q ? "/search" : ""}?${query({ page, q })}`, { optionalAuth: true })),
  detail: (id: number) => watchRequest<Watchlist & { items: WatchItem[] }>(String(id), { optionalAuth: true }),
  items: async (id: number, page = 1, q = "", status = "") => pageOf(await watchRequest<Page<WatchItem>>(`${id}/${q ? "search" : "items"}?${query({ page, q, status: q ? undefined : status })}`)),
  stats: (id: number) => watchRequest<WatchStats>(`${id}/stats`),
  create: (username: string, fields: { name: string; description: string; visibility: Visibility }) => watchRequest<Watchlist>(`user/${encodeURIComponent(username)}`, { method: "POST", json: fields }),
  edit: (id: number, fields: { name: string; description: string; visibility: Visibility }) => watchRequest<Watchlist>(String(id), { method: "PATCH", json: fields }),
  remove: (id: number) => watchRequest<void>(String(id), { method: "DELETE" }),
  setDefault: (id: number) => watchRequest<Watchlist>(`${id}/set-default`, { method: "POST" }),
  saved: (id: number) => watchRequest<SavedState>(`toggle/${id}`),
  toggle: (id: number) => watchRequest<SavedState>(`toggle/${id}`, { method: "POST" }),
  add: (list: number, media: number) => watchRequest(`${list}/items/add`, { method: "POST", json: { media_id: media } }),
  removeItem: (list: number, media: number) => watchRequest(`${list}/items/${media}`, { method: "DELETE" }),
  status: (list: number, media: number, status: WatchStatus) => watchRequest(`${list}/items/${media}/status`, { method: "PATCH", json: { status } }),
  move: (media: number, from: number, to: number) => watchRequest(`move/${media}`, { method: "POST", json: { from_watchlist_id: from, to_watchlist_id: to } }),
}
