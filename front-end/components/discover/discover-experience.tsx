"use client"

import { TopRatedTitles } from "@/components/media/community-ratings"
import { FeedbackAlert } from "@/components/ui/feedback-alert"
import { LoaderCircle } from "lucide-react"
import { useRouter } from "next/navigation"
import { useEffect, useMemo, useRef, useState } from "react"
import {
  mediaApi,
  type Genre,
  type Genres,
  type MediaItem,
  type MediaPage,
  type MediaType,
} from "@/lib/media-api"
import CircularGallery from "./circular-gallery"
import { MediaMasonry } from "./media-masonry"
import { StaggeredGenreMenu } from "./staggered-genre-menu"

type Filter = "all" | MediaType

const mediaFilters: { label: string; value: Filter }[] = [
  { label: "All", value: "all" },
  { label: "Movies", value: "movie" },
  { label: "TV", value: "tv" },
]

const mediaKey = (item: MediaItem) =>
  `${item.media_type}-${item.tmdb_id}`

const uniqueMedia = (items: MediaItem[]) =>
  [...new Map(items.map(item => [mediaKey(item), item])).values()]

export function DiscoverExperience({
  initialQuery = "",
}: {
  initialQuery?: string
}) {
  const router = useRouter()

  const [genres, setGenres] = useState<Genres>({
    movies: [],
    tv: [],
  })
  const [results, setResults] = useState<MediaItem[]>([])
  const [filter, setFilter] = useState<Filter>("all")
  const [activeGenre, setActiveGenre] = useState<number | null>(null)
  const [page, setPage] = useState(1)
  const [totalPages, setTotalPages] = useState(1)
  const [hasNext, setHasNext] = useState(false)
  const [totalKnown, setTotalKnown] = useState(true)
  const [loading, setLoading] = useState(true)
  const [updating, setUpdating] = useState(false)
  const [error, setError] = useState("")
  const [revision, setRevision] = useState(0)

  const resultsTop = useRef<HTMLElement>(null)
  const scrollOnLoad = useRef(false)
  const knownTotals = useRef(new Map<string, number>())

  useEffect(() => {
    let active = true

    mediaApi
      .genres()
      .then(value => {
        if (active) setGenres(value)
      })
      .catch(() => {})

    return () => {
      active = false
    }
  }, [])

  useEffect(() => {
    let cancelled = false

    const params: Record<string, string | number> = {
      page,
      ...(activeGenre === null ? {} : { with_genres: activeGenre }),
    }

    async function load(kind: MediaType): Promise<MediaPage> {
      const availableGenres =
        kind === "movie" ? genres.movies : genres.tv

      if (
        activeGenre !== null &&
        availableGenres.length > 0 &&
        !availableGenres.some(genre => genre.id === activeGenre)
      ) {
        return { page, total_pages: 0, results: [] }
      }

      const key = `${initialQuery}:${kind}:${activeGenre}`
      const lastPage = knownTotals.current.get(key)

      if (lastPage !== undefined && page > lastPage) {
        return { page, total_pages: lastPage, results: [] }
      }

      const data = await (
        kind === "movie"
          ? mediaApi.discoverMovies(params)
          : mediaApi.discoverTv(params)
      )

      if (!cancelled && data.totalKnown !== false) {
        knownTotals.current.set(key, data.total_pages)
      }

      return data
    }

    const request = initialQuery
      ? (
          filter === "movie"
            ? mediaApi.searchMovies(initialQuery, { page })
            : filter === "tv"
              ? mediaApi.searchTv(initialQuery, { page })
              : mediaApi.search(initialQuery, { page })
        ).then(data => [data])
      : Promise.all(
          (filter === "all"
            ? (["movie", "tv"] as const)
            : [filter]
          ).map(load)
        )

    request
      .then(async pages => {
        let matches = uniqueMedia(
          pages.flatMap(value => value.results)
        )

        if (initialQuery && activeGenre !== null) {
          // Search does not support genres. Filter this page only.
          const names = new Map(
            matches.map(item => [
              mediaKey(item),
              (
                item.media_type === "movie"
                  ? genres.movies
                  : genres.tv
              ).find(genre => genre.id === activeGenre)?.name,
            ])
          )

          const accepted = new Set<string>()
          let cursor = 0

          await Promise.all(
            Array.from(
              { length: Math.min(4, matches.length) },
              async () => {
                while (cursor < matches.length && !cancelled) {
                  const item = matches[cursor++]
                  const name = names.get(mediaKey(item))

                  if (!name) continue

                  const detail = await (
                    item.media_type === "movie"
                      ? mediaApi.movie(item.tmdb_id)
                      : mediaApi.tv(item.tmdb_id)
                  )

                  if (detail.genres.includes(name)) {
                    accepted.add(mediaKey(item))
                  }
                }
              }
            )
          )

          matches = matches.filter(item =>
            accepted.has(mediaKey(item))
          )
        }

        if (cancelled) return

        const lastPage = Math.max(
          1,
          ...pages.map(value =>
            Math.min(value.total_pages, 500)
          )
        )

        const nextPageAvailable =
          page < lastPage &&
          pages.some(value =>
            value.next !== undefined
              ? value.next !== null
              : page < value.total_pages
          )

        setResults(matches)
        setTotalPages(lastPage)
        setHasNext(nextPageAvailable)
        setTotalKnown(
          pages.every(value => value.totalKnown !== false)
        )
        setError("")

        // Recover if the API's total shrinks while browsing.
        if (page > lastPage) {
          setPage(lastPage)
          setUpdating(true)
        }
      })
      .catch(() => {
        if (cancelled) return

        setResults([])
        setHasNext(false)
        setError(
          "The media service is unavailable. Please try again."
        )
      })
      .finally(() => {
        if (cancelled) return

        setLoading(false)
        setUpdating(false)

        if (scrollOnLoad.current) {
          scrollOnLoad.current = false

          requestAnimationFrame(() => {
            resultsTop.current?.scrollIntoView({
              behavior: "instant",
              block: "start",
            })
          })
        }
      })

    return () => {
      cancelled = true
    }
  }, [initialQuery, filter, activeGenre, page, revision, genres])

  const visibleGenres = useMemo(() => {
    if (filter === "movie") return genres.movies
    if (filter === "tv") return genres.tv

    const unique = new Map<number, Genre>()

    for (const genre of [...genres.movies, ...genres.tv]) {
      unique.set(genre.id, genre)
    }

    return [...unique.values()]
  }, [filter, genres])

  function chooseFilter(next: Filter) {
    if (next === filter) return

    setFilter(next)
    setActiveGenre(null)
    setPage(1)
    setUpdating(true)
    setError("")
  }

  function chooseGenre(id: number) {
    setActiveGenre(activeGenre === id ? null : id)
    setPage(1)
    setUpdating(true)
    setError("")
  }

  function changePage(next: number) {
    if (
      loading ||
      updating ||
      next === page ||
      next < 1 ||
      next > totalPages ||
      (next > page && !hasNext)
    ) {
      return
    }

    scrollOnLoad.current = true
    setPage(next)
    setUpdating(true)
    setError("")
  }

  const posterMedia = results.filter(
    (item): item is MediaItem & { poster_path: string } =>
      Boolean(item.poster_path)
  )

  const circularItems = posterMedia.slice(0, 18).map(item => ({
    image: item.poster_path,
    text: item.title,
    href: `/media/${item.media_type}/${item.tmdb_id}`,
  }))

  const masonryItems = posterMedia.map((item, index) => ({
    id: mediaKey(item),
    href: `/media/${item.media_type}/${item.tmdb_id}`,
    image: item.poster_path,
    alt: `${item.title} poster`,
    height: [1.3, 1.52, 1.4, 1.68, 1.46, 1.58][index % 6],
  }))

  const pageNumbers = Array.from(
    new Set([
      1,
      ...Array.from(
        { length: 5 },
        (_, index) => page - 2 + index
      ).filter(value => value > 0 && value <= totalPages),
      totalPages,
    ])
  ).sort((a, b) => a - b)

  // Keep Previous available if a later page becomes empty after
  // applying a genre filter or removing media without posters.
  const showPagination =
    !loading &&
    !error &&
    totalPages > 1 &&
    (masonryItems.length > 0 || page > 1)

  return (
    <main className="min-h-screen overflow-x-hidden bg-black text-white">
      <StaggeredGenreMenu
        genres={visibleGenres}
        activeGenre={activeGenre}
        disabled={loading || updating}
        onSelect={chooseGenre}
      />

      {!initialQuery && (
        <section className="border-b border-white/10">
          <div className="mx-auto max-w-[1280px] px-5 pt-12 md:px-8 md:pt-16">
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">
              Live from CineBox API
            </p>
            <h1 className="mt-3 text-4xl font-black md:text-6xl">
              Discover what is moving now.
            </h1>
          </div>

          <div className="h-[500px] md:h-[590px]">
            {loading || updating ? (
              <div className="grid h-full place-items-center">
                <LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" />
              </div>
            ) : circularItems.length > 0 ? (
              <CircularGallery
                onSelect={index =>
                  router.push(circularItems[index].href)
                }
                items={circularItems}
                bend={2}
                borderRadius={0.045}
                textColor="#ffffff"
                font="700 30px sans-serif"
                scrollSpeed={2}
                scrollEase={0.06}
              />
            ) : (
              <div className="grid h-full place-items-center text-white/45">
                No media is available right now.
              </div>
            )}
          </div>
        </section>
      )}

      <section
        ref={resultsTop}
        className="mx-auto max-w-[1280px] scroll-mt-32 px-5 pt-16 pb-40 md:px-8 md:py-24"
      >
        <div className="flex flex-wrap items-end justify-between gap-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">
              {initialQuery
                ? "Search results"
                : "Selected spotlight"}
            </p>

            {initialQuery ? (
              <h1 className="mt-2 text-3xl font-black break-words md:text-5xl">
                Results for “{initialQuery}”
              </h1>
            ) : (
              <h2 className="mt-2 text-3xl font-black md:text-5xl">
                Open a new world
              </h2>
            )}
          </div>

          <div
            className="flex border border-white/15 p-1"
            role="group"
            aria-label="Media type"
          >
            {mediaFilters.map(({ label, value }) => (
              <button
                key={value}
                type="button"
                onClick={() => chooseFilter(value)}
                className={`h-9 px-4 text-xs font-semibold uppercase transition ${
                  filter === value
                    ? "bg-[#45f0d0] text-black"
                    : "text-white/55 hover:text-white"
                }`}
              >
                {label}
              </button>
            ))}
          </div>
        </div>

        {initialQuery && (
          <p className="mt-4 text-sm text-white/60">
            Genre filters apply to the current search results page.
            {activeGenre !== null && (
              <button
                className="ml-3 min-h-11 text-[#45f0d0] underline"
                onClick={() => chooseGenre(activeGenre)}
              >
                Clear genre filter
              </button>
            )}
          </p>
        )}

        {error && (
          <FeedbackAlert tone="error">
            {error}
            <button
              className="ml-4 min-h-11 underline"
              onClick={() => {
                setUpdating(true)
                setRevision(value => value + 1)
              }}
            >
              Try again
            </button>
          </FeedbackAlert>
        )}

        <div
          className="relative mt-10 min-h-96"
          aria-busy={loading || updating}
        >
          {(loading || updating) && (
            <div className="absolute inset-0 z-10 grid place-items-center bg-black/55">
              <LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" />
            </div>
          )}

          {masonryItems.length > 0 && (
            <MediaMasonry items={masonryItems} />
          )}

          {!loading &&
            !updating &&
            !error &&
            masonryItems.length === 0 && (
              <div className="grid min-h-96 place-items-center text-white/45">
                No media matches this selection.
              </div>
            )}
        </div>

        {showPagination && (
          <nav
            aria-label="Discover pagination"
            className="mt-12 flex flex-wrap items-center justify-center gap-3"
          >
            <button
              type="button"
              disabled={page === 1 || loading || updating}
              onClick={() => changePage(page - 1)}
              className="min-h-11 rounded border border-white/20 px-4 text-sm disabled:opacity-30"
            >
              Previous
            </button>

            {pageNumbers.map((value, index, values) => (
              <span
                key={value}
                className="flex items-center gap-3"
              >
                {index > 0 &&
                  value - values[index - 1] > 1 && (
                    <span aria-hidden="true">…</span>
                  )}

                <button
                  type="button"
                  aria-label={`Page ${value}`}
                  aria-current={
                    value === page ? "page" : undefined
                  }
                  disabled={
                    loading ||
                    updating ||
                    (value > page && !hasNext)
                  }
                  onClick={() => changePage(value)}
                  className={`min-h-11 min-w-11 rounded border border-white/20 px-3 text-sm disabled:opacity-40 ${
                    value === page
                      ? "bg-[#45f0d0] text-black"
                      : "text-white/70"
                  }`}
                >
                  {value}
                </button>
              </span>
            ))}

            <button
              type="button"
              disabled={
                !hasNext ||
                page >= totalPages ||
                loading ||
                updating
              }
              onClick={() => changePage(page + 1)}
              className="min-h-11 rounded border border-white/20 px-4 text-sm disabled:opacity-30"
            >
              Next
            </button>

            <p
              role="status"
              className="w-full text-center text-xs text-white/50"
            >
              Page {page}
              {totalKnown ? ` of ${totalPages}` : ""}
            </p>
          </nav>
        )}
      </section>

      {!initialQuery && <TopRatedTitles />}
    </main>
  )
}