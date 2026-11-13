"use client";

import Image from "next/image";
import Link from "@/components/ui/app-link";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { useRef } from "react";
import type { MediaItem } from "@/lib/media-api";
import styles from "./trending-rail.module.css";

export function TrendingRail({ items }: { items: MediaItem[] }) {
  const rail = useRef<HTMLDivElement>(null);
  function move(direction: number) {
    const element = rail.current;
    if (element)
      element.scrollBy({
        left: direction * element.clientWidth * 0.75,
        behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
      });
  }
  return (
    <div className={styles.wrap}>
      <div ref={rail} className={styles.rail} tabIndex={0} aria-label="Scrollable list of Trending">
        {items.slice(0, 10).map((item, index) => (
          <Link
            key={`${item.media_type}-${item.tmdb_id}`}
            href={`/media/${item.media_type || "movie"}/${item.tmdb_id}`}
            className={styles.item}
            aria-label={`${index + 1}. ${item.title}`}
          >
            <span className={styles.rank} aria-hidden>
              {index + 1}
            </span>
            <div className={styles.poster}>
              <Image
                src={item.poster_path!}
                alt={item.title}
                fill
                unoptimized
                sizes="(max-width:640px) 140px, 176px"
                className="object-cover"
              />
              <div className={styles.overlay}>
                <h3>{item.title}</h3>
                <span>
                  {item.vote_average ? `${item.vote_average.toFixed(1)} / 10` : "Not yet rated"}
                </span>
              </div>
            </div>
          </Link>
        ))}
      </div>
      <button
        className={`${styles.arrow} ${styles.prev}`}
        aria-label="Previous Trending"
        onClick={() => move(-1)}
      >
        <ChevronLeft size={20} />
      </button>
      <button
        className={`${styles.arrow} ${styles.next}`}
        aria-label="Next Trending"
        onClick={() => move(1)}
      >
        <ChevronRight size={20} />
      </button>
    </div>
  );
}
