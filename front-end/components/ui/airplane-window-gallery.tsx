"use client";

// Adapted for CineBox from the interaction shown in DHxWhy's 21st.dev gallery.
import Image from "next/image";
import Link from "@/components/ui/app-link";
import { ArrowLeft, ArrowRight, ChevronLeft, ChevronRight, Film, Radio } from "lucide-react";
import { useRef, useState } from "react";
import styles from "./airplane-window-gallery.module.css";

export interface WindowItem {
  id: number;
  src: string | null;
  backdrop?: string | null;
  title: string;
  caption?: string;
  href: string;
  rating?: number;
}
function WindowImage({ src, large = false }: { src?: string | null; large?: boolean }) {
  const [failed, setFailed] = useState(false);
  return src && !failed ? (
    <Image
      unoptimized
      src={src}
      alt=""
      fill
      sizes={large ? "(max-width: 768px) 90vw, 1100px" : "(max-width: 640px) 65vw, 280px"}
      className={styles.image}
      onError={() => setFailed(true)}
    />
  ) : (
    <Film className={styles.fallback} size={40} aria-hidden />
  );
}
export function AirplaneWindowGallery({ items }: { items: WindowItem[] }) {
  const [page, setPage] = useState(0);
  const [selected, setSelected] = useState<number | null>(null);
  const returnTarget = useRef<HTMLButtonElement | null>(null);
  const back = useRef<HTMLButtonElement | null>(null);
  const pages = Math.ceil(items.length / 2);
  const safePage = Math.min(page, Math.max(0, pages - 1));
  const active = selected === null ? null : items[selected];
  function close() {
    setSelected(null);
    requestAnimationFrame(() => returnTarget.current?.focus());
  }
  if (!items.length) return null;
  return (
    <div
      className={styles.gallery}
      onKeyDown={(event) => {
        if (event.key === "Escape" && active) {
          event.preventDefault();
          close();
        }
      }}
    >
      <div className={styles.stage}>
        <div className={styles.cabin} inert={!!active} aria-hidden={!!active}>
          <div className={styles.cabinLabel}>
            <Radio size={13} /> YOUR WINDOW INTO THIS WEEK’S TV
          </div>
          <div className={styles.windows} key={safePage}>
            {items.slice(safePage * 2, safePage * 2 + 2).map((item, index) => (
              <article key={item.id} className={styles.seat}>
                <span className={styles.seatNumber}>
                  {String(safePage * 2 + index + 1).padStart(2, "0")} A · ON AIR
                </span>
                <button
                  className={styles.frame}
                  aria-label={`Look through window: ${item.title}`}
                  onClick={(event) => {
                    returnTarget.current = event.currentTarget;
                    setSelected(safePage * 2 + index);
                    requestAnimationFrame(() => back.current?.focus());
                  }}
                >
                  <span className={styles.glass}>
                    <WindowImage src={item.src} />
                    <span className={styles.shade} />
                    <span className={styles.glint} />
                  </span>
                </button>
                <h3>{item.title}</h3>
                <Link href={item.href} className={styles.detailsLink}>
                  Explore series <ArrowRight size={13} />
                </Link>
              </article>
            ))}
          </div>
        </div>
        {active && (
          <div className={styles.expanded} role="region" aria-label={`${active.title} preview`}>
            <WindowImage key={active.id} src={active.backdrop || active.src} large />
            <div className={styles.overlay} />
            <button ref={back} className={styles.back} onClick={close}>
              <ArrowLeft size={15} /> Back to windows
            </button>
            <div className={styles.copy}>
              <span>
                AIRING THIS WEEK{active.rating ? ` · ${active.rating.toFixed(1)} / 10 TMDB` : ""}
              </span>
              <h3>{active.title}</h3>
              <p>{active.caption || "Find your next favorite series."}</p>
              <Link href={active.href}>
                Explore series <ArrowRight size={16} />
              </Link>
            </div>
          </div>
        )}
      </div>
      <div className={styles.controls} aria-label="TV gallery navigation">
        <button
          aria-label="Previous TV windows"
          disabled={safePage === 0 || !!active}
          onClick={() => setPage(safePage - 1)}
        >
          <ChevronLeft size={18} />
        </button>
        <span aria-live="polite">
          {safePage + 1} / {pages}
        </span>
        <button
          aria-label="Next TV windows"
          disabled={safePage === pages - 1 || !!active}
          onClick={() => setPage(safePage + 1)}
        >
          <ChevronRight size={18} />
        </button>
      </div>
    </div>
  );
}
