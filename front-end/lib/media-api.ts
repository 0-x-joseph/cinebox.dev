const API_BASE = "/backend/api/v1/media";

export type MediaType = "movie" | "tv";
export type MediaId = string | number;

export interface MediaItem {
  id?: MediaId;
  tmdb_id: number;
  media_type: MediaType;
  title: string;
  poster_path: string | null;
  backdrop_path?: string | null;
  overview?: string;
  vote_average?: number;
  release_date?: string | null;
}

export interface CastMember {
  id: number;
  name: string;
  character: string;
  profile_path: string | null;
}

export interface WatchProvider {
  id: number;
  name: string;
  logo_path: string | null;
}

export type ProviderOffers = Partial<
  Record<"flatrate" | "rent" | "buy" | "free" | "ads", WatchProvider[]>
>;

export interface MediaDetail extends MediaItem {
  extras_available?: boolean;
  tagline?: string;
  runtime?: number | null;
  directors?: string[];
  creators?: string[];
  languages?: string[];
  studios?: string[];
  cast?: CastMember[];
  trailer_key?: string | null;
  trailers?: { name: string; key: string; official: boolean }[];
  watch_providers?: Record<string, ProviderOffers>;
  recommendations?: MediaItem[];
  id: MediaId;
  adult: boolean;
  overview: string;
  backdrop_path: string | null;
  release_date: string | null;
  genres: string[];
  vote_average: number;
}

export interface Genre {
  id: number;
  name: string;
}

export interface Genres {
  movies: Genre[];
  tv: Genre[];
}

interface ApiEnvelope<T> {
  success: boolean;
  message?: string;
  data: T;
  errors?: unknown;
  pagination?: Pagination;
  meta?: { pagination?: Pagination };
}

interface Pagination {
  count?: number;
  next?: number | string | null;
  previous?: number | string | null;
  page_size?: number;
}

export interface MediaPage {
  next?: number | null;
  previous?: number | null;
  totalKnown?: boolean;
  pagination?: Pagination;
  page: number;
  total_pages: number;
  results: MediaItem[];
}

type QueryParams = Record<string, string | number>;
type MediaCollectionPayload = MediaItem[] | Partial<MediaPage> | null | undefined;

export const tmdbImage = (
  value: string | null,
  size: "w300" | "w500" | "w780" | "w1280" | "original",
) => {
  if (!value) return null;
  if (value.startsWith("/media-image/")) return value;

  const marker = "/t/p/";
  const markerIndex = value.indexOf(marker);
  const rawPath =
    markerIndex >= 0
      ? value
          .slice(markerIndex + marker.length)
          .split("/")
          .slice(1)
          .join("/")
      : value.replace(/^\/+/, "");

  if (!rawPath || (!value.includes("image.tmdb.org") && !value.startsWith("/"))) return value;
  return "/media-image/" + size + "/" + rawPath;
};

const normalizeItem = <T extends MediaItem>(item: T): T => ({
  ...item,
  poster_path: tmdbImage(item.poster_path, "w500"),
  backdrop_path: item.backdrop_path
    ? tmdbImage(item.backdrop_path, "original")
    : (item.backdrop_path ?? null),
});

const normalizeItems = (payload: MediaCollectionPayload) => {
  const results = Array.isArray(payload) ? payload : payload?.results;
  return Array.isArray(results) ? results.map(normalizeItem) : [];
};

const pageNumber = (value: number | string | null | undefined): number | null => {
  if (value == null) return null;
  const number =
    typeof value === "number"
      ? value
      : /^\d+$/.test(value)
        ? Number(value)
        : Number(new URL(value, "http://localhost").searchParams.get("page"));
  return Number.isSafeInteger(number) && number > 0 ? number : null;
};
const normalizePage = (payload: MediaCollectionPayload, requestedPage = 1): MediaPage => {
  const object = Array.isArray(payload) ? undefined : payload;
  const page = object?.page ?? requestedPage;
  const pagination = object?.pagination;
  const explicitTotal = object?.total_pages;
  const next = pagination
    ? pageNumber(pagination.next)
    : page < (explicitTotal ?? 1)
      ? page + 1
      : null;
  const known =
    Number.isFinite(explicitTotal) ||
    (pagination?.page_size !== undefined && pagination?.count !== undefined) ||
    next === null;
  const total =
    explicitTotal ??
    (pagination?.page_size && pagination.count !== undefined
      ? Math.ceil(pagination.count / pagination.page_size)
      : next === null
        ? page
        : Math.max(page, next));
  return {
    page,
    total_pages: Math.max(1, total),
    results: normalizeItems(payload),
    next,
    previous: pagination ? pageNumber(pagination.previous) : page > 1 ? page - 1 : null,
    totalKnown: known,
  };
};

type MediaDetailPayload = Omit<MediaDetail, "genres"> & { genres?: unknown };

