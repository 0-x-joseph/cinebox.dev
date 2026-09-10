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

const normalizePage = (page: MediaPage): MediaPage => ({
  ...page,
  results: page.results.map(normalizeItem),
})

const normalizeDetail = (detail: MediaDetail): MediaDetail => ({
  ...normalizeItem(detail),
  backdrop_path: tmdbImage(detail.backdrop_path, "w1280"),
})

function accessToken() {
  return typeof window === "undefined" ? null : localStorage.getItem("access_token")
}

async function get<T>(path: string): Promise<T> {
  const token = accessToken()
  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      accept: "application/json",
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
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
  trending: () => get<{ results: MediaItem[] }>("/trending/").then((data) => data.results.map(normalizeItem)),
  genres: () => get<Genres>("/genres/"),
  discoverMovies: (params?: QueryParams) => get<MediaPage>(`/discover/movies/${queryString(params)}`).then(normalizePage),
  discoverTv: (params?: QueryParams) => get<MediaPage>(`/discover/tv/${queryString(params)}`).then(normalizePage),
  search: (query: string, params?: QueryParams) => get<MediaPage>(`/search/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  searchMovies: (query: string, params?: QueryParams) => get<MediaPage>(`/search/movies/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  searchTv: (query: string, params?: QueryParams) => get<MediaPage>(`/search/tv/${encodeURIComponent(query)}/${queryString(params)}`).then(normalizePage),
  movie: (tmdbId: number) => get<MediaDetail>(`/movies/${tmdbId}/`).then(normalizeDetail),
  tv: (tmdbId: number) => get<MediaDetail>(`/tv/${tmdbId}/`).then(normalizeDetail),
}
