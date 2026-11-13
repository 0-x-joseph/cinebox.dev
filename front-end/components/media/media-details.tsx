"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { ArrowUpRight, Film, Star } from "lucide-react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { useEffect, useLayoutEffect, useState } from "react";

import { CommunityRating } from "./community-rating";
import { PersonalRating } from "./personal-rating";
import { MediaCollections } from "@/components/watchlist/media-collections";
import { MediaActions } from "@/components/watchlist/media-actions";
import { MediaExtras, WatchAvailability } from "./media-extras";
import { MediaDiscussion } from "./media-discussion";

import { mediaApi, type MediaDetail, type MediaType } from "@/lib/media-api";

export function MediaDetails({ mediaType, tmdbId }: { mediaType: MediaType; tmdbId: number }) {
  // Next may retain the old position when the new page is already in view.
  useLayoutEffect(() => {
    window.scrollTo({ top: 0, left: 0, behavior: "instant" });
    const frame = requestAnimationFrame(() =>
      window.scrollTo({ top: 0, left: 0, behavior: "instant" }),
    );
    return () => cancelAnimationFrame(frame);
  }, [mediaType, tmdbId]);

  const [detail, setDetail] = useState<MediaDetail | null>(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    const request =
      mediaType === "movie"
        ? mediaApi.movie(tmdbId, { view: true })
        : mediaApi.tv(tmdbId, { view: true });
    request
      .then((data) => {
        if (!cancelled) {
          setDetail(data);
          setError("");
        }
      })
      .catch(() => {
        if (!cancelled) {
          setError("We couldn’t load this title right now. Please try again in a moment.");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [mediaType, tmdbId, attempt]);

  const label = mediaType === "movie" ? "Film" : "Series";

  return (
    <main className="min-h-screen bg-[#090d0e] text-[#f1f5f4] selection:bg-[#45f0d0] selection:text-black">
      {error ? (
        <FeedbackAlert
          tone="error"
          className="mx-auto my-16 max-w-xl"
          title={<h1>This title couldn’t load.</h1>}
        >
          <p className="mt-4 text-white/65">{error}</p>
          <button
            onClick={() => {
              setError("");
              setAttempt((value) => value + 1);
            }}
            className="mt-8 min-h-11 rounded border border-[#45f0d0]/40 px-6 text-sm font-semibold text-[#45f0d0] hover:bg-[#45f0d0]/10"
          >
            Try again
          </button>
        </FeedbackAlert>
      ) : !detail ? (
        <section
          role="status"
          aria-label="Loading title details"
          className="mx-auto max-w-6xl px-5 py-16 motion-safe:animate-pulse md:px-8"
        >
          <div className="h-64 rounded bg-white/5 md:h-96" />
          <div className="mt-8 h-10 w-2/3 rounded bg-white/10" />
          <div className="mt-5 h-24 rounded bg-white/5" />
          <span className="sr-only">Loading title details…</span>
        </section>
      ) : (
        <>
          <div className="relative h-64 overflow-hidden bg-[#142522] sm:h-80 md:h-[460px]">
            {detail.backdrop_path && (
              <Image
                src={detail.backdrop_path}
                alt=""
                fill
                loading="eager"
                unoptimized
                sizes="100vw"
                className="object-cover object-[center_35%]"
                onError={(event) => {
                  event.currentTarget.style.opacity = "0";
                }}
              />
            )}
            <div className="absolute inset-0 bg-gradient-to-t from-[#090d0e] via-[#090d0e]/20 to-[#090d0e]/10" />
            <div className="absolute inset-0 bg-gradient-to-r from-[#090d0e]/50 via-transparent to-[#090d0e]/30" />
          </div>

          <article className="relative mx-auto -mt-20 max-w-6xl px-5 pb-20 md:-mt-32 md:px-8">
            <div className="grid grid-cols-[100px_minmax(0,1fr)] items-end gap-5 sm:grid-cols-[160px_minmax(0,1fr)] md:grid-cols-[220px_minmax(0,1fr)] md:gap-10">
              <div className="relative aspect-[2/3] overflow-hidden rounded-md border border-white/15 bg-[#172020] shadow-2xl">
                <div className="absolute inset-0 grid place-items-center">
                  <Film size={32} className="text-white/30" />
                  <span className="sr-only">{detail.title} poster</span>
                </div>
                {detail.poster_path && (
                  <Image
                    src={detail.poster_path}
                    alt={`${detail.title} poster`}
                    fill
                    loading="eager"
                    unoptimized
                    sizes="(min-width: 768px) 220px, (min-width: 640px) 160px, 100px"
                    className="object-cover"
                    onError={(event) => {
                      event.currentTarget.style.opacity = "0";
                    }}
                  />
                )}
              </div>
              <div className="min-w-0 pb-1 md:pb-5">
                <p className="mb-3 text-[10px] font-semibold uppercase tracking-[0.24em] text-[#45f0d0] sm:text-xs">
                  CineBox / {label}
                </p>
                <h1 className="break-words text-3xl font-bold leading-[1.08] tracking-tight sm:text-5xl md:text-6xl">
                  {detail.title}
                </h1>
                <div className="mt-4 flex flex-wrap items-center gap-x-3 gap-y-2 text-sm text-white/65">
                  {detail.release_date && <span>{detail.release_date.slice(0, 4)}</span>}
                  <span>{label}</span>
                  {!!detail.runtime && <span>{detail.runtime} min</span>}
                  {detail.adult && (
                    <span className="rounded border border-white/20 px-1.5 text-xs">18+</span>
                  )}
                </div>
                {!!detail.directors?.length && (
                  <p className="mt-3 text-sm text-white/60">
                    Directed by <span className="text-white/90">{detail.directors.join(", ")}</span>
                  </p>
                )}
                {!!detail.creators?.length && (
                  <p className="mt-3 text-sm text-white/60">
                    Created by <span className="text-white/90">{detail.creators.join(", ")}</span>
                  </p>
                )}
              </div>
            </div>
            <MediaActions key={`${mediaType}:${tmdbId}`} media={detail} />
            {detail.extras_available === false && (
              <FeedbackAlert tone="info" className="mt-6">
                Additional details are temporarily unavailable.{" "}
                <button
                  className="min-h-11 text-[#45f0d0] underline"
                  onClick={() => setAttempt((value) => value + 1)}
                >
                  Retry extra details
                </button>
              </FeedbackAlert>
            )}

            <div className="mt-10 grid gap-10 md:grid-cols-[220px_minmax(0,1fr)]">
              <aside
                aria-label="Rating and release information"
                className="order-2 md:order-1 md:row-span-2"
              >
                <div className="border-y border-white/10 py-5">
                  <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-white/55">
                    TMDB rating
                  </p>
                  <div className="mt-3 flex items-center gap-3">
                    <Star className="fill-[#45f0d0] text-[#45f0d0]" size={20} />
                    <p className="text-3xl font-semibold tabular-nums">
                      {detail.vote_average > 0 ? detail.vote_average.toFixed(1) : "—"}
                      <span className="ml-1 text-sm font-normal text-white/50">/ 10</span>
                    </p>
                  </div>
                  {!(detail.vote_average > 0) && (
                    <p className="mt-2 text-xs text-white/60">Not yet rated</p>
                  )}
                </div>
                <CommunityRating key={String(detail.id)} mediaId={detail.id} />
                <PersonalRating key={`${mediaType}:${tmdbId}`} media={detail} />
                <dl className="space-y-4 py-5 text-sm">
                  <div>
                    <dt className="text-white/50">
                      {mediaType === "movie" ? "Release date" : "First aired"}
                    </dt>
                    <dd className="mt-1">{detail.release_date || "Not announced"}</dd>
                  </div>
                  <div>
                    <dt className="text-white/50">Format</dt>
                    <dd className="mt-1">{mediaType === "movie" ? "Movie" : "TV series"}</dd>
                  </div>
                  {!!detail.languages?.length && (
                    <div>
                      <dt className="text-white/50">Languages</dt>
                      <dd className="mt-1">{detail.languages.join(", ")}</dd>
                    </div>
                  )}
                  {!!detail.studios?.length && (
                    <div>
                      <dt className="text-white/50">Studios</dt>
                      <dd className="mt-1 leading-6">{detail.studios.join(", ")}</dd>
                    </div>
                  )}
                </dl>
                <a
                  href={`https://www.themoviedb.org/${mediaType}/${tmdbId}`}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex min-h-11 items-center justify-between border-t border-white/10 py-3 text-xs text-white/65 hover:text-[#45f0d0]"
                >
                  More on TMDB <ArrowUpRight size={15} />
                  <span className="sr-only"> (opens in a new tab)</span>
                </a>
                {detail.extras_available && (
                  <WatchAvailability detail={detail} mediaType={mediaType} tmdbId={tmdbId} />
                )}
              </aside>

              <section aria-labelledby="synopsis-heading" className="order-1 min-w-0 md:order-2">
                <div className="flex items-center gap-3 border-b border-white/10 pb-4">
                  <span className="h-1.5 w-1.5 rounded-full bg-[#45f0d0]" />
                  <h2
                    id="synopsis-heading"
                    className="text-xs font-semibold uppercase tracking-[0.2em]"
                  >
                    The story
                  </h2>
                </div>
                {detail.tagline && (
                  <p className="mt-6 text-xl font-medium italic text-white/90">{detail.tagline}</p>
                )}
                <p className="mt-6 max-w-2xl whitespace-pre-line text-base leading-8 text-white/75 md:text-lg">
                  {detail.overview || "A synopsis isn’t available for this title yet."}
                </p>
                {detail.genres.length > 0 && (
                  <ul aria-label="Genres" className="mt-8 flex flex-wrap gap-2">
                    {detail.genres.map((genre) => (
                      <li
                        key={genre}
                        className="rounded border border-white/15 bg-white/[0.03] px-3 py-1.5 text-xs text-white/70"
                      >
                        {genre}
                      </li>
                    ))}
                  </ul>
                )}
              </section>
              <div className="order-3 min-w-0 md:col-start-2">
                <MediaExtras detail={detail} />
                <Link
                  href="/discover"
                  className="mt-12 inline-flex min-h-11 items-center gap-3 text-sm font-medium text-[#45f0d0]"
                >
                  Find your next favorite <ArrowUpRight size={16} />
                </Link>
              </div>
            </div>
            <MediaCollections key={`collections:${mediaType}:${tmdbId}`} media={detail} />
            <MediaDiscussion key={`discussion:${mediaType}:${tmdbId}`} media={detail} />
          </article>
        </>
      )}
    </main>
  );
}