function normalizeGenres(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return [
    ...new Set(
      value.flatMap((genre) => {
        const name =
          typeof genre === "string"
            ? genre
            : genre && typeof genre === "object"
              ? genre.name
              : undefined;
        return typeof name === "string" && name.trim() ? [name.trim()] : [];
      }),
    ),
  ];
}

const normalizeDetail = (detail: MediaDetailPayload): MediaDetail => ({
  ...normalizeItem(detail),
  genres: normalizeGenres(detail.genres),
  backdrop_path: tmdbImage(detail.backdrop_path, "original"),
  cast: (detail.cast ?? []).map((person) => ({
    ...person,
    profile_path: tmdbImage(person.profile_path, "w500"),
  })),
  recommendations: (detail.recommendations ?? []).map(normalizeItem),
  watch_providers: Object.fromEntries(
    Object.entries(detail.watch_providers ?? {}).map(([region, offers]) => [
      region,
      Object.fromEntries(
        Object.entries(offers).map(([kind, providers]) => [
          kind,
          providers.map((provider) => ({
            ...provider,
            logo_path: tmdbImage(provider.logo_path, "w500"),
          })),
        ]),
      ),
    ]),
  ),
});

const inFlightRequests = new Map<string, Promise<unknown>>();

async function getSearchPage(path: string, params?: QueryParams): Promise<MediaPage> {
  const requestedPage = Number(params?.page ?? 1);

  const data = await get<MediaCollectionPayload>(`${path}${queryString(params)}`);

  const current = normalizePage(data, requestedPage);

  if (current.next === null || current.next === undefined) {
    return current;
  }

  const nextPage = current.next;

  const nextData = await get<MediaCollectionPayload>(
    `${path}${queryString({
      ...params,
      page: nextPage,
    })}`,
  );

  const next = normalizePage(nextData, nextPage);

  // The next page is empty: the current page is the last one.
  if (next.results.length === 0) {
    return {
      ...current,
      next: null,
      total_pages: current.page,
      totalKnown: true,
    };
  }

  return current;
}

async function get<T>(path: string): Promise<T> {
  const existing = inFlightRequests.get(path);
  if (existing) return existing as Promise<T>;

  const promise = (async () => {
    try {
      const response = await fetch(`${API_BASE}${path}`, {
        headers: {
          accept: "application/json",
        },
        cache: "no-store",
      });
      const payload = (await response.json().catch(() => null)) as ApiEnvelope<T> | null;
      if (!response.ok || !payload?.success) {
        throw new Error(
          response.status === 404
            ? "This title is no longer available. Try exploring another movie or series."
            : "We couldn’t load this content right now. Please try again in a moment.",
        );
      }
      const pagination = payload.meta?.pagination ?? payload.pagination;
      if (pagination) {
        const data = payload.data;
        return { ...(Array.isArray(data) ? { results: data } : data), pagination } as T;
      }
      return payload.data;
    } finally {
      inFlightRequests.delete(path);
    }
  })();

  inFlightRequests.set(path, promise);
  return promise;
}

const queryString = (params?: QueryParams) => {
  if (!params) return "";
  const query = new URLSearchParams(
    Object.entries(params).map(([key, value]) => [key, String(value)]),
  );
  return `?${query.toString()}`;
};

// Only detail-page visits opt in; card enrichment and other background reads do not.
type DetailOptions = { view?: boolean };

export const mediaApi = {
  trending: (window?: "day" | "week") =>
    get<MediaCollectionPayload>(
      `/trending${window ? queryString({ time_window: window }) : ""}`,
    ).then(normalizeItems),
  genres: () => get<Genres>("/genres"),
  discoverMovies: (params?: QueryParams) =>
    get<MediaCollectionPayload>(`/discover/movies${queryString(params)}`).then((data) =>
      normalizePage(data, Number(params?.page ?? 1)),
    ),
  discoverTv: (params?: QueryParams) =>
    get<MediaCollectionPayload>(`/discover/tv${queryString(params)}`).then((data) =>
      normalizePage(data, Number(params?.page ?? 1)),
    ),
  search: (query: string, params?: QueryParams) =>
    getSearchPage(`/search/${encodeURIComponent(query)}`, params),

  searchMovies: (query: string, params?: QueryParams) =>
    getSearchPage(`/search/movies/${encodeURIComponent(query)}`, params),

  searchTv: (query: string, params?: QueryParams) =>
    getSearchPage(`/search/tv/${encodeURIComponent(query)}`, params),
  movie: (tmdbId: number, options: DetailOptions = {}) =>
    get<MediaDetailPayload>(`/movies/${tmdbId}${options.view ? "?view=true" : ""}`).then(
      normalizeDetail,
    ),
  tv: (tmdbId: number, options: DetailOptions = {}) =>
    get<MediaDetailPayload>(`/tv/${tmdbId}${options.view ? "?view=true" : ""}`).then(
      normalizeDetail,
    ),
};
