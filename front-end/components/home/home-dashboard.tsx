"use client"

import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { ArrowRight, ChevronLeft, ChevronRight, Film, LoaderCircle, Search, Star, X } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from "react"
import { mediaApi, type MediaItem } from "@/lib/media-api"
import { Card } from "@/components/ui/card"
import { ParallaxComponent } from "@/components/ui/parallax-scrolling"
import { ForYou } from "./for-you"
import styles from "./home-dashboard.module.css"

const href = (item: MediaItem) => `/media/${item.media_type || "movie"}/${item.tmdb_id}`

function Poster({ item }: { item: MediaItem }) {
  return <Link href={href(item)} className="group min-w-0 rounded-lg outline-offset-4 focus-visible:outline-2 focus-visible:outline-[#45f0d0]">
    <div className="relative aspect-[2/3] overflow-hidden rounded-lg border border-white/10 bg-[#141d22] transition duration-300 group-hover:-translate-y-1 group-hover:border-[#45f0d0]/70">
      {item.poster_path ? <Image src={item.poster_path} alt={`${item.title} poster`} fill sizes="(max-width: 640px) 44vw, (max-width: 1024px) 23vw, 15vw" className="object-cover" /> : <Film className="absolute inset-0 m-auto size-9 text-white/25" />}
      {!!item.vote_average && <span className="absolute bottom-2 right-2 flex items-center gap-1 rounded bg-black/80 px-2 py-1 text-xs"><Star className="size-3 fill-[#45f0d0] text-[#45f0d0]" />{item.vote_average.toFixed(1)}<span className="sr-only"> out of 10 on TMDB</span></span>}
    </div>
    <h3 className="mt-3 truncate text-sm font-medium text-white/90 group-hover:text-[#45f0d0]">{item.title}</h3>
    <p className="mt-1 text-xs text-white/45">{item.release_date?.slice(0, 4) || "Date TBA"} <span className="px-1">·</span> {item.media_type === "tv" ? "Series" : "Film"}</p>
  </Link>
}

