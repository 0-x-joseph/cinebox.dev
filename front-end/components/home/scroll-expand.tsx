"use client";

import Image from "next/image";
import { useCallback, useEffect, useRef, type CSSProperties, type ReactNode } from "react";

import styles from "./scroll-expand.module.css";

const clamp = (value: number, min: number, max: number) => Math.min(Math.max(value, min), max);
const smoothstep = (start: number, end: number, value: number) => {
  const progress = clamp((value - start) / (end - start || 1e-6), 0, 1);
  return progress * progress * (3 - 2 * progress);
};

export interface ScrollExpandProps {
  src: string;
  alt?: string;
  title?: string;
  scrollHint?: string;
  startWidth?: number;
  startHeight?: number;
  startRadius?: number;
  endRadius?: number;
  mediaZoom?: number;
  scrollDistance?: number;
  holdDistance?: number;
  smoothing?: number;
  overlayScrim?: number;
  enabled?: boolean;
  children?: ReactNode;
  className?: string;
  style?: CSSProperties;
}

export function ScrollExpand({
  src,
  alt = "Featured movie",
  title = "",
  scrollHint = "Scroll",
  startWidth = 48,
  startHeight = 62,
  startRadius = 12,
  endRadius = 0,
  mediaZoom = 1.28,
  scrollDistance = 1.15,
  holdDistance = 0.25,
  smoothing = 0.1,
  overlayScrim = 0.5,
  enabled = true,
  children,
  className,
  style,
}: ScrollExpandProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const trackRef = useRef<HTMLDivElement>(null);
  const stageRef = useRef<HTMLDivElement>(null);
  const frameRef = useRef<HTMLDivElement>(null);
  const mediaRef = useRef<HTMLImageElement>(null);
  const titleRef = useRef<HTMLDivElement>(null);
  const overlayRef = useRef<HTMLDivElement>(null);
  const scrimRef = useRef<HTMLDivElement>(null);
  const hintRef = useRef<HTMLDivElement>(null);

  const applyProgress = useCallback(
    (value: number) => {
      const frame = frameRef.current;
      const media = mediaRef.current;
      if (!frame || !media) return;

      const progress = enabled ? value : 1;
      const eased = smoothstep(0, 1, progress);
      const width = startWidth + (100 - startWidth) * eased;
      const height = startHeight + (100 - startHeight) * eased;
      const insetX = Math.max(0, (100 - width) / 2);
      const insetY = Math.max(0, (100 - height) / 2);
      const radius = startRadius + (endRadius - startRadius) * eased;

      frame.style.clipPath = `inset(${insetY}% ${insetX}% ${insetY}% ${insetX}% round ${radius}px)`;
      media.style.transform = `scale(${mediaZoom + (1 - mediaZoom) * eased})`;
      if (scrimRef.current) scrimRef.current.style.opacity = String(overlayScrim * eased);

      const titleOut = smoothstep(0.38, 0.86, progress);
      if (titleRef.current) {
        titleRef.current.style.opacity = String(1 - titleOut);
        titleRef.current.style.transform = `translate3d(0, ${-28 * titleOut}px, 0) scale(${1 + 0.05 * titleOut})`;
      }

      const hintOut = smoothstep(0, 0.13, progress);
      if (hintRef.current) {
        hintRef.current.style.opacity = String(1 - hintOut);
        hintRef.current.style.transform = `translate3d(0, ${8 * hintOut}px, 0)`;
      }

      const overlayIn = smoothstep(0.68, 1, progress);
      if (overlayRef.current) {
        overlayRef.current.style.opacity = String(overlayIn);
        overlayRef.current.style.transform = `translate3d(0, ${18 * (1 - overlayIn)}px, 0)`;
      }
    },
    [enabled, endRadius, mediaZoom, overlayScrim, startHeight, startRadius, startWidth],
  );

  useEffect(() => {
    const root = rootRef.current;
    const track = trackRef.current;
    const stage = stageRef.current;
    if (!root || !track || !stage) return;

    const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let animationFrame = 0;
    let current = 0;
    let target = 0;
    let stageHeight = 0;
    let running = false;

    const measure = () => {
      stageHeight = window.innerHeight;
      stage.style.height = `${stageHeight}px`;
      track.style.height = `${stageHeight * (1 + Math.max(0, scrollDistance) + Math.max(0, holdDistance))}px`;
      stage.style.setProperty("--se-title-size", `${clamp(root.clientWidth * 0.07, 30, 82)}px`);
    };

    const readProgress = () =>
      clamp(
        -track.getBoundingClientRect().top / (stageHeight * Math.max(0.01, scrollDistance)),
        0,
        1,
      );
    const tick = () => {
      const follow = smoothing <= 0 ? 1 : 1 - Math.exp(-1 / (60 * smoothing));
      current += (target - current) * follow;
      if (Math.abs(target - current) < 0.0004) {
        current = target;
        running = false;
      }
      applyProgress(current);
      animationFrame = running ? requestAnimationFrame(tick) : 0;
    };
    const update = () => {
      target = readProgress();
      if (reducedMotion || smoothing <= 0) {
        current = target;
        applyProgress(current);
      } else if (!running) {
        running = true;
        animationFrame = requestAnimationFrame(tick);
      }
    };
    const resize = () => {
      measure();
      target = readProgress();
      current = target;
      applyProgress(current);
    };

    resize();
    window.addEventListener("scroll", update, { passive: true });
    window.addEventListener("resize", resize);
    const observer = new ResizeObserver(resize);
    observer.observe(root);

    return () => {
      if (animationFrame) cancelAnimationFrame(animationFrame);
      window.removeEventListener("scroll", update);
      window.removeEventListener("resize", resize);
      observer.disconnect();
    };
  }, [applyProgress, holdDistance, scrollDistance, smoothing]);

  return (
    <div ref={rootRef} className={`${styles.root} ${className ?? ""}`} style={style}>
      <div ref={trackRef} className={styles.track}>
        <div ref={stageRef} className={styles.stage}>
          <div ref={frameRef} className={styles.frame}>
            {src ? (
              <Image
                ref={mediaRef}
                src={src}
                alt={alt}
                fill
                loading="eager"
                unoptimized
                sizes="100vw"
                className={styles.media}
              />
            ) : (
              <div ref={mediaRef} className={`${styles.media} bg-[#0b0d10]`} />
            )}
            <div ref={scrimRef} className={styles.scrim} />
            {children && (
              <div ref={overlayRef} className={styles.overlay}>
                {children}
              </div>
            )}
          </div>
          {title && (
            <div ref={titleRef} className={styles.title}>
              {title}
            </div>
          )}
          {scrollHint && (
            <div ref={hintRef} className={styles.hint}>
              {scrollHint}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
