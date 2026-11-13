"use client";

// Image-card rail adapted to movie data from Abishekaraj Immanuel's 21st.dev preview.
import { useEffect, useRef, useState } from "react";
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { ArrowLeft, ArrowRight, Film } from "lucide-react";
import type { MediaItem } from "@/lib/media-api";
import styles from "./carousel-card.module.css";
function Cover({ item }: { item: MediaItem }) {
  const [failed, setFailed] = useState(false);
  const src = item.backdrop_path || item.poster_path;
  return src && !failed ? (
    <Image
      unoptimized
      src={src}
      alt=""
      fill
      sizes="(max-width: 640px) 85vw, 400px"
      className="object-cover"
      onError={() => setFailed(true)}
    />
  ) : (
    <Film className={styles.fallback} size={40} />
  );
}
export default function CarouselCard({ items }: { items: MediaItem[] }) {
  const rail = useRef<HTMLDivElement>(null);
  const [edges, setEdges] = useState({ start: true, end: false });
  useEffect(() => {
    const element = rail.current;
    if (!element) return;
    const update = () =>
      setEdges({
        start: element.scrollLeft < 2,
        end: element.scrollLeft + element.clientWidth >= element.scrollWidth - 2,
      });
    const observer = new ResizeObserver(update);
    observer.observe(element);
    element.addEventListener("scroll", update, { passive: true });
    update();
    return () => {
      observer.disconnect();
      element.removeEventListener("scroll", update);
    };
  }, [items]);
  function move(direction: number) {
    const element = rail.current;
    if (!element) return;
    element.scrollBy({
      left:
        direction *
        ((element.firstElementChild?.getBoundingClientRect().width ?? element.clientWidth) + 20),
      behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth",
    });
  }
  return (
    <div
      className={styles.carousel}
      role="region"
      aria-label="Coming soon movies"
      aria-roledescription="carousel"
    >
      <div ref={rail} className={styles.rail}>
        {items.map((item) => (
          <Link className={styles.card} key={item.tmdb_id} href={`/media/movie/${item.tmdb_id}`}>
            <Cover item={item} />
            <div className={styles.copy}>
              <span>
                {item.release_date
                  ? `RELEASES ${item.release_date}`
                  : "RELEASE DATE TO BE ANNOUNCED"}
              </span>
              <h3>{item.title}</h3>
              <p>{item.overview || "Explore this upcoming release."}</p>
              <span className={styles.explore}>
                Explore film <ArrowRight size={14} />
              </span>
            </div>
          </Link>
        ))}
      </div>
      <button
        className={`${styles.arrow} ${styles.previous}`}
        disabled={edges.start}
        aria-label="Previous upcoming movies"
        onClick={() => move(-1)}
      >
        <ArrowLeft size={19} />
      </button>
      <button
        className={`${styles.arrow} ${styles.next}`}
        disabled={edges.end}
        aria-label="Next upcoming movies"
        onClick={() => move(1)}
      >
        <ArrowRight size={19} />
      </button>
    </div>
  );
}
