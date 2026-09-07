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

interface MediaPage {
  page: number
  total_pages: number
  results: MediaItem[]
}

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

const queryString = (params?: Record<string, string | number>) => {
  if (!params) return ""
  const query = new URLSearchParams(Object.entries(params).map(([key, value]) => [key, String(value)]))
  return `?${query.toString()}`
}

export const mediaApi = {
  trending: () => get<{ results: MediaItem[] }>("/trending/").then((data) => data.results),
  genres: () => get<Genres>("/genres/"),
  discoverMovies: (params?: Record<string, string | number>) => get<MediaPage>(`/discover/movies/${queryString(params)}`),
  discoverTv: (params?: Record<string, string | number>) => get<MediaPage>(`/discover/tv/${queryString(params)}`),
  search: (query: string) => get<MediaPage>(`/search/${encodeURIComponent(query)}/`),
  searchMovies: (query: string) => get<MediaPage>(`/search/movies/${encodeURIComponent(query)}/`),
  searchTv: (query: string) => get<MediaPage>(`/search/tv/${encodeURIComponent(query)}/`),
  movie: (tmdbId: number) => get<MediaDetail>(`/movies/${tmdbId}/`),
  tv: (tmdbId: number) => get<MediaDetail>(`/tv/${tmdbId}/`),
}
