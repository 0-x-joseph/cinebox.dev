"use client"

import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { LoaderCircle } from "lucide-react"

import { useRouter } from "next/navigation"
import { useEffect, useMemo, useRef, useState } from "react"

import { mediaApi, type Genre, type Genres, type MediaDetail, type MediaItem, type MediaPage, type MediaType } from "@/lib/media-api"

import CircularGallery from "./circular-gallery"
import { MediaMasonry } from "./media-masonry"
import { StaggeredGenreMenu } from "./staggered-genre-menu"

type Filter = "all" | MediaType

const mediaFilters: { label: string; value: Filter }[] = [
  { label: "All", value: "all" },
  { label: "Movies", value: "movie" },
  { label: "TV", value: "tv" },
]

const withPoster = (item: MediaItem): item is MediaItem & { poster_path: string } => Boolean(item.poster_path)

const mediaKey = (item: MediaItem) => `${item.media_type}-${item.tmdb_id}`

const uniqueMedia = (items: MediaItem[]) => {
  const unique = new Map<string, MediaItem>()
  for (const item of items) unique.set(mediaKey(item), item)
  return [...unique.values()]
}

const sameMedia = (left: MediaItem[], right: MediaItem[]) => {
  if (left.length !== right.length) return false
  const rightKeys = new Set(right.map(mediaKey))
  return left.every((item) => rightKeys.has(mediaKey(item)))
}

const loadMediaPages = async (
  loader: (params: Record<string, string | number>) => Promise<MediaPage>,
  params: Record<string, string | number> = {},
  pageCount = 5,
) => {
  const firstPage = await loader({ ...params, page: 1 })
  const availablePages = Number.isFinite(firstPage.total_pages) ? firstPage.total_pages : 1
  const lastPage = Math.min(pageCount, availablePages)
  if (lastPage <= 1) return uniqueMedia(firstPage.results)

  let collected = uniqueMedia(firstPage.results)
  for (let pageNumber = 2; pageNumber <= lastPage; pageNumber += 1) {
    const nextPage = await loader({ ...params, page: pageNumber })
    const merged = uniqueMedia([...collected, ...nextPage.results])
    if (merged.length === collected.length) break
    collected = merged
  }
  return collected
}

