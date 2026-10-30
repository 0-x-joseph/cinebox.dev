"use client";

import { useEffect, useRef, useState, type ReactNode } from "react";
import { Swiper, SwiperSlide } from "swiper/react";
import { A11y, EffectCoverflow, Pagination } from "swiper/modules";
import type { Swiper as SwiperInstance } from "swiper";
import "swiper/css";
import "swiper/css/effect-coverflow";
import "swiper/css/pagination";
import styles from "./skiper49.module.css";

/** Adapted from Skiper 49 / Carousel_003 by @gurvinder-singh02.
 * https://skiper-ui.com/registry/skiper49.json
 * Free personal/commercial use and modification with Skiper UI attribution.
 * Original uses Swiper coverflow (rotate 40, depth 100, modifier 1).
 */
export function Carousel_003({
  slides,
  activeIndex,
  onSelect,
}: {
  slides: { id: string; content: ReactNode }[];
  activeIndex: number;
  onSelect: (index: number) => void;
}) {
  const swiper = useRef<SwiperInstance | null>(null);
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const changed = () => setReduced(media.matches);
    changed();
    media.addEventListener("change", changed);
    return () => media.removeEventListener("change", changed);
  }, []);
  useEffect(() => {
    if (swiper.current && !swiper.current.destroyed && swiper.current.activeIndex !== activeIndex)
      swiper.current.slideTo(activeIndex, reduced ? 0 : 450);
  }, [activeIndex, reduced]);
  return (
    <div
      className={styles.gallery}
      role="group"
      aria-roledescription="carousel"
      aria-label="For You recommendations"
      onKeyDown={(event) => {
        if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
          event.preventDefault();
          onSelect(
            Math.max(
              0,
              Math.min(slides.length - 1, activeIndex + (event.key === "ArrowRight" ? 1 : -1)),
            ),
          );
        }
      }}
    >
      <Swiper
        modules={[EffectCoverflow, Pagination, A11y]}
        effect="coverflow"
        grabCursor
        slidesPerView="auto"
        centeredSlides
        speed={reduced ? 0 : 450}
        loop={false}
        coverflowEffect={{ rotate: 40, stretch: 0, depth: 100, modifier: 1, slideShadows: true }}
        pagination={slides.length > 1 ? { clickable: true, dynamicBullets: true } : false}
        a11y={{ paginationBulletMessage: "Show recommendation {{index}}" }}
        onSwiper={(instance) => {
          swiper.current = instance;
        }}
        onSlideChange={(instance) => onSelect(instance.activeIndex)}
      >
        {slides.map((slide) => (
          <SwiperSlide key={slide.id}>{slide.content}</SwiperSlide>
        ))}
      </Swiper>
    </div>
  );
}
export { Carousel_003 as Skiper49 };
