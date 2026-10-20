"use client"

import { useEffect, useRef, useState } from "react"
import Image from "next/image"
import Link from "next/link"
import { ArrowLeft, ArrowRight, Film, LoaderCircle, Plus, RefreshCw, Star } from "lucide-react"
import { getForYouFeed, type ForYouFeed, type Recommendation } from "@/lib/recommendations-api"
import { mediaApi, type MediaDetail, type MediaId } from "@/lib/media-api"
import { resolveMediaId } from "@/lib/watchlist-api"
import { SaveDialog } from "@/components/watchlist/save-dialog"
import { FeedbackAlert } from "@/components/ui/feedback-alert"
import styles from "./for-you-experience.module.css"

function Artwork({ src, hero = false }: { src: string | null; hero?: boolean }) {
  const [failed, setFailed] = useState(false)
  return src && !failed ? <Image src={src} alt="" fill unoptimized sizes={hero ? "100vw" : "(max-width: 600px) 44vw, (max-width: 1000px) 25vw, 15vw"} priority={hero} onError={() => setFailed(true)} /> : <div className={styles.fallback}><Film size={48} aria-hidden="true" /></div>
}

function WatchlistButton({ item, detail, compact = false }: { item: Recommendation; detail?: MediaDetail | null; compact?: boolean }) {
  const [pending, setPending] = useState(false)
  const [error, setError] = useState("")
  const [mediaId, setMediaId] = useState<MediaId | null>(null)
  const locked = useRef(false)
  async function open() {
    if (locked.current) return
    locked.current = true
    setPending(true)
    setError("")
    try {
      const id = await resolveMediaId({ ...item, ...detail, media_type: item.content_type })
      setMediaId(id)
    } catch {
      setError("This title couldn’t be opened in your watchlists. Please try again.")
    } finally { locked.current = false; setPending(false) }
  }
  return <div className={compact ? styles.cardSave : styles.saveAction}>
    <button className={compact ? styles.saveIcon : styles.secondary} aria-label={`Manage watchlists for ${item.title}`} aria-haspopup="dialog" disabled={pending} onClick={() => void open()}>
      {pending ? <LoaderCircle size={18} className={styles.spin} aria-hidden="true" /> : <Plus size={18} aria-hidden="true" />}
      {!compact && <span>{pending ? "Opening…" : "Watchlist"}</span>}
    </button>
    {error && <div className={styles.saveError}><FeedbackAlert tone="error">{error}<button onClick={() => void open()} disabled={pending}>Try again</button></FeedbackAlert></div>}
    {mediaId !== null && <SaveDialog mediaId={mediaId} title={item.title} onClose={() => setMediaId(null)} />}
  </div>
}

function RecommendationCard({ item }: { item: Recommendation }) {
  const ref = useRef<HTMLElement>(null)
  const [detail, setDetail] = useState<MediaDetail | null>(null)
  useEffect(() => {
    let cancelled = false
    const observer = new IntersectionObserver(entries => {
      if (!entries.some(entry => entry.isIntersecting)) return
      observer.disconnect()
      void (item.content_type === "tv" ? mediaApi.tv(item.tmdb_id) : mediaApi.movie(item.tmdb_id))
        .then(data => { if (!cancelled) setDetail(data) }).catch(() => { /* Optional metadata must not hide a recommendation. */ })
    }, { rootMargin: "100px" })
    if (ref.current) observer.observe(ref.current)
    return () => { cancelled = true; observer.disconnect() }
  }, [item.content_type, item.tmdb_id])
  return <article ref={ref} className={styles.card}>
    <Link href={`/media/${item.content_type}/${item.tmdb_id}`} className={styles.cover} aria-label={`View details for ${item.title}`}><Artwork src={item.poster_path} /></Link>
    <div className={styles.cardBody}>
      <div className={styles.cardHeading}><Link href={`/media/${item.content_type}/${item.tmdb_id}`} className={styles.cardTitle} title={item.title}><h3>{item.title}</h3></Link><WatchlistButton item={item} detail={detail} compact /></div>
      <div className={styles.cardMeta}>{detail?.release_date && <span>{detail.release_date.slice(0, 4)} · </span>}<span>{item.content_type === "tv" ? "TV series" : "Movie"}</span></div>
      <div className={styles.ratingSlot}>{!!detail?.vote_average && <span className={styles.rating}>TMDB <Star size={12} aria-hidden="true" /> <strong>{detail.vote_average.toFixed(1)}</strong> / 10</span>}</div>
      <div className={styles.genres}>{detail?.genres?.slice(0, 2).map(genre => <span key={genre}>{genre}</span>)}</div>
      <p className={styles.cardReason}>{item.reason?.trim() || "No recommendation reason provided."}</p>
    </div>
  </article>
}