export function HomeDashboard({ featured, movies, loading, error, retry, profile }: { featured: MediaItem | null; movies: MediaItem[]; loading: boolean; error: string; retry: () => void; profile: ReactNode }) {
  const [query, setQuery] = useState("")
  const [searched, setSearched] = useState("")
  const [results, setResults] = useState<MediaItem[] | null>(null)
  const [searching, setSearching] = useState(false)
  const [searchError, setSearchError] = useState("")
  const [hasMore, setHasMore] = useState(false)
  const [page, setPage] = useState(1)
  const requestId = useRef(0)
  const rail = useRef<HTMLDivElement>(null)
  const [selected, setSelected] = useState<MediaItem | null>(null)
  const titles = [...new Map([...(featured ? [featured] : []), ...movies].map((item) => [`${item.media_type}-${item.tmdb_id}`, item])).values()]
  const active = selected ?? featured ?? movies[0]
  const [detailBackdrop, setDetailBackdrop] = useState<{ key: string; url: string | null } | null>(null)
  const activeKey = active ? `${active.media_type}-${active.tmdb_id}` : ""
  const drag = useRef({ x: 0, scroll: 0, down: false, moved: false })
  useEffect(() => {
    if (!active || active.backdrop_path) return
    let cancelled = false
    const request = active.media_type === "tv" ? mediaApi.tv(active.tmdb_id) : mediaApi.movie(active.tmdb_id)
    request.then((detail) => { if (!cancelled) setDetailBackdrop({ key: activeKey, url: detail.backdrop_path }) }).catch(() => {})
    return () => { cancelled = true }
  }, [active, activeKey])
  const backdrop = active?.backdrop_path || (detailBackdrop?.key === activeKey ? detailBackdrop.url : null)
  const backdropSrc = backdrop?.replace(/(https:\/\/image\.tmdb\.org\/t\/p\/)[^/]+\//, "$1original/")
  function scrollRail(direction: number) {
    rail.current?.scrollBy({ left: direction * rail.current.clientWidth * .7, behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth" })
  }

  function clearSearch() {
    requestId.current++; setQuery(""); setSearched(""); setResults(null); setSearchError(""); setSearching(false); setHasMore(false)
  }
  async function search(event?: FormEvent, nextPage = 1) {
    event?.preventDefault()
    const value = nextPage === 1 ? query.trim() : searched
    if (!value) { clearSearch(); return }
    const id = ++requestId.current
    setSearching(true); setSearchError(""); setSearched(value)
    if (nextPage === 1) { setResults([]); setHasMore(false) }
    try {
      const data = await mediaApi.search(value, { page: nextPage })
      if (id !== requestId.current) return
      setResults((current) => [...new Map([...(nextPage === 1 ? [] : current ?? []), ...data.results].map((item) => [`${item.media_type}-${item.tmdb_id}`, item])).values()])
      setPage(nextPage); setHasMore(nextPage < data.total_pages)
    } catch (caught) {
      if (id === requestId.current) setSearchError(caught instanceof Error ? caught.message : "Search couldn’t load. Please try again.")
    } finally { if (id === requestId.current) setSearching(false) }
  }

  return <main className={`${styles.screen} bg-[#090d0e] text-[#f1f5f4] selection:bg-[#45f0d0] selection:text-black`}>
    <header className="relative z-30 border-b border-white/10 bg-[#0d1315]/80">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center gap-x-8 gap-y-2 px-5 py-3 lg:px-8">
        <Link href="/home" className="text-2xl font-black tracking-tight text-[#45f0d0]">CineBox<span className="text-white">.</span></Link>
        <nav aria-label="Main navigation" className="flex flex-1 items-center gap-5 text-sm"><Link href="/home" aria-current="page" className="hidden text-[#45f0d0] sm:block">Home</Link><Link href="/discover" className="text-white/65 hover:text-white">Discover</Link><Link href="/watchlists" className="text-white/65 hover:text-white">Watchlists</Link><Link href="/chat-user" className="text-white/65 hover:text-white">Messages</Link></nav>
        <form role="search" onSubmit={(event) => void search(event)} className="order-last flex w-full items-center rounded-lg border border-white/15 bg-black/20 focus-within:border-[#45f0d0]/70 lg:order-none lg:w-72">
          <input aria-label="Search movies and TV shows" placeholder="Find a film or series…" value={query} onChange={(event) => setQuery(event.target.value)} className="min-w-0 flex-1 bg-transparent px-3 py-3 text-sm outline-none placeholder:text-white/35" />
          {(query || searched) && <button type="button" aria-label="Clear search" onClick={clearSearch} className="grid size-11 shrink-0 place-items-center text-white/50 hover:text-white"><X className="size-4" /></button>}
          <button type="submit" aria-label="Search" className="grid size-11 shrink-0 place-items-center text-[#45f0d0]"><Search className="size-4" /></button>
        </form>
        {profile}
      </div>
    </header>
    {results === null ? <ParallaxComponent className={styles.cinema} aria-label="Featured titles">
      <div className={styles.backdrop} data-parallax-layer="1">
        {backdropSrc && <Image src={backdropSrc} alt="" fill priority unoptimized sizes="100vw" className="object-cover object-[65%_30%]" />}
      </div>
      <div className={styles.scrim} data-parallax-layer="2" />
      <div className={styles.feature} data-parallax-layer="3">
        {/* <p className={styles.eyebrow}><span /> YOUR NEXT OBSESSION</p> */}
        <div key={active?.title} className={styles.copy}>
          <h1 className={styles.title}>{active?.title || "Every story starts here."}</h1>
          <p className="mt-4 text-sm tracking-wide text-white/75">{active ? `${active.media_type === "tv" ? "TV Series" : "Film"}${active.release_date ? ` · ${active.release_date.slice(0, 4)}` : ""}` : "Films. Series. Stories that stay with you."}</p>
          {!!active?.vote_average && <div className="mt-4 flex items-center gap-3" aria-label={`TMDB rating ${active.vote_average.toFixed(1)} out of 10`}><div aria-hidden="true" className="flex gap-1">{[1, 2, 3, 4, 5].map((star) => <Star key={star} className={`size-4 ${star <= Math.round(active.vote_average! / 2) ? "fill-[#e7bd69] text-[#e7bd69]" : "text-white/30"}`} />)}</div><span className="text-sm text-white/75">{active.vote_average.toFixed(1)} <span className="text-xs text-white/40">/ 10 · TMDB</span></span></div>}
          <p className={styles.overview}>{active?.overview || "Find the film that stays with you. The series you can’t stop talking about. Your next great watch is waiting."}</p>
          <div className="mt-6 flex flex-wrap gap-3"><Link href={active ? href(active) : "/discover"} className={styles.primary}>Explore title<ArrowRight className="size-4" /></Link><Link href="/watchlists" className={styles.secondary}>My watchlists</Link></div>
        </div>
      </div>
      <div className={styles.shelf} data-parallax-layer="4">
        <div className="mb-2 flex items-center justify-between gap-4 px-1"><div><p className={styles.eyebrow}>THE EVENING EDIT</p><h2 className="mt-1 text-sm text-white/65">Pick your next story.</h2></div><div className="flex gap-2"><button aria-label="Previous titles" onClick={() => scrollRail(-1)} className={styles.arrow}><ChevronLeft className="size-4" /></button><button aria-label="Next titles" onClick={() => scrollRail(1)} className={styles.arrow}><ChevronRight className="size-4" /></button></div></div>
        <div ref={rail} className={styles.rail} aria-label="Choose featured title"
          onPointerDown={(event) => { if (event.pointerType !== "mouse") return; drag.current = { x: event.clientX, scroll: event.currentTarget.scrollLeft, down: true, moved: false } }}
          onPointerMove={(event) => { const state = drag.current; if (!state.down) return; const distance = event.clientX - state.x; if (Math.abs(distance) > 5) { state.moved = true; event.currentTarget.setPointerCapture(event.pointerId); event.currentTarget.scrollLeft = state.scroll - distance } }}
          onPointerUp={() => { drag.current.down = false }}
          onPointerCancel={() => { drag.current.down = false }}
          onClickCapture={(event) => { if (drag.current.moved) { event.preventDefault(); event.stopPropagation(); drag.current.moved = false } }}
          onDragStart={(event) => event.preventDefault()}>

          {titles.map((item, index) => {
            const chosen = active?.tmdb_id === item.tmdb_id && active?.media_type === item.media_type
            return <button key={`${item.media_type}-${item.tmdb_id}`} aria-label={`Feature ${item.title}`} aria-pressed={chosen} onClick={() => setSelected(item)} className={styles.film}>
              <Card className={`${styles.poster} rounded-sm p-0 ring-0`}>{item.poster_path ? <Image src={item.poster_path} alt="" fill sizes="(max-width: 640px) 112px, 140px" className="object-cover" /> : <Film className="absolute inset-0 m-auto size-8 text-white/30" />}<span className={styles.number}>{String(index + 1).padStart(2, "0")}</span></Card>
              <span className={styles.caption}>{item.title}</span><span className={styles.selected}>{chosen ? "NOW IN THE SPOTLIGHT" : item.media_type === "tv" ? "TV SERIES" : "FILM"}</span>
            </button>
          })}
        </div>
        {loading && <p role="status" className="flex items-center gap-2 py-5 text-sm text-white/60"><LoaderCircle className="size-4 animate-spin" />Loading films…</p>}
        {error && <FeedbackAlert tone="error" >{error}<button onClick={retry} className="ml-3 min-h-11 text-[#45f0d0]">Try again</button></FeedbackAlert>}
        {!loading && !error && titles.length === 0 && <p className="py-5 text-sm text-white/60">No titles available right now.</p>}
      </div>
    </ParallaxComponent> : <section aria-label="Search results" className="mx-auto min-h-0 w-full max-w-7xl flex-1 overflow-y-auto px-5 py-10 lg:px-8">
      <div className="mb-8 flex items-center justify-between gap-4"><h1 className="break-words text-2xl font-semibold">Results for “{searched}”</h1><button onClick={clearSearch} className="shrink-0 text-sm text-[#45f0d0]">Back to featured</button></div>
      {searchError && <FeedbackAlert tone="error" ><p>{searchError}</p><button onClick={() => void search(undefined, results.length ? page + 1 : 1)} className="min-h-11 text-[#45f0d0]">Try again</button></FeedbackAlert>}
      <div className="grid grid-cols-2 gap-x-4 gap-y-7 sm:grid-cols-4 lg:grid-cols-6">{results.map((item) => <Poster key={`${item.media_type}-${item.tmdb_id}`} item={item} />)}</div>
      {searching && <p role="status" className="flex items-center justify-center gap-3 py-16 text-white/60"><LoaderCircle className="size-5 animate-spin text-[#45f0d0]" />Searching titles…</p>}
      {!searching && !searchError && results.length === 0 && <p role="status" className="py-16 text-center text-white/50">No titles found. Try another title or a different spelling.</p>}
      {hasMore && !searchError && <button disabled={searching} onClick={() => void search(undefined, page + 1)} className="mt-8 min-h-11 w-full border border-white/15 text-sm text-[#45f0d0] disabled:opacity-50">Load more results</button>}
    </section>}

    {results === null && <ForYou />}
  </main>
}
