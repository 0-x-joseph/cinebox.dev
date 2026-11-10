"use client";

import Image from "next/image";
import { useEffect, useRef, useState } from "react";
import { Film, Layers } from "lucide-react";
import { watchlistArtwork, type Watchlist } from "@/lib/watchlist-api";
import { tmdbImage } from "@/lib/media-api";
import { useWatchlistRevision } from "./use-watchlist-revision";
import styles from "./watchlist.module.css";

type Poster = { src: string; title: string };

/** Load previews only as their collection approaches the viewport. */
export function WatchlistArtwork({ list }: { list: Watchlist }) {
  const revision = useWatchlistRevision();
  const root = useRef<HTMLDivElement>(null);
  const [posters, setPosters] = useState<Poster[]>([]);
  const [status, setStatus] = useState<"loading" | "ready" | "error">("loading");
  useEffect(() => {
    let cancelled = false;
    const observer = new IntersectionObserver(
      (entries) => {
        if (!entries.some((entry) => entry.isIntersecting)) return;
        observer.disconnect();
        setPosters([]);
        setStatus("loading");
        void watchlistArtwork(list.id)
          .then((items) => {
            if (cancelled) return;
            const images = items.flatMap((item) => {
              const src = tmdbImage(item.media_poster, "w500");
              return src ? [{ src, title: item.media_title }] : [];
            });
            setPosters(images);
            setStatus("ready");
          })
          .catch(() => {
            if (!cancelled) setStatus("error");
          });
      },
      { rootMargin: "300px" },
    );
    if (root.current) observer.observe(root.current);
    return () => {
      cancelled = true;
      observer.disconnect();
    };
  }, [list.id, revision]);
  return (
    <div ref={root} className={styles.collectionArtwork} aria-busy={status === "loading"}>
      {posters.length ? (
        <div className={styles.posterMontage}>
          {posters.slice(0, 3).map((poster, index) => (
            <div key={`${poster.src}-${index}`} className={styles.previewPoster}>
              <Image
                src={poster.src}
                alt={poster.title}
                fill
                unoptimized
                sizes="160px"
                onError={() =>
                  setPosters((previous) => previous.filter((item) => item.src !== poster.src))
                }
              />
            </div>
          ))}
        </div>
      ) : (
        <div className={styles.artworkPlaceholder}>
          <Film size={36} strokeWidth={1} />
          <span>
            {status === "loading"
              ? "Loading title artwork…"
              : list.item_count === 0
                ? "Your next story starts here"
                : status === "error"
                  ? "Explore this collection"
                  : "Title artwork unavailable"}
          </span>
        </div>
      )}
      {list.item_count != null && (
        <span className={styles.titleCount}>
          <Layers size={13} />
          {list.item_count} {list.item_count === 1 ? "title" : "titles"}
        </span>
      )}
    </div>
  );
}
