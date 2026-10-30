"use client";

import { useEffect, useRef, type ComponentPropsWithoutRef } from "react";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";

/** Layered scroll adapted from Osmo's Parallax Scrolling component on 21st.dev.
 * Accepts real page content rather than the demo's mountain assets.
 */
export function ParallaxComponent({ children, ...props }: ComponentPropsWithoutRef<"section">) {
  const root = useRef<HTMLElement>(null);
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    gsap.registerPlugin(ScrollTrigger);
    const media = gsap.matchMedia();
    media.add(
      "(prefers-reduced-motion: no-preference)",
      () => {
        const timeline = gsap.timeline({
          scrollTrigger: {
            trigger: element,
            start: "top top",
            end: "bottom top",
            scrub: true,
            invalidateOnRefresh: true,
          },
        });
        for (const [layer, distance] of [
          [1, 55],
          [2, 35],
          [3, 20],
          [4, 8],
        ]) {
          const targets = element.querySelectorAll(`[data-parallax-layer="${layer}"]`);
          if (targets.length) timeline.to(targets, { yPercent: distance, ease: "none" }, 0);
        }
        let frame = 0;
        const observer = new ResizeObserver(() => {
          cancelAnimationFrame(frame);
          frame = requestAnimationFrame(() => {
            if (element.isConnected) timeline.scrollTrigger?.refresh();
          });
        });
        observer.observe(element);
        return () => {
          observer.disconnect();
          cancelAnimationFrame(frame);
        };
      },
      element,
    );
    return () => media.revert();
  }, []);
  return (
    <section ref={root} data-parallax-layers {...props}>
      {children}
    </section>
  );
}
