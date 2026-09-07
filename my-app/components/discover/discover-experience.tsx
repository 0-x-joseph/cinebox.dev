"use client"

import { ArrowLeft, Film, LoaderCircle, Search, Star, Tv, X } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useEffect, useMemo, useState, type FormEvent } from "react"

import { mediaApi, type Genre, type Genres, type MediaDetail, type MediaItem, type MediaType } from "@/lib/media-api"

import { AccordionGallery } from "./accordion-gallery"
import CircularGallery from "./circular-gallery"
import ScrollStack, { ScrollStackItem } from "./scroll-stack"

type Filter = "all" | MediaType

const withPoster = (item: MediaItem): item is MediaItem & { poster_path: string } => Boolean(item.poster_path)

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
  const [detail, setDetail] = useState<MediaDetail | null>(null)
  const [detailLoading, setDetailLoading] = useState(false)

  useEffect(() => {
    let cancelled = false
    Promise.all([mediaApi.trending(), mediaApi.discoverMovies(), mediaApi.discoverTv(), mediaApi.genres()])
      .then(([trendingData, movieData, tvData, genreData]) => {
        if (cancelled) return
        setTrending(trendingData)
        setMovies(movieData.results)
        setTv(tvData.results)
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
    if (results) return results
    if (filter === "movie") return movies
    if (filter === "tv") return tv
    return trending
  }, [filter, movies, results, trending, tv])

  const openDetail = async (item: MediaItem) => {
    setDetailLoading(true)
    setError("")
    try {
      setDetail(item.media_type === "movie" ? await mediaApi.movie(item.tmdb_id) : await mediaApi.tv(item.tmdb_id))
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to load this title.")
    } finally {
      setDetailLoading(false)
    }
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
      const page = filter === "movie" ? await mediaApi.searchMovies(value) : filter === "tv" ? await mediaApi.searchTv(value) : await mediaApi.search(value)
      setResults(page.results)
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
      if (filter === "movie") {
        setResults((await mediaApi.discoverMovies({ with_genres: genreId })).results)
      } else if (filter === "tv") {
        setResults((await mediaApi.discoverTv({ with_genres: genreId })).results)
      } else {
        const [moviePage, tvPage] = await Promise.all([
          mediaApi.discoverMovies({ with_genres: genreId }),
          mediaApi.discoverTv({ with_genres: genreId }),
        ])
        setResults([...moviePage.results, ...tvPage.results])
      }
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Unable to apply this genre.")
    } finally {
      setUpdating(false)
    }
  }

  const circularItems = trending.filter(withPoster).slice(0, 12).map((item) => ({ image: item.poster_path, text: item.title }))
  const featured = currentItems.filter(withPoster).slice(0, 5)
  const stackGroups = [
    { title: results ? "Your results" : "Trending now", eyebrow: results ? `${currentItems.length} matches` : "Across movies and television", icon: Star, items: currentItems.filter(withPoster).slice(0, 6) },
    { title: "New movies", eyebrow: "From movie discovery", icon: Film, items: movies.filter(withPoster).slice(0, 6) },
    { title: "Series to start", eyebrow: "From TV discovery", icon: Tv, items: tv.filter(withPoster).slice(0, 6) },
  ]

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
        <div className="flex flex-wrap items-end justify-between gap-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Selected spotlight</p>
            <h2 className="mt-2 text-3xl font-black md:text-5xl">Open a new world</h2>
          </div>
          <div className="flex border border-white/15 p-1" role="group" aria-label="Media type">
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
        <div className="relative mt-7">
          {updating && <div className="absolute inset-0 z-10 grid place-items-center bg-black/55"><LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" /></div>}
          {featured.length > 0 && (
            <AccordionGallery items={featured.map((item) => ({ image: item.poster_path, label: item.title, alt: `${item.title} poster` }))} onSelect={(index) => void openDetail(featured[index])} />
          )}
        </div>
      </section>

      <section className="border-t border-white/10 bg-[#050607]">
        <div className="mx-auto max-w-[1280px] px-5 pt-20 md:px-8">
          <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Browse deeper</p>
          <h2 className="mt-2 text-3xl font-black md:text-5xl">Movies and series, stacked.</h2>
        </div>
        <ScrollStack useWindowScroll itemDistance={90} itemScale={0.025} itemStackDistance={26} stackPosition="14%" baseScale={0.9} rotationAmount={0.35} blurAmount={0.5}>
          {stackGroups.map(({ title, eyebrow, icon: Icon, items }) => (
            <ScrollStackItem key={title}>
              <div className="flex items-start justify-between gap-5">
                <div><p className="text-xs uppercase tracking-[0.2em] text-white/40">{eyebrow}</p><h3 className="mt-2 text-2xl font-black md:text-3xl">{title}</h3></div>
                <Icon className="h-6 w-6 text-[#45f0d0]" />
              </div>
              <div className="mt-7 grid grid-cols-3 gap-3 md:grid-cols-6">
                {items.map((item) => (
                  <button key={`${item.media_type}-${item.tmdb_id}`} type="button" onClick={() => void openDetail(item)} className="group min-w-0 text-left">
                    <span className="relative block aspect-[2/3] overflow-hidden rounded-md bg-white/5">
                      <Image src={item.poster_path} alt={`${item.title} poster`} fill sizes="(max-width: 768px) 30vw, 14vw" className="object-cover transition duration-500 group-hover:scale-105" />
                    </span>
                    <span className="mt-2 block truncate text-xs font-semibold text-white/70 group-hover:text-[#45f0d0]">{item.title}</span>
                  </button>
                ))}
              </div>
            </ScrollStackItem>
          ))}
        </ScrollStack>
      </section>

      {detailLoading && <div className="fixed inset-0 z-50 grid place-items-center bg-black/75"><LoaderCircle className="h-8 w-8 animate-spin text-[#45f0d0]" /></div>}
      {detail && (
        <div className="fixed inset-0 z-50 overflow-y-auto bg-black/80 p-4 backdrop-blur-lg" role="dialog" aria-modal="true" aria-label={detail.title}>
          <div className="relative mx-auto mt-[8vh] max-w-4xl overflow-hidden rounded-lg border border-white/15 bg-[#0a0c0f]">
            <button type="button" onClick={() => setDetail(null)} title="Close details" aria-label="Close details" className="absolute right-4 top-4 z-20 grid h-10 w-10 place-items-center bg-black/70 text-white transition hover:text-[#45f0d0]"><X className="h-5 w-5" /></button>
            <div className="relative min-h-64 md:min-h-80">
              {detail.backdrop_path && <Image src={detail.backdrop_path} alt="" fill sizes="900px" className="object-cover" />}
              <div className="absolute inset-0 bg-gradient-to-t from-[#0a0c0f] via-[#0a0c0f]/35 to-black/20" />
            </div>
            <div className="relative -mt-20 p-6 md:p-9">
              <p className="text-xs font-semibold uppercase tracking-[0.22em] text-[#45f0d0]">{detail.media_type === "movie" ? "Movie" : "TV series"}</p>
              <h2 className="mt-2 text-3xl font-black md:text-5xl">{detail.title}</h2>
              <div className="mt-4 flex flex-wrap gap-3 text-sm text-white/55"><span>{detail.release_date?.slice(0, 4) || "Release pending"}</span><span className="flex items-center gap-1"><Star className="h-4 w-4 fill-[#45f0d0] text-[#45f0d0]" /> {detail.vote_average.toFixed(1)}</span><span>{detail.genres.join(" · ")}</span></div>
              <p className="mt-6 max-w-3xl leading-7 text-white/68">{detail.overview || "No synopsis is available yet."}</p>
            </div>
          </div>
        </div>
      )}
    </main>
  )
}
