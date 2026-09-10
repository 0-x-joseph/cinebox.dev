const API_BASE = "/backend/api/v1/media"

export type MediaType = "movie" | "tv"

export interface MediaItem {
  tmdb_id: number
  media_type: MediaType
  title: string
  poster_path: string | null
}

export interface MediaDetail extends MediaItem {
  id: number
  adult: boolean
  overview: string
  backdrop_path: string | null
  release_date: string | null
  genres: string[]
  vote_average: number
}

export interface Genre {
  id: number
  name: string
}

export interface Genres {
  movies: Genre[]
  tv: Genre[]
}

interface ApiEnvelope<T> {
  success: boolean
  message?: string
  data: T
  errors?: unknown
}

export interface MediaPage {
  page: number
  total_pages: number
  results: MediaItem[]
}

type QueryParams = Record<string, string | number>
type MediaCollectionPayload = MediaItem[] | Partial<MediaPage> | null | undefined

const tmdbImage = (value: string | null, size: "w500" | "w1280") => {
  if (!value) return null

  const marker = "/t/p/"
  const markerIndex = value.indexOf(marker)
  const rawPath = markerIndex >= 0
    ? value.slice(markerIndex + marker.length).split("/").slice(1).join("/")
    : value.replace(/^\/+/, "")

  if (!rawPath || (!value.includes("image.tmdb.org") && !value.startsWith("/"))) return value
  return "/media-image/" + size + "/" + rawPath
}

const normalizeItem = <T extends MediaItem>(item: T): T => ({
  ...item,
  poster_path: tmdbImage(item.poster_path, "w500"),
})

const normalizeItems = (payload: MediaCollectionPayload) => {
  const results = Array.isArray(payload) ? payload : payload?.results
  return Array.isArray(results) ? results.map(normalizeItem) : []
}

const normalizePage = (payload: MediaCollectionPayload): MediaPage => ({
  page: !Array.isArray(payload) && Number.isFinite(payload?.page) ? payload?.page as number : 1,
  total_pages: !Array.isArray(payload) && Number.isFinite(payload?.total_pages) ? payload?.total_pages as number : 1,
  results: normalizeItems(payload),
})

const normalizeDetail = (detail: MediaDetail): MediaDetail => ({
  ...normalizeItem(detail),
  backdrop_path: tmdbImage(detail.backdrop_path, "w1280"),
})

async function get<T>(path: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      accept: "application/json",
    },
    cache: "no-store",
  })
  const payload = (await response.json().catch(() => null)) as ApiEnvelope<T> | null
  if (!response.ok || !payload?.success) {
    throw new Error(payload?.message || "The media service is unavailable.")
  }
  return payload.data
}

const queryString = (params?: QueryParams) => {
  if (!params) return ""
  const query = new URLSearchParams(Object.entries(params).map(([key, value]) => [key, String(value)]))
  return `?${query.toString()}`
}

export const mediaApi = {
  trending: () => get<MediaCollectionPayload>("/trending/").then(normalizeItems),
  genres: () => get<Genres>("/genres/"),
  discoverMovies: (params?: QueryParams) => get<MediaCollectionPayload>(`/discover/movies/${queryString(params)}`).then(normalizePage),
  discoverTv: (params?: QueryParams) => get<MediaCollectionPayload>(`/discover/tv/${queryString(params)}`).then(normalizePage),
  search: (query: string, params?: QueryParams) => get<MediaCollectionPayload>(`/search/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  searchMovies: (query: string, params?: QueryParams) => get<MediaCollectionPayload>(`/search/movies/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  searchTv: (query: string, params?: QueryParams) => get<MediaCollectionPayload>(`/search/tv/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  movie: (tmdbId: number) => get<MediaDetail>(`/movies/${tmdbId}/`).then(normalizeDetail),
  tv: (tmdbId: number) => get<MediaDetail>(`/tv/${tmdbId}/`).then(normalizeDetail),
}