export function DiscoverExperience({ initialQuery = "" }: { initialQuery?: string }) {
  const router = useRouter()
  const [trending, setTrending] = useState<MediaItem[]>([])
  const [movies, setMovies] = useState<MediaItem[]>([])
  const [tv, setTv] = useState<MediaItem[]>([])
  const [genres, setGenres] = useState<Genres>({ movies: [], tv: [] })
  const [results, setResults] = useState<MediaItem[] | null>(initialQuery ? [] : null)
  const [filter, setFilter] = useState<Filter>("all")
  const [activeGenre, setActiveGenre] = useState<number | null>(null)
  const [loading, setLoading] = useState(true)
  const [updating, setUpdating] = useState(!!initialQuery)
  const [error, setError] = useState("")
  const detailCache = useRef(new Map<string, MediaDetail>())

  useEffect(() => {
    let cancelled = false
    Promise.allSettled([
      mediaApi.trending(),
      loadMediaPages(mediaApi.discoverMovies),
      loadMediaPages(mediaApi.discoverTv),
      mediaApi.genres(),
    ])
      .then(([trendingResult, movieResult, tvResult, genreResult]) => {
        if (cancelled) return
        if (trendingResult.status === "fulfilled") setTrending(uniqueMedia(trendingResult.value))
        if (movieResult.status === "fulfilled") setMovies(movieResult.value)
        if (tvResult.status === "fulfilled") setTv(tvResult.value)
        if (genreResult.status === "fulfilled") setGenres(genreResult.value)

        const failures = [trendingResult, movieResult, tvResult, genreResult].filter((result) => result.status === "rejected")
        if (failures.length === 4) setError("The media service is unavailable.")
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [])

  useEffect(() => {
    if (!initialQuery) return
    let cancelled = false
    loadMediaPages((params) => filter === "movie" ? mediaApi.searchMovies(initialQuery, params) : filter === "tv" ? mediaApi.searchTv(initialQuery, params) : mediaApi.search(initialQuery, params), {}, 3)
      .then((items) => { if (!cancelled) setResults(items) })
      .catch(() => { if (!cancelled) setError("Search is unavailable. Please try again.") })
      .finally(() => { if (!cancelled) setUpdating(false) })
    return () => { cancelled = true }
  }, [initialQuery, filter])

  const visibleGenres = useMemo(() => {
    if (filter === "movie") return genres.movies
    if (filter === "tv") return genres.tv
    const unique = new Map<number, Genre>()
    for (const genre of [...genres.movies, ...genres.tv]) unique.set(genre.id, genre)
    return [...unique.values()]
  }, [filter, genres])

  const currentItems = useMemo(() => {
    if (results) return uniqueMedia(results)
    if (filter === "movie") return movies
    if (filter === "tv") return tv
    return uniqueMedia([...trending, ...movies, ...tv])
  }, [filter, movies, results, trending, tv])

  const filterLocallyByGenre = async (items: MediaItem[], genreName: string) => {
    const matches: MediaItem[] = []
    const normalizedGenre = genreName.toLocaleLowerCase()

    for (let start = 0; start < items.length; start += 8) {
      const batch = items.slice(start, start + 8)
      const settled = await Promise.allSettled(batch.map(async (item) => {
        const key = mediaKey(item)
        const cached = detailCache.current.get(key)
        if (cached) return cached
        const mediaDetail = item.media_type === "movie" ? await mediaApi.movie(item.tmdb_id) : await mediaApi.tv(item.tmdb_id)
        detailCache.current.set(key, mediaDetail)
        return mediaDetail
      }))

      for (const result of settled) {
        if (result.status === "fulfilled" && result.value.genres.some((genre) => genre.toLocaleLowerCase().includes(normalizedGenre))) {
          matches.push(result.value)
        }
      }
    }

    return uniqueMedia(matches)
  }

  const chooseFilter = (next: Filter) => {
    if (next === filter) return
    setFilter(next)
    setResults(initialQuery ? [] : null)
    setUpdating(!!initialQuery)
    setActiveGenre(null)
  }

  const chooseGenre = async (genreId: number) => {
    setActiveGenre(genreId)
    setUpdating(true)
    setError("")
    try {
      const genreName = visibleGenres.find((genre) => genre.id === genreId)?.name ?? ""
      if (filter === "movie") {
        const discovered = await loadMediaPages(mediaApi.discoverMovies, { with_genres: genreId })
        setResults(sameMedia(discovered, movies) ? await filterLocallyByGenre(movies, genreName) : discovered)
      } else if (filter === "tv") {
        const discovered = await loadMediaPages(mediaApi.discoverTv, { with_genres: genreId })
        setResults(sameMedia(discovered, tv) ? await filterLocallyByGenre(tv, genreName) : discovered)
      } else {
        const [genreMovies, genreTv] = await Promise.all([
          loadMediaPages(mediaApi.discoverMovies, { with_genres: genreId }),
          loadMediaPages(mediaApi.discoverTv, { with_genres: genreId }),
        ])
        const movieMatches = sameMedia(genreMovies, movies) ? await filterLocallyByGenre(movies, genreName) : genreMovies
        const tvMatches = sameMedia(genreTv, tv) ? await filterLocallyByGenre(tv, genreName) : genreTv
        setResults(uniqueMedia([...movieMatches, ...tvMatches]))
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to apply this genre.")
    } finally {
      setUpdating(false)
    }
  }

  const posterMedia = useMemo(() => uniqueMedia(currentItems).filter(withPoster), [currentItems])
  const circularItems = posterMedia.slice(0, 18).map((item) => ({ image: item.poster_path, text: item.title, href: `/media/${item.media_type}/${item.tmdb_id}` }))
  const masonryItems = useMemo(() => {
    const heights = [1.3, 1.52, 1.4, 1.68, 1.46, 1.58]
    return posterMedia.slice(0, 40).map((item, index) => ({
      id: mediaKey(item),
      href: `/media/${item.media_type}/${item.tmdb_id}`,
      image: item.poster_path,
      alt: `${item.title} poster`,
      height: heights[index % heights.length],
    }))
  }, [posterMedia])

  return (
    <main className="min-h-screen overflow-x-hidden bg-black text-white">

      <StaggeredGenreMenu
        genres={visibleGenres}
        activeGenre={activeGenre}
        disabled={loading || updating}
        onSelect={(genreId) => void chooseGenre(genreId)}
      />

      <section className="border-b border-white/10">
        <div className="mx-auto max-w-[1280px] px-5 pt-12 md:px-8 md:pt-16">
          <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Live from CineBox API</p>
          <h1 className="mt-3 text-4xl font-black md:text-6xl">{initialQuery ? `Results for “${initialQuery}”` : "Discover what is moving now."}</h1>
        </div>
        <div className="h-[500px] md:h-[590px]">
          {loading || updating ? <div className="grid h-full place-items-center"><LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" /></div> : circularItems.length > 0 ? (
            <CircularGallery onSelect={(index) => router.push(circularItems[index].href)} items={circularItems} bend={2} borderRadius={0.045} textColor="#ffffff" font="700 30px sans-serif" scrollSpeed={2} scrollEase={0.06} />
          ) : <div className="grid h-full place-items-center text-white/45">No media is available right now.</div>}
        </div>
      </section>

      <section className="mx-auto max-w-[1280px] px-5 py-16 md:px-8 md:py-24">
        <div className="flex flex-wrap items-end justify-between gap-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Selected spotlight</p>
            <h2 className="mt-2 text-3xl font-black md:text-5xl">Open a new world</h2>
          </div>
          <div className="flex border border-white/15 p-1" role="group" aria-label="Media type">
            {mediaFilters.map(({ label, value }) => (
              <button key={value} type="button" onClick={() => chooseFilter(value)} className={`h-9 px-4 text-xs font-semibold uppercase transition ${filter === value ? "bg-[#45f0d0] text-black" : "text-white/55 hover:text-white"}`}>{label}</button>
            ))}
          </div>
        </div>

        {error && <FeedbackAlert tone="error" >{error}</FeedbackAlert>}
        <div className="relative mt-10 min-h-96">
          {updating && <div className="absolute inset-0 z-10 grid place-items-center bg-black/55"><LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" /></div>}
          {masonryItems.length > 0 && <MediaMasonry items={masonryItems} />}
          {!updating && masonryItems.length === 0 && (
            <div className="grid h-full place-items-center text-white/45">No media matches this selection.</div>
          )}
        </div>
      </section>

    </main>
  )
}