const PAGE_SIZE = 8
const sources = [["all", "All sources"], ["similarity", "Similar titles"], ["popularity", "Discovery"], ["cast", "Cast matches"], ["cover", "Visual matches"]] as const

export function ForYouExperience() {
  const [feed, setFeed] = useState<ForYouFeed | null>(null)
  const [offset, setOffset] = useState(0)
  const [requestedOffset, setRequestedOffset] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [revision, setRevision] = useState(0)
  const [format, setFormat] = useState<"all" | "movie" | "tv">("all")
  const [sourceFilter, setSourceFilter] = useState<string>("all")
  const [detail, setDetail] = useState<{ key: string; data: MediaDetail } | null>(null)
  const items = (feed?.results ?? []).filter(item => (format === "all" || item.content_type === format) && (sourceFilter === "all" || item.match_type === sourceFilter))
  const active = feed?.results[0]
  const activeKey = active ? `${active.content_type}:${active.tmdb_id}` : ""
  const info = detail?.key === activeKey ? detail.data : null

  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(() => {
      void getForYouFeed(controller.signal, PAGE_SIZE, requestedOffset).then(result => {
        if (controller.signal.aborted) return
        setFeed(result); setOffset(requestedOffset); setError(""); setLoading(false)
      }).catch(cause => {
        if (!controller.signal.aborted) { setError(cause instanceof Error ? cause.message : "Your picks couldn’t load."); setLoading(false) }
      })
    }, 0)
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [requestedOffset, revision])

  useEffect(() => {
    const reset = () => { setFeed(null); setDetail(null); setOffset(0); setRequestedOffset(0); setError(""); setLoading(true); setRevision(value => value + 1) }
    const storage = (event: StorageEvent) => { if (event.key === "auth-session-event" || event.key === null) reset() }
    window.addEventListener("auth-session-changed", reset)
    window.addEventListener("storage", storage)
    return () => { window.removeEventListener("auth-session-changed", reset); window.removeEventListener("storage", storage) }
  }, [])

  useEffect(() => {
    if (!activeKey) return
    let cancelled = false
    const [type, id] = activeKey.split(":")
    void (type === "tv" ? mediaApi.tv(Number(id)) : mediaApi.movie(Number(id))).then(data => {
      if (!cancelled) setDetail({ key: activeKey, data })
    }).catch(() => { /* Picks remain usable without optional metadata. */ })
    return () => { cancelled = true }
  }, [activeKey, revision])

  function goTo(next: number) { setLoading(true); setError(""); setRequestedOffset(next); setRevision(value => value + 1) }
  const range = feed?.results.length ? `Showing ${offset + 1}–${offset + feed.results.length}` : "No picks on this page"
  const filtered = format !== "all" || sourceFilter !== "all"

  return <main className={styles.page}><div className={styles.container}>
    <nav className={styles.breadcrumb} aria-label="Breadcrumb"><Link href="/home">Home</Link><span>/</span><span aria-current="page">For You</span></nav>
    <header className={styles.intro}><div><h1>For You</h1><p>Your taste. Your next great watch.</p></div><Link className={styles.secondary} href="/profile/analytics">Your taste profile <ArrowRight size={16} /></Link></header>
    {!feed && loading ? <section className={styles.loading} role="status" aria-label="Finding your recommendations"><div className={styles.heroSkeleton} /><div className={styles.skeletonGrid}>{Array.from({ length: 8 }, (_, index) => <div key={index} />)}</div><p>Finding your next great watch…</p></section> : !feed && error ? <section className={styles.state} role="alert"><h2>Your picks couldn’t load.</h2><p>{error}</p><button className={styles.primary} onClick={() => goTo(requestedOffset)}>Try again</button></section> : <>
      {active && <section className={styles.hero} aria-label="Featured recommendation">
        <div className={styles.heroImage}><Artwork key={info?.backdrop_path || active.poster_path || activeKey} src={info?.backdrop_path || active.poster_path} hero /></div><div className={styles.heroShade} />
        <div className={styles.heroPoster}><Artwork key={activeKey} src={active.poster_path} /></div>
        <div className={styles.heroContent}><span className={styles.eyebrow}>YOUR SPOTLIGHT</span><h2>{active.title}</h2>
          <div className={styles.metadata}>{info?.release_date && <span>{info.release_date.slice(0, 4)}</span>}<span>{active.content_type === "tv" ? "TV series" : "Movie"}</span>{!!info?.runtime && info.runtime > 0 && <span>{Math.floor(info.runtime / 60) > 0 ? `${Math.floor(info.runtime / 60)}h ` : ""}{info.runtime % 60 ? `${info.runtime % 60}m` : ""}</span>}{!!info?.vote_average && <span className={styles.rating}>TMDB <Star size={13} aria-hidden="true" /> <strong>{info.vote_average.toFixed(1)}</strong> / 10</span>}</div>
          <div className={styles.genres}>{info?.genres?.map(genre => <span key={genre}>{genre}</span>)}</div>
          {info?.overview && <p className={styles.synopsis}>{info.overview}</p>}
          {active.reason?.trim() && <div className={styles.heroReason}><span className={styles.eyebrow}>WHY THIS PICK</span><p>{active.reason}</p></div>}
          <div className={styles.heroActions}><Link className={styles.primary} href={`/media/${active.content_type}/${active.tmdb_id}`}>View details <ArrowRight size={16} /></Link><WatchlistButton key={activeKey} item={active} detail={info} /></div>
        </div>
      </section>}
      <section className={styles.collection} aria-labelledby="recommendations-heading" aria-busy={loading}>
        <header className={styles.collectionHeading}><h2 id="recommendations-heading">Explore your recommendations</h2><p>Every pick has a place. See the reason behind yours.</p></header>
        <div className={styles.toolbar}>
          <div className={styles.filters} role="group" aria-label="Filter by source"><span>Source</span>{sources.filter(([value]) => ["all", "similarity", "popularity"].includes(value) || sourceFilter === value || feed?.results.some(item => item.match_type === value)).map(([value, label]) => <button key={value} aria-pressed={sourceFilter === value} onClick={() => setSourceFilter(value)}>{label}</button>)}</div>
          <label className={styles.format}>Format<select aria-label="Format" value={format} onChange={event => setFormat(event.target.value as typeof format)}><option value="all">All picks</option><option value="movie">Movies</option><option value="tv">TV series</option></select></label>
          <span className={styles.count} role="status">{loading ? "Loading picks…" : filtered ? `${items.length} of ${feed?.results.length ?? 0} picks on this page` : range}</span>
        </div>
        {error && <FeedbackAlert tone="error">{error}<button disabled={loading} onClick={() => goTo(requestedOffset)}>Try again</button></FeedbackAlert>}
        {items.length ? <div className={styles.grid}>{items.map(item => <RecommendationCard key={`${item.content_type}:${item.tmdb_id}`} item={item} />)}</div> : <div className={styles.state}><Film size={30} /><h3>{filtered ? "No picks match these filters on this page." : "Your next discovery is still out there."}</h3>{filtered ? <button className={styles.secondary} onClick={() => { setFormat("all"); setSourceFilter("all") }}>Clear filters</button> : <Link className={styles.secondary} href="/discover">Discover titles <ArrowRight size={16} /></Link>}</div>}
        <p className={styles.filterNote}>Source and format filters apply to this page. Sources are shown only when provided by the recommendation service.</p>
      </section>
      <footer className={styles.footer}><Link href="/profile/analytics">Refine your taste profile <ArrowRight size={15} /></Link><nav className={styles.pagination} aria-label="Recommendation pages"><button className={styles.secondary} disabled={loading || offset === 0} onClick={() => goTo(Math.max(0, offset - PAGE_SIZE))}><ArrowLeft size={16} /> Previous</button><span>{range}</span><button className={styles.primary} disabled={loading || !feed?.hasMore} onClick={() => goTo(feed?.nextOffset ?? offset + PAGE_SIZE)}>Next picks <ArrowRight size={16} /></button></nav><button className={styles.refresh} disabled={loading} onClick={() => goTo(offset)}><RefreshCw size={14} /> Refresh</button></footer>
    </>}
  </div></main>
}
