"use client";

import { gsap } from "gsap";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
} from "react";

import type { Genre } from "@/lib/media-api";

interface StaggeredGenreMenuProps {
  genres: Genre[];
  activeGenre: number | null;
  onSelect: (genreId: number) => void;
  disabled?: boolean;
}

export function StaggeredGenreMenu({
  genres,
  activeGenre,
  onSelect,
  disabled = false,
}: StaggeredGenreMenuProps) {
  const [open, setOpen] = useState(false);
  const toggleRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const layerRefs = useRef<(HTMLDivElement | null)[]>([]);
  const iconRef = useRef<HTMLSpanElement>(null);

  useLayoutEffect(() => {
    const elements = [panelRef.current, ...layerRefs.current].filter(Boolean);
    gsap.set(elements, { xPercent: 105 });
    return () => {
      gsap.killTweensOf(elements);
    };
  }, []);

  const close = useCallback(() => {
    toggleRef.current?.focus({ preventScroll: true });
    const elements = [...layerRefs.current, panelRef.current].filter(Boolean);
    gsap.to(elements, {
      xPercent: 105,
      duration: 0.38,
      ease: "power3.in",
      stagger: 0.025,
      overwrite: true,
      onComplete: () => {
        // Focus may have returned to a genre during the closing animation.
        if (panelRef.current?.contains(document.activeElement)) {
          toggleRef.current?.focus({ preventScroll: true });
        }
        setOpen(false);
      },
    });
    gsap.to(iconRef.current, { rotate: 0, duration: 0.35, ease: "power3.inOut" });
  }, []);

  const show = () => {
    setOpen(true);
    const layers = layerRefs.current.filter(Boolean);
    const itemLabels = panelRef.current?.querySelectorAll(".genre-menu__item-label") ?? [];
    gsap
      .timeline()
      .to(layers, { xPercent: 0, duration: 0.5, ease: "power4.out", stagger: 0.07 })
      .to(panelRef.current, { xPercent: 0, duration: 0.62, ease: "power4.out" }, "-=0.32")
      .fromTo(
        itemLabels,
        { yPercent: 130, rotate: 8 },
        {
          yPercent: 0,
          rotate: 0,
          duration: 0.75,
          ease: "power4.out",
          stagger: 0.035,
        },
        "-=0.35",
      );
    gsap.to(iconRef.current, { rotate: 225, duration: 0.7, ease: "power4.out" });
  };

  useEffect(() => {
    if (!open) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") close();
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [close, open]);

  const style = { "--genre-accent": "#45f0d0" } as CSSProperties;

  return (
    <div className="genre-menu" data-open={open || undefined} style={style}>
      {open && (
        <button
          type="button"
          className="genre-menu__scrim"
          aria-label="Close genres"
          onClick={close}
        />
      )}
      <div className="genre-menu__layers" aria-hidden="true">
        {["#123a34", "#1aa88e"].map((color, index) => (
          <div
            key={color}
            ref={(element) => {
              layerRefs.current[index] = element;
            }}
            className="genre-menu__layer"
            style={{ backgroundColor: color }}
          />
        ))}
      </div>

      <button
        ref={toggleRef}
        type="button"
        className="genre-menu__toggle"
        aria-label={open ? "Close genres" : "Open genres"}
        aria-expanded={open}
        aria-controls="discover-genre-panel"
        aria-disabled={disabled && !open}
        onClick={() => {
          if (open) close();
          else if (!disabled) show();
        }}
      >
        <span>{open ? "Close" : "Genres"}</span>
        <span ref={iconRef} className="genre-menu__icon" aria-hidden="true">
          <span />
          <span />
        </span>
      </button>

      <aside
        id="discover-genre-panel"
        ref={panelRef}
        className="genre-menu__panel"
        aria-hidden={!open}
        inert={!open}
      >
        <div>
          <p className="genre-menu__eyebrow">Explore by genre</p>
          <h2>Find your next watch.</h2>
        </div>
        <ul className="genre-menu__list">
          {genres.map((genre, index) => (
            <li key={genre.id} className="genre-menu__item">
              <button
                type="button"
                aria-current={activeGenre === genre.id ? "true" : undefined}
                onClick={() => {
                  onSelect(genre.id);
                  close();
                }}
              >
                <span className="genre-menu__item-label">{genre.name}</span>
                <span className="genre-menu__number">{String(index + 1).padStart(2, "0")}</span>
              </button>
            </li>
          ))}
        </ul>
      </aside>
    </div>
  );
}
