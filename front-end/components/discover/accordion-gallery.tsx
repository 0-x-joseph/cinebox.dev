"use client";

import gsap from "gsap";
import Image from "next/image";
import {
  useCallback,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent,
} from "react";

import styles from "./accordion-gallery.module.css";

export interface AccordionGalleryItem {
  image: string;
  label?: string;
  alt?: string;
}

export interface AccordionGalleryProps {
  items: AccordionGalleryItem[];
  defaultIndex?: number;
  accentColor?: string;
  overlayColor?: string;
  height?: number;
  gap?: number;
  radius?: number;
  expandRatio?: number;
  duration?: number;
  parallax?: number;
  tilt?: number;
  grayscale?: boolean;
  className?: string;
  onSelect?: (index: number) => void;
}

type GalleryVars = CSSProperties & Record<`--ag-${string}`, string | number>;

export function AccordionGallery({
  items,
  defaultIndex = 2,
  accentColor = "#45f0d0",
  overlayColor = "#05070b",
  height = 500,
  gap = 10,
  radius = 8,
  expandRatio = 0.52,
  duration = 0.6,
  parallax = 0.5,
  tilt = 7,
  grayscale = true,
  className = "",
  onSelect,
}: AccordionGalleryProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const panelRefs = useRef<(HTMLButtonElement | null)[]>([]);
  const mediaRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const labelRefs = useRef<(HTMLSpanElement | null)[]>([]);
  const [active, setActive] = useState(
    Math.min(Math.max(defaultIndex, 0), Math.max(items.length - 1, 0)),
  );

  const applyLayout = useCallback(() => {
    const root = rootRef.current;
    if (!root || !items.length) return;
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const ratio = Math.min(Math.max(expandRatio, 0.2), 0.9);
    const grow = items.length > 1 ? (ratio * (items.length - 1)) / (1 - ratio) : 1;

    panelRefs.current.forEach((panel, index) => {
      if (!panel) return;
      const isActive = index === active;
      const shift = Math.max(-1.5, Math.min(1.5, active - index)) * parallax * 20;
      gsap.to(panel, {
        flexGrow: isActive ? grow : 1,
        rotateY: isActive ? 0 : index < active ? tilt : -tilt,
        duration: reduced ? 0 : duration,
        ease: "power3.out",
        overwrite: true,
      });
      if (mediaRefs.current[index]) {
        gsap.to(mediaRefs.current[index], {
          xPercent: -50,
          yPercent: -50,
          x: isActive ? 0 : shift,
          filter: grayscale ? `grayscale(${isActive ? 0 : 1})` : "none",
          duration: reduced ? 0 : duration,
          ease: "power3.out",
          overwrite: true,
        });
      }
      if (labelRefs.current[index]) {
        gsap.to(labelRefs.current[index], {
          opacity: isActive ? 1 : 0,
          x: isActive ? 0 : -12,
          duration: reduced ? 0 : duration * 0.75,
          ease: "power3.out",
          overwrite: true,
        });
      }
    });
  }, [active, duration, expandRatio, grayscale, items.length, parallax, tilt]);

  useLayoutEffect(() => {
    const context = gsap.context(applyLayout, rootRef);
    const observer = new ResizeObserver(applyLayout);
    if (rootRef.current) observer.observe(rootRef.current);
    return () => {
      observer.disconnect();
      context.revert();
    };
  }, [applyLayout]);

  const handleKeyDown = (index: number, event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    event.preventDefault();
    const direction = event.key === "ArrowRight" ? 1 : -1;
    const next = (index + direction + items.length) % items.length;
    setActive(next);
    panelRefs.current[next]?.focus();
  };

  const rootStyle: GalleryVars = {
    "--ag-accent": accentColor,
    "--ag-overlay": overlayColor,
    "--ag-gap": `${gap}px`,
    "--ag-radius": `${radius}px`,
    height,
  };

  return (
    <div
      ref={rootRef}
      className={`${styles.gallery} ${className}`}
      style={rootStyle}
      role="list"
      aria-label="Featured media"
    >
      {items.map((item, index) => (
        <button
          key={`${item.label}-${index}`}
          ref={(element) => {
            panelRefs.current[index] = element;
          }}
          type="button"
          role="listitem"
          aria-current={index === active ? "true" : undefined}
          aria-label={`View ${item.label ?? "media"}`}
          className={styles.panel}
          onMouseEnter={() => setActive(index)}
          onFocus={() => setActive(index)}
          onClick={() => {
            setActive(index);
            onSelect?.(index);
          }}
          onKeyDown={(event) => handleKeyDown(index, event)}
        >
          <span
            ref={(element) => {
              mediaRefs.current[index] = element;
            }}
            className={styles.media}
          >
            <Image
              loading={index === active ? "eager" : "lazy"}
              src={item.image}
              alt={item.alt || item.label || ""}
              fill
              sizes="(max-width: 640px) 100vw, 40vw"
              className={styles.image}
            />
          </span>
          <span className={styles.overlay} />
          <span
            ref={(element) => {
              labelRefs.current[index] = element;
            }}
            className={styles.label}
          >
            <span className={styles.bar} />
            <span className={styles.text}>{item.label}</span>
          </span>
        </button>
      ))}
    </div>
  );
}
