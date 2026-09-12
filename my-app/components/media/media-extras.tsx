"use client"

import { ArrowUpRight, Film, Play, UserRound } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useState } from "react"

import type { MediaDetail, MediaType, ProviderOffers } from "@/lib/media-api"

const sectionHeading = "border-b border-white/10 pb-4 text-xs font-semibold uppercase tracking-[0.2em]"
const offerLabels: Record<keyof ProviderOffers, string> = { flatrate: "Stream", free: "Free", ads: "With ads", rent: "Rent", buy: "Buy" }

export function WatchAvailability({ detail, mediaType, tmdbId }: { detail: MediaDetail; mediaType: MediaType; tmdbId: number }) {
  const [region, setRegion] = useState("MA")
  const providers = detail.watch_providers ?? {}
  const countries = [...new Set(["MA", ...Object.keys(providers)])].sort()
  const regionNames = new Intl.DisplayNames(["en"], { type: "region" })
  const offers = providers[region] ?? {}
  const hasOffers = Object.values(offers).some((items) => items.length > 0)

  return (
    <section aria-labelledby="watch-heading" className="mt-8 border-t border-white/10 pt-6">
      <h2 id="watch-heading" className="text-xs font-semibold uppercase tracking-[0.15em]">Where to watch</h2>
      <label htmlFor="watch-region" className="mt-4 block text-xs text-white/55">Country</label>
      <select id="watch-region" value={region} onChange={(event) => setRegion(event.target.value)} className="mt-2 min-h-11 w-full rounded border border-white/20 bg-[#172020] px-3 text-sm focus-visible:outline-2 focus-visible:outline-[#45f0d0]">
        {countries.map((code) => <option key={code} value={code}>{regionNames.of(code) || code}</option>)}
      </select>
      <div aria-live="polite" className="mt-5 space-y-5">
        {hasOffers ? Object.entries(offerLabels).map(([kind, label]) => {
          const items = offers[kind as keyof ProviderOffers] ?? []
          return items.length > 0 && <div key={kind}>
            <h3 className="mb-2 text-xs text-white/55">{label}</h3>
            <ul className="space-y-2">{items.map((provider) => <li key={provider.id} className="flex items-center gap-3 text-sm">
              <span className="relative grid h-8 w-8 shrink-0 place-items-center overflow-hidden rounded bg-white/10">
                <Film size={14} className="text-white/50" />
                {provider.logo_path && <Image src={provider.logo_path} alt="" fill unoptimized sizes="32px" className="object-cover" onError={(event) => { event.currentTarget.style.opacity = "0" }} />}
              </span>{provider.name}
            </li>)}</ul>
          </div>
        }) : <p className="text-sm leading-6 text-white/60">No streaming or rental options are listed for {regionNames.of(region)}. Try another country.</p>}
      </div>
      {hasOffers && <a href={`https://www.themoviedb.org/${mediaType}/${tmdbId}/watch?locale=${region}`} target="_blank" rel="noopener noreferrer" className="mt-4 flex min-h-11 items-center gap-2 text-xs text-[#45f0d0]">View watch options <ArrowUpRight size={14} /><span className="sr-only"> (opens in a new tab)</span></a>}
      <p className="mt-4 text-[11px] leading-5 text-white/50">Availability by <a href="https://www.justwatch.com/" target="_blank" rel="noopener noreferrer" className="underline hover:text-white">JustWatch</a> via TMDB. Availability can change.</p>
    </section>
  )
}

export function MediaExtras({ detail }: { detail: MediaDetail }) {
  const trailer = detail.trailers?.find((video) => /^[A-Za-z0-9_-]{6,64}$/.test(video.key))

  return (
    <div className="space-y-12">
      {!!detail.cast?.length && <section aria-labelledby="cast-heading">
        <h2 id="cast-heading" className={sectionHeading}>The people behind the story</h2>
        <ul className="mt-6 grid grid-cols-3 gap-x-3 gap-y-6 sm:grid-cols-4 lg:grid-cols-6">
          {detail.cast.map((person) => <li key={person.id} className="min-w-0">
            <div className="relative mb-3 grid aspect-[3/4] place-items-center overflow-hidden rounded bg-[#172020]">
              <UserRound className="text-white/25" size={28} />
              {person.profile_path && <Image src={person.profile_path} alt={person.name} fill unoptimized sizes="(min-width: 1024px) 125px, 25vw" className="object-cover" onError={(event) => { event.currentTarget.style.opacity = "0" }} />}
            </div>
            <p className="text-xs font-medium leading-5 text-white/90">{person.name}</p>
            <p className="mt-0.5 text-[11px] leading-4 text-white/50">{person.character}</p>
          </li>)}
        </ul>
      </section>}

      {trailer && <section aria-labelledby="trailer-heading">
        <h2 id="trailer-heading" className={sectionHeading}>A first look</h2>
        <a href={`https://www.youtube.com/watch?v=${encodeURIComponent(trailer.key)}`} target="_blank" rel="noopener noreferrer" className="group relative mt-6 flex aspect-video items-end overflow-hidden rounded-md border border-white/10 bg-[#172020] p-5 sm:p-8">
          {detail.backdrop_path && <Image src={detail.backdrop_path} alt="" fill unoptimized sizes="(min-width: 1024px) 800px, 100vw" className="object-cover opacity-60 transition duration-300 group-hover:opacity-80" />}
          <div className="absolute inset-0 bg-gradient-to-t from-black/90 to-transparent" />
          <span className="absolute inset-0 grid place-items-center"><span className="grid h-14 w-14 place-items-center rounded-full border border-white/40 bg-black/40 text-white transition group-hover:bg-[#45f0d0] group-hover:text-black"><Play size={22} fill="currentColor" /></span></span>
          <span className="relative"><span className="block text-[10px] uppercase tracking-[0.2em] text-[#45f0d0]">{trailer.official ? "Official trailer" : "Trailer"}</span><span className="mt-1 block text-sm font-medium sm:text-lg">{trailer.name}</span><span className="sr-only"> — Watch on YouTube (opens in a new tab)</span></span>
          <ArrowUpRight className="relative ml-auto shrink-0" size={20} />
        </a>
      </section>}

      {!!detail.recommendations?.length && <section aria-labelledby="recommendations-heading">
        <h2 id="recommendations-heading" className={sectionHeading}>Keep exploring</h2>
        <ul className="mt-6 grid grid-cols-2 gap-x-4 gap-y-6 sm:grid-cols-4">
          {detail.recommendations.map((item) => <li key={`${item.media_type}-${item.tmdb_id}`}>
            <Link href={`/media/${item.media_type}/${item.tmdb_id}`} className="group block" aria-label={`View ${item.title} details`}>
              <span className="relative mb-3 grid aspect-[2/3] place-items-center overflow-hidden rounded border border-white/10 bg-[#172020] transition group-hover:border-[#45f0d0]/60"><Film className="text-white/25" />
                {item.poster_path && <Image src={item.poster_path} alt="" fill unoptimized sizes="(min-width: 768px) 200px, 50vw" className="object-cover" onError={(event) => { event.currentTarget.style.opacity = "0" }} />}
              </span>
              <span className="text-sm font-medium text-white/80 group-hover:text-[#45f0d0]">{item.title}</span>
            </Link>
          </li>)}
        </ul>
      </section>}
    </div>
  )
}
