"use client"

import { ArrowLeft, LoaderCircle, Search } from "lucide-react"
import Link from "next/link"
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react"

import { mediaApi, type Genre, type Genres, type MediaDetail, type MediaItem, type MediaPage, type MediaType } from "@/lib/media-api"

import CircularGallery from "./circular-gallery"
import DomeGallery from "./dome-gallery"
import { LineSidebar } from "./line-sidebar"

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

export function DiscoverExperience() {
  const [trending, setTrending] = useState<MediaItem[]>([])
  const [movies, setMovies] = useState<MediaItem[]>([])
  const [tv, setTv] = useState<MediaItem[]>([])
  const [genres, setGenres] = useState<Genres>({ movies: [], tv: [] })
  const [results, setResults] = useState<MediaItem[] | null>(null)
  const [filter, setFilter] = useState<Filter>("all")
  const [activeGenre, setActiveGenre] = useState<number | null>(null)
  const [query, setQuery] = useState("")
  const [loading, setLoading] = useState(true)
  const [updating, setUpdating] = useState(false)
  const [error, setError] = useState("")
  const detailCache = useRef(new Map<string, MediaDetail>())

  useEffect(() => {
    let cancelled = false
    Promise.all([
      mediaApi.trending(),
      loadMediaPages(mediaApi.discoverMovies),
      loadMediaPages(mediaApi.discoverTv),
      mediaApi.genres(),
    ])
      .then(([trendingData, movieData, tvData, genreData]) => {
        if (cancelled) return
        setTrending(uniqueMedia(trendingData))
        setMovies(movieData)
        setTv(tvData)
        setGenres(genreData)
      })
      .catch((caught: unknown) => {
        if (!cancelled) setError(caught instanceof Error ? caught.message : "Unable to load media.")
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })
    return () => { cancelled = true }
  }, [])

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

  const search = async (event: FormEvent) => {
    event.preventDefault()
    const value = query.trim()
    if (!value) {
      setResults(null)
      return
    }
    setUpdating(true)
    setError("")
    setActiveGenre(null)
    try {
      const searchLoader = filter === "movie"
        ? (params: Record<string, string | number>) => mediaApi.searchMovies(value, params)
        : filter === "tv"
          ? (params: Record<string, string | number>) => mediaApi.searchTv(value, params)
          : (params: Record<string, string | number>) => mediaApi.search(value, params)
      setResults(await loadMediaPages(searchLoader, {}, 3))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Search is unavailable.")
    } finally {
      setUpdating(false)
    }
  }

  const chooseFilter = (next: Filter) => {
    setFilter(next)
    setResults(null)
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

  const posterMedia = uniqueMedia(currentItems).filter(withPoster)
  const circularItems = posterMedia.slice(0, 18).map((item) => ({ image: item.poster_path, text: item.title }))
  const featured = posterMedia.slice(0, 175)

  return (
    <main className="min-h-screen overflow-x-hidden bg-black text-white">
      <header className="sticky top-0 z-40 border-b border-white/10 bg-black/80 backdrop-blur-xl">
        <div className="mx-auto flex min-h-20 max-w-[1280px] items-center gap-4 px-5 py-3 md:px-8">
          <Link href="/" title="Back to CineBox" aria-label="Back to CineBox" className="grid h-10 w-10 shrink-0 place-items-center border border-white/15 text-white/70 transition hover:border-[#45f0d0]/60 hover:text-[#45f0d0]">
            <ArrowLeft className="h-4 w-4" />
          </Link>
          <Link href="/" className="shrink-0 text-xl font-black text-[#45f0d0] md:text-2xl">CineBox</Link>
          <form onSubmit={search} className="ml-auto flex min-w-0 flex-1 items-center border border-white/15 bg-white/[0.04] sm:max-w-md">
            <Search className="ml-3 h-4 w-4 shrink-0 text-white/35" />
            <input value={query} onChange={(event) => setQuery(event.target.value)} className="h-10 min-w-0 flex-1 bg-transparent px-3 text-sm text-white outline-none placeholder:text-white/30" placeholder="Search movies and TV" aria-label="Search movies and TV" />
            <button type="submit" disabled={updating} title="Search" aria-label="Search" className="grid h-10 w-10 shrink-0 place-items-center text-[#45f0d0] disabled:opacity-40">
              {updating ? <LoaderCircle className="h-4 w-4 animate-spin" /> : <Search className="h-4 w-4" />}
            </button>
          </form>
        </div>
      </header>

      <section className="border-b border-white/10">
        <div className="mx-auto max-w-[1280px] px-5 pt-12 md:px-8 md:pt-16">
          <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Live from CineBox API</p>
          <h1 className="mt-3 text-4xl font-black md:text-6xl">Discover what is moving now.</h1>
        </div>
        <div className="h-[500px] md:h-[590px]">
          {loading ? <div className="grid h-full place-items-center"><LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" /></div> : circularItems.length > 0 ? (
            <CircularGallery items={circularItems} bend={2} borderRadius={0.045} textColor="#ffffff" font="700 30px sans-serif" scrollSpeed={2} scrollEase={0.06} />
          ) : <div className="grid h-full place-items-center text-white/45">No trending media available.</div>}
        </div>
      </section>

      <section className="mx-auto max-w-[1280px] px-5 py-16 md:px-8 md:py-24">
        <div className="grid gap-10 md:grid-cols-[170px_minmax(0,1fr)] lg:grid-cols-[200px_minmax(0,1fr)]">
          <aside className="hidden md:block">
            <div className="sticky top-28">
              <p className="mb-5 text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Filter</p>
              <LineSidebar
                items={mediaFilters.map((item) => item.label)}
                activeIndex={mediaFilters.findIndex((item) => item.value === filter)}
                onItemClick={(index) => chooseFilter(mediaFilters[index].value)}
              />
            </div>
          </aside>
          <div className="min-w-0">
            <div className="flex flex-wrap items-end justify-between gap-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Selected spotlight</p>
            <h2 className="mt-2 text-3xl font-black md:text-5xl">Open a new world</h2>
          </div>
          <div className="flex border border-white/15 p-1 md:hidden" role="group" aria-label="Media type">
            {(["all", "movie", "tv"] as const).map((value) => (
              <button key={value} type="button" onClick={() => chooseFilter(value)} className={`h-9 px-4 text-xs font-semibold uppercase transition ${filter === value ? "bg-[#45f0d0] text-black" : "text-white/55 hover:text-white"}`}>{value === "all" ? "All" : value === "movie" ? "Movies" : "TV"}</button>
            ))}
          </div>
            </div>

            <div className="mt-8 flex gap-2 overflow-x-auto pb-3">
          {visibleGenres.map((genre) => (
            <button key={genre.id} type="button" onClick={() => void chooseGenre(genre.id)} className={`shrink-0 border px-3 py-2 text-xs transition ${activeGenre === genre.id ? "border-[#45f0d0] bg-[#45f0d0]/10 text-[#45f0d0]" : "border-white/12 text-white/50 hover:border-white/30 hover:text-white"}`}>{genre.name}</button>
          ))}
            </div>

            {error && <p role="alert" className="mt-5 border border-red-400/20 bg-red-400/10 px-4 py-3 text-sm text-red-200">{error}</p>}
            <div className="relative mt-7 h-[560px] overflow-hidden md:h-[680px]">
          {updating && <div className="absolute inset-0 z-10 grid place-items-center bg-black/55"><LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" /></div>}
          {featured.length > 0 && (
            <DomeGallery
              images={featured.map((item) => ({ src: item.poster_path, alt: `${item.title} poster` }))}
              fit={0.62}
              minRadius={420}
              maxRadius={780}
              overlayBlurColor="#000000"
              imageBorderRadius="8px"
              openedImageBorderRadius="8px"
              openedImageWidth="min(420px, 82vw)"
              openedImageHeight="min(560px, 72vh)"
              grayscale={false}
            />
          )}
          {!updating && featured.length === 0 && (
            <div className="grid h-full place-items-center text-white/45">No media matches this selection.</div>
          )}
            </div>
          </div>
        </div>
      </section>

    </main>
  )
}
