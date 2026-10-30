"use client";

import {
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
} from "react";
import { gsap } from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

import styles from "./stroke-text.module.css";

if (typeof window !== "undefined") gsap.registerPlugin(ScrollTrigger);

export type StrokeTextTrigger = "mount" | "hover" | "scroll" | "loop";
export type StrokeTextFillMode = "wipe" | "fade" | "none";
export interface StrokeTextProps {
  text?: string;
  strokeColor?: string;
  fillColor?: string;
  strokeWidth?: number;
  drawDuration?: number;
  fillDelay?: number;
  stagger?: number;
  ease?: string;
  trigger?: StrokeTextTrigger;
  fillMode?: StrokeTextFillMode;
  fontSize?: number;
  fontWeight?: number | string;
  letterSpacing?: number;
  reverse?: boolean;
  className?: string;
  style?: CSSProperties;
}

export function StrokeText({
  text = "Draw Attention",
  strokeColor = "#45f0d0",
  fillColor = "#ffffff",
  strokeWidth = 1.4,
  drawDuration = 3,
  fillDelay = 0.2,
  stagger = 0.1,
  ease = "power2.out",
  trigger = "mount",
  fillMode = "wipe",
  fontSize = 128,
  fontWeight = 800,
  letterSpacing = -4,
  reverse = false,
  className,
  style,
}: StrokeTextProps) {
  const rootRef = useRef<HTMLSpanElement>(null);
  const textRef = useRef<SVGTextElement>(null);
  const wipeRef = useRef<SVGRectElement>(null);
  const [box, setBox] = useState<{ x: number; y: number; width: number; height: number } | null>(
    null,
  );
  const characters = useMemo(() => Array.from(text), [text]);
  const wipeId = `stroke-wipe-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const dash = Math.max(fontSize * 7, 200);
  const fontStyle = { fontSize: `${fontSize}px`, fontWeight, letterSpacing: `${letterSpacing}px` };

  useLayoutEffect(() => {
    const node = textRef.current;
    if (!node) return;
    const measure = () => {
      try {
        const bounds = node.getBBox();
        if (!bounds.width) return;
        const pad = Math.max(strokeWidth, fontSize * 0.1);
        setBox({
          x: bounds.x - pad,
          y: bounds.y - pad,
          width: bounds.width + pad * 2,
          height: bounds.height + pad * 2,
        });
      } catch {
        /* SVG is not measurable until mounted. */
      }
    };
    measure();
    document.fonts?.ready.then(measure).catch(() => {});
  }, [fontSize, fontWeight, letterSpacing, strokeWidth, characters]);

  useEffect(() => {
    if (!box || !rootRef.current) return;
    const root = rootRef.current;
    const strokes = gsap.utils.toArray<SVGTextElement>(root.querySelectorAll("[data-stroke-char]"));
    const fills = gsap.utils.toArray<SVGTextElement>(root.querySelectorAll("[data-fill-char]"));
    const wipe = wipeRef.current;
    const useWipe = fillMode === "wipe";
    const targets = [...strokes, ...fills, ...(wipe ? [wipe] : [])];
    const start = () => {
      gsap.killTweensOf(targets);
      gsap.set(strokes, { strokeDasharray: dash, strokeDashoffset: dash });
      gsap.set(fills, { opacity: useWipe ? 1 : 0 });
      if (wipe) gsap.set(wipe, { attr: { width: 0 } });
    };
    const end = () => {
      gsap.killTweensOf(targets);
      gsap.set(strokes, { strokeDasharray: dash, strokeDashoffset: 0 });
      gsap.set(fills, { opacity: fillMode === "none" ? 0 : 1 });
      if (wipe) gsap.set(wipe, { attr: { width: fillMode === "none" ? 0 : box.width } });
    };
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      end();
      return () => gsap.killTweensOf(targets);
    }
    const timeline = gsap.timeline({
      paused: true,
      repeat: trigger === "loop" ? -1 : 0,
      repeatDelay: trigger === "loop" ? 0.9 : 0,
    });
    const staggerConfig = reverse ? { each: stagger, from: "end" as const } : stagger;
    const build = () => {
      start();
      timeline.to(
        strokes,
        { strokeDashoffset: 0, duration: drawDuration, ease, stagger: staggerConfig },
        0,
      );
      if (useWipe && wipe)
        timeline.to(
          wipe,
          {
            attr: { width: box.width },
            duration: Math.max(0.4, drawDuration * 0.5),
            ease: "power2.inOut",
          },
          drawDuration + fillDelay,
        );
      else if (fillMode !== "none")
        timeline.to(
          fills,
          {
            opacity: 1,
            duration: Math.max(0.4, drawDuration * 0.5),
            ease: "power2.out",
            stagger: staggerConfig,
          },
          drawDuration + fillDelay,
        );
    };
    if (trigger === "hover") {
      end();
      const play = () => {
        timeline.clear();
        build();
        timeline.play(0);
      };
      root.addEventListener("pointerenter", play);
      return () => {
        root.removeEventListener("pointerenter", play);
        timeline.kill();
        gsap.killTweensOf(targets);
      };
    }
    build();
    timeline.play(0);
    return () => {
      timeline.kill();
      gsap.killTweensOf(targets);
    };
  }, [box, dash, drawDuration, ease, fillDelay, fillMode, reverse, stagger, trigger]);

  const useWipe = fillMode === "wipe";
  const viewBox = box
    ? `${box.x} ${box.y} ${box.width} ${box.height}`
    : `0 ${-fontSize} 600 ${fontSize * 1.3}`;
  return (
    <span
      ref={rootRef}
      className={`${styles.root} ${trigger === "hover" ? styles.hover : ""} ${className ?? ""}`}
      style={{ ...style, "--stroke-height": `${Math.round(fontSize * 1.3)}px` } as CSSProperties}
      role="img"
      aria-label={text}
    >
      <svg
        className={styles.svg}
        viewBox={viewBox}
        preserveAspectRatio="xMidYMid meet"
        aria-hidden="true"
      >
        {useWipe && box && (
          <defs>
            <clipPath id={wipeId}>
              <rect ref={wipeRef} x={box.x} y={box.y} width="0" height={box.height} />
            </clipPath>
          </defs>
        )}
        <text
          ref={textRef}
          className={styles.stroke}
          x="0"
          y="0"
          fill="none"
          stroke={strokeColor}
          strokeWidth={strokeWidth}
          strokeLinejoin="round"
          strokeLinecap="round"
          style={fontStyle}
        >
          {characters.map((character, index) => (
            <tspan data-stroke-char key={`s-${index}`}>
              {character}
            </tspan>
          ))}
        </text>
        <text
          className={styles.fill}
          x="0"
          y="0"
          fill={fillColor}
          style={fontStyle}
          clipPath={useWipe && box ? `url(#${wipeId})` : undefined}
        >
          {characters.map((character, index) => (
            <tspan data-fill-char key={`f-${index}`}>
              {character}
            </tspan>
          ))}
        </text>
      </svg>
    </span>
  );
}
