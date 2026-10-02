"use client"

import { useEffect, useState, type CSSProperties } from "react"
import Image from "next/image"
import Link from "next/link"
import { ArrowRight, ChevronLeft, ChevronRight, Film, Sparkles } from "lucide-react"
import { getForYou, type Recommendation } from "@/lib/recommendations-api"
import styles from "./for-you.module.css"

function Cover({ item }: { item: Recommendation }) {
  const [failed, setFailed] = useState(false)
  return item.poster_path && !failed ? <Image src={item.poster_path} alt={`${item.title} poster`} fill sizes="(max-width: 600px) 200px, 260px" unoptimized onError={() => setFailed(true)} /> : <Film size={42} aria-hidden />
}
export function ForYou() {
  const [items, setItems] = useState<Recommendation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [revision, setRevision] = useState(0)
  const [selected, setSelected] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    // Strict Mode replays setup/cleanup in development; start after that replay.
    const start = window.setTimeout(() => { void getForYou(controller.signal).then(data => { if (!controller.signal.aborted) { setItems(data); setSelected(0) } }).catch(() => {
      if (!controller.signal.aborted) setError("Your recommendations couldn’t load. Please try again.")
    }).finally(() => { if (!controller.signal.aborted) setLoading(false) }) }, 0)
    return () => { window.clearTimeout(start); controller.abort() }
  }, [revision])
  useEffect(() => {
    const reset = () => { setItems([]); setLoading(true); setError(""); setRevision(value => value + 1) }
    const storageChanged = (event: StorageEvent) => { if (event.key === "auth-session-event" || event.key === null) reset() }
    window.addEventListener("auth-session-changed", reset)
    window.addEventListener("storage", storageChanged)
    return () => { window.removeEventListener("auth-session-changed", reset); window.removeEventListener("storage", storageChanged) }
  }, [])
  const active = items[selected]
  return <section className={styles.section} aria-labelledby="for-you-heading">
    <header className={styles.heading}><div><p><Sparkles size={13} aria-hidden />YOUR NEXT GREAT WATCH</p><h2 id="for-you-heading">For You<span>.</span></h2></div><span>A little discovery. A story that stays.</span></header>
    {loading ? <div className={styles.loading} role="status"><div className={styles.skeletons} aria-hidden><i /><i /><i /></div><p>Finding your next watch…</p></div> : error ? <div className={styles.state} role="alert"><p>{error}</p><button onClick={() => { setLoading(true); setError(""); setRevision(value => value + 1) }}>Try again <ArrowRight size={15} /></button></div> : !active ? <div className={styles.state}><Film size={32} /><h3>Your next favorite is out there.</h3><p>Explore and rate a few titles to help shape your recommendations.</p><Link href="/discover">Explore titles <ArrowRight size={15} /></Link></div> : <>
      <div className={styles.stage} role="group" aria-roledescription="carousel" aria-label="For You recommendations" onKeyDown={event => { if (event.key === "ArrowRight" || event.key === "ArrowLeft") { event.preventDefault(); setSelected(index => Math.max(0, Math.min(items.length - 1, index + (event.key === "ArrowRight" ? 1 : -1)))) } }}>
        {items.map((item, index) => {
          const offset = index - selected
          if (Math.abs(offset) > 2) return null
          return <button type="button" key={`${item.content_type}:${item.tmdb_id}`} className={styles.poster} style={{ "--offset": offset, "--distance": Math.abs(offset), zIndex: 5 - Math.abs(offset) } as CSSProperties} aria-label={`Select ${item.title}`} aria-pressed={index === selected} onClick={() => setSelected(index)}><Cover item={item} /><span className={styles.overlay}><small>{item.content_type === "tv" ? "TV SERIES" : "FILM"}</small><strong>{item.title}</strong></span></button>
        })}
      </div>
      <div className={styles.details}><div className={styles.controls}><button aria-label="Previous recommendation" disabled={selected === 0} onClick={() => setSelected(selected - 1)}><ChevronLeft size={19} /></button><span aria-live="polite">{String(selected + 1).padStart(2, "0")} <em>/ {String(items.length).padStart(2, "0")}</em></span><button aria-label="Next recommendation" disabled={selected === items.length - 1} onClick={() => setSelected(selected + 1)}><ChevronRight size={19} /></button></div><h3>{active.title}</h3>{active.reason && <p>{active.reason}</p>}<Link className={styles.cta} href={`/media/${active.content_type}/${active.tmdb_id}`}>Explore {active.content_type === "tv" ? "series" : "film"}<ArrowRight size={16} /></Link></div>
    </>}
  </section>
}
