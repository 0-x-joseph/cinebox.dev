"use client";

import { ArrowUpRight, Film, Play, UserRound } from "lucide-react";
import Image from "next/image";
import { useState } from "react";

import { MediaRecommendations } from "./media-recommendations";

import type { MediaDetail, MediaType, ProviderOffers } from "@/lib/media-api";

const sectionHeading =
  "border-b border-white/10 pb-4 text-xs font-semibold uppercase tracking-[0.2em]";
const offerLabels: Record<keyof ProviderOffers, string> = {
  flatrate: "Stream",
  free: "Free",
  ads: "With ads",
  rent: "Rent",
  buy: "Buy",
};

export function WatchAvailability({
  detail,
  mediaType,
  tmdbId,
}: {
  detail: MediaDetail;
  mediaType: MediaType;
  tmdbId: number;
}) {
  const [region, setRegion] = useState("MA");
  const providers = detail.watch_providers ?? {};
  const countries = [...new Set(["MA", ...Object.keys(providers)])].sort();
  const regionNames = new Intl.DisplayNames(["en"], { type: "region" });
  const offers = providers[region] ?? {};
  const hasOffers = Object.values(offers).some((items) => items.length > 0);

  return (
    <section aria-labelledby="watch-heading" className="mt-8 border-t border-white/10 pt-6">
      <h2 id="watch-heading" className="text-xs font-semibold uppercase tracking-[0.15em]">
        Where to watch
      </h2>
      <label htmlFor="watch-region" className="mt-4 block text-xs text-white/55">
        Country
      </label>
      <select
        id="watch-region"
        value={region}
        onChange={(event) => setRegion(event.target.value)}
        className="mt-2 min-h-11 w-full rounded border border-white/20 bg-[#172020] px-3 text-sm focus-visible:outline-2 focus-visible:outline-[#45f0d0]"
      >
        {countries.map((code) => (
          <option key={code} value={code}>
            {regionNames.of(code) || code}
          </option>
        ))}
      </select>
      <div aria-live="polite" className="mt-5 space-y-5">
        {hasOffers ? (
          Object.entries(offerLabels).map(([kind, label]) => {
            const items = offers[kind as keyof ProviderOffers] ?? [];
            return (
              items.length > 0 && (
                <div key={kind}>
                  <h3 className="mb-2 text-xs text-white/55">{label}</h3>
                  <ul className="space-y-2">
                    {items.map((provider) => (
                      <li key={provider.id} className="flex items-center gap-3 text-sm">
                        <span className="relative grid h-8 w-8 shrink-0 place-items-center overflow-hidden rounded bg-white/10">
                          <Film size={14} className="text-white/50" />
                          {provider.logo_path && (
                            <Image
                              src={provider.logo_path}
                              alt=""
                              fill
                              unoptimized
                              sizes="32px"
                              className="object-cover"
                              onError={(event) => {
                                event.currentTarget.style.opacity = "0";
                              }}
                            />
                          )}
                        </span>
                        {provider.name}
                      </li>
                    ))}
                  </ul>
                </div>
              )
            );
          })
        ) : (
          <p className="text-sm leading-6 text-white/60">
            No streaming or rental options are listed for {regionNames.of(region)}. Try another
            country.
          </p>
        )}
      </div>
      {hasOffers && (
        <a
          href={`https://www.themoviedb.org/${mediaType}/${tmdbId}/watch?locale=${region}`}
          target="_blank"
          rel="noopener noreferrer"
          className="mt-4 flex min-h-11 items-center gap-2 text-xs text-[#45f0d0]"
        >
          View watch options <ArrowUpRight size={14} />
          <span className="sr-only"> (opens in a new tab)</span>
        </a>
      )}
      <p className="mt-4 text-[11px] leading-5 text-white/50">
        Availability by{" "}
        <a
          href="https://www.justwatch.com/"
          target="_blank"
          rel="noopener noreferrer"
          className="underline hover:text-white"
        >
          JustWatch
        </a>{" "}
        via TMDB. Availability can change.
      </p>
    </section>
  );
}

export function MediaExtras({ detail }: { detail: MediaDetail }) {
  const [playingTrailer, setPlayingTrailer] = useState<string | null>(null);
  const isVideoKey = (key: string) => /^[A-Za-z0-9_-]{11}$/.test(key);
  const trailer =
    detail.trailers?.find((video) => isVideoKey(video.key)) ??
    (detail.trailer_key && isVideoKey(detail.trailer_key)
      ? { key: detail.trailer_key, name: `${detail.title} trailer`, official: false }
      : undefined);

  return (
    <div className="space-y-12">
      {!!detail.cast?.length && (
        <section aria-labelledby="cast-heading">
          <h2 id="cast-heading" className={sectionHeading}>
            The people behind the story
          </h2>
          <ul className="mt-6 grid grid-cols-3 gap-x-3 gap-y-6 sm:grid-cols-4 lg:grid-cols-6">
            {detail.cast.map((person) => (
              <li key={person.id} className="min-w-0">
                <div className="relative mb-3 grid aspect-[3/4] place-items-center overflow-hidden rounded bg-[#172020]">
                  <UserRound className="text-white/25" size={28} />
                  {person.profile_path && (
                    <Image
                      src={person.profile_path}
                      alt={person.name}
                      fill
                      unoptimized
                      sizes="(min-width: 1024px) 125px, 25vw"
                      className="object-cover"
                      onError={(event) => {
                        event.currentTarget.style.opacity = "0";
                      }}
                    />
                  )}
                </div>
                <p className="text-xs font-medium leading-5 text-white/90">{person.name}</p>
                <p className="mt-0.5 text-[11px] leading-4 text-white/50">{person.character}</p>
              </li>
            ))}
          </ul>
        </section>
      )}

      {trailer && (
        <section aria-labelledby="trailer-heading">
          <h2 id="trailer-heading" className={sectionHeading}>
            A first look
          </h2>
          <div className="mt-6 aspect-video overflow-hidden rounded-md border border-white/10 bg-[#172020]">
            {playingTrailer === trailer.key ? (
              <iframe
                key={trailer.key}
                src={`https://www.youtube-nocookie.com/embed/${trailer.key}?playsinline=1`}
                title={`${detail.title} — ${trailer.name}`}
                className="h-full w-full border-0"
                loading="lazy"
                allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
                referrerPolicy="strict-origin-when-cross-origin"
                allowFullScreen
              />
            ) : (
              <button
                type="button"
                onClick={() => setPlayingTrailer(trailer.key)}
                className="flex h-full w-full flex-col items-center justify-center gap-3 text-[#45f0d0] hover:bg-white/5 focus-visible:outline-2 focus-visible:outline-offset-[-4px] focus-visible:outline-[#45f0d0]"
                aria-label={`Watch ${detail.title} trailer`}
              >
                <Play size={36} aria-hidden="true" />
                <span className="text-sm font-medium">Watch trailer</span>
              </button>
            )}
          </div>
          <p className="mt-4 text-[10px] uppercase tracking-[0.2em] text-[#45f0d0]">
            {trailer.official ? "Official trailer" : "Trailer"}
          </p>
          <p className="mt-1 text-sm font-medium sm:text-lg">{trailer.name}</p>
        </section>
      )}

      <MediaRecommendations
        key={`${detail.media_type}:${detail.tmdb_id}`}
        mediaType={detail.media_type}
        tmdbId={detail.tmdb_id}
      />
    </div>
  );
}
