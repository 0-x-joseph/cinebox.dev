"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { ArrowRight, ChevronLeft, ChevronRight, Film, LoaderCircle, Star } from "lucide-react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { useEffect, useRef, useState } from "react";
import { mediaApi, type MediaItem } from "@/lib/media-api";
import { Card } from "@/components/ui/card";
import { ParallaxComponent } from "@/components/ui/parallax-scrolling";
import { ForYou } from "./for-you";
import { DiscoverySections } from "./discovery-sections";
import styles from "./home-dashboard.module.css";

const href = (item: MediaItem) => `/media/${item.media_type || "movie"}/${item.tmdb_id}`;

export function HomeDashboard({
  featured,
  movies,
  loading,
  error,
  retry,
}: {
  featured: MediaItem | null;
  movies: MediaItem[];
  loading: boolean;
  error: string;
  retry: () => void;
}) {
  const rail = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState<MediaItem | null>(null);
  const titles = [
    ...new Map(
      [...(featured ? [featured] : []), ...movies].map((item) => [
        `${item.media_type}-${item.tmdb_id}`,
        item,
      ]),
    ).values(),
  ];
  const active = selected ?? featured ?? movies[0];
  const [detailBackdrop, setDetailBackdrop] = useState<{ key: string; url: string | null } | null>(
    null,
  );
  const activeKey = active ? `${active.media_type}-${active.tmdb_id}` : "";
  const drag = useRef({ x: 0, scroll: 0, down: false, moved: false });
  useEffect(() => {
    if (!active || active.backdrop_path) return;
    let cancelled = false;
    const request =
      active.media_type === "tv" ? mediaApi.tv(active.tmdb_id) : mediaApi.movie(active.tmdb_id);
    request
      .then((detail) => {
        if (!cancelled) setDetailBackdrop({ key: activeKey, url: detail.backdrop_path });
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, [active, activeKey]);
  const backdrop =
    active?.backdrop_path || (detailBackdrop?.key === activeKey ? detailBackdrop.url : null);
  const backdropSrc = backdrop?.replace(
    /(https:\/\/image\.tmdb\.org\/t\/p\/)[^/]+\//,
    "$1original/",
  );
  function scrollRail(direction: number) {
    rail.current?.scrollBy({
      left: direction * rail.current.clientWidth * 0.7,
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches
        ? "instant"
        : "smooth",
    });
  }

  return (
    <main
      className={`${styles.screen} bg-[#090d0e] text-[#f1f5f4] selection:bg-[#45f0d0] selection:text-black`}
    >
      <ParallaxComponent className={styles.cinema} aria-label="Featured titles">
        <div className={styles.backdrop} data-parallax-layer="1">
          {backdropSrc && (
            <Image
              src={backdropSrc}
              alt=""
              fill
              loading="eager"
              unoptimized
              sizes="100vw"
              className="object-cover object-[65%_30%]"
            />
          )}
        </div>
        <div className={styles.scrim} data-parallax-layer="2" />
        <div className={styles.feature} data-parallax-layer="3">
          {/* <p className={styles.eyebrow}><span /> YOUR NEXT OBSESSION</p> */}
          <div key={active?.title} className={styles.copy}>
            <h1 className={styles.title}>{active?.title || "Every story starts here."}</h1>
            <p className="mt-4 text-sm tracking-wide text-white/75">
              {active
                ? `${active.media_type === "tv" ? "TV Series" : "Film"}${active.release_date ? ` · ${active.release_date.slice(0, 4)}` : ""}`
                : "Films. Series. Stories that stay with you."}
            </p>
            {!!active?.vote_average && (
              <div
                className="mt-4 flex items-center gap-3"
                aria-label={`TMDB rating ${active.vote_average.toFixed(1)} out of 10`}
              >
                <div aria-hidden="true" className="flex gap-1">
                  {[1, 2, 3, 4, 5].map((star) => (
                    <Star
                      key={star}
                      className={`size-4 ${star <= Math.round(active.vote_average! / 2) ? "fill-[#e7bd69] text-[#e7bd69]" : "text-white/30"}`}
                    />
                  ))}
                </div>
                <span className="text-sm text-white/75">
                  {active.vote_average.toFixed(1)}{" "}
                  <span className="text-xs text-white/40">/ 10 · TMDB</span>
                </span>
              </div>
            )}
            <p className={styles.overview}>
              {active?.overview ||
                "Find the film that stays with you. The series you can’t stop talking about. Your next great watch is waiting."}
            </p>
            <div className="mt-6 flex flex-wrap gap-3">
              <Link href={active ? href(active) : "/discover"} className={styles.primary}>
                Explore title
                <ArrowRight className="size-4" />
              </Link>
              <Link href="/watchlists" className={styles.secondary}>
                My watchlists
              </Link>
            </div>
          </div>
        </div>
        <div className={styles.shelf} data-parallax-layer="4">
          <div className="mb-2 flex items-center justify-between gap-4 px-1">
            <div>
              <p className={styles.eyebrow}>THE EVENING EDIT</p>
              <h2 className="mt-1 text-sm text-white/65">Pick your next story.</h2>
            </div>
            <div className="flex gap-2">
              <button
                aria-label="Previous titles"
                onClick={() => scrollRail(-1)}
                className={styles.arrow}
              >
                <ChevronLeft className="size-4" />
              </button>
              <button
                aria-label="Next titles"
                onClick={() => scrollRail(1)}
                className={styles.arrow}
              >
                <ChevronRight className="size-4" />
              </button>
            </div>
          </div>
          <div
            ref={rail}
            className={styles.rail}
            aria-label="Choose featured title"
            onPointerDown={(event) => {
              if (event.pointerType !== "mouse") return;
              drag.current = {
                x: event.clientX,
                scroll: event.currentTarget.scrollLeft,
                down: true,
                moved: false,
              };
            }}
            onPointerMove={(event) => {
              const state = drag.current;
              if (!state.down) return;
              const distance = event.clientX - state.x;
              if (Math.abs(distance) > 5) {
                state.moved = true;
                event.currentTarget.setPointerCapture(event.pointerId);
                event.currentTarget.scrollLeft = state.scroll - distance;
              }
            }}
            onPointerUp={() => {
              drag.current.down = false;
            }}
            onPointerCancel={() => {
              drag.current.down = false;
            }}
            onClickCapture={(event) => {
              if (drag.current.moved) {
                event.preventDefault();
                event.stopPropagation();
                drag.current.moved = false;
              }
            }}
            onDragStart={(event) => event.preventDefault()}
          >
            {titles.map((item, index) => {
              const chosen =
                active?.tmdb_id === item.tmdb_id && active?.media_type === item.media_type;
              return (
                <button
                  key={`${item.media_type}-${item.tmdb_id}`}
                  aria-label={`Feature ${item.title}`}
                  aria-pressed={chosen}
                  onClick={() => setSelected(item)}
                  className={styles.film}
                >
                  <Card className={`${styles.poster} rounded-sm p-0 ring-0`}>
                    {item.poster_path ? (
                      <Image
                        src={item.poster_path}
                        alt=""
                        fill
                        loading={index < 6 ? "eager" : "lazy"}
                        sizes="(max-width: 640px) 112px, 140px"
                        className="object-cover"
                      />
                    ) : (
                      <Film className="absolute inset-0 m-auto size-8 text-white/30" />
                    )}
                    <span className={styles.number}>{String(index + 1).padStart(2, "0")}</span>
                  </Card>
                  <span className={styles.caption}>{item.title}</span>
                  <span className={styles.selected}>
                    {chosen
                      ? "NOW IN THE SPOTLIGHT"
                      : item.media_type === "tv"
                        ? "TV SERIES"
                        : "FILM"}
                  </span>
                </button>
              );
            })}
          </div>
          {loading && (
            <p role="status" className="flex items-center gap-2 py-5 text-sm text-white/60">
              <LoaderCircle className="size-4 animate-spin" />
              Loading films…
            </p>
          )}
          {error && (
            <FeedbackAlert tone="error">
              {error}
              <button onClick={retry} className="ml-3 min-h-11 text-[#45f0d0]">
                Try again
              </button>
            </FeedbackAlert>
          )}
          {!loading && !error && titles.length === 0 && (
            <p className="py-5 text-sm text-white/60">No titles available right now.</p>
          )}
        </div>
      </ParallaxComponent>

      <ForYou />
      <DiscoverySections />
    </main>
  );
}
