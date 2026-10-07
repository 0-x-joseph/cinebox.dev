"use client"

import { useEffect, useRef, type ComponentPropsWithoutRef } from "react"
import gsap from "gsap"
import { ScrollTrigger } from "gsap/ScrollTrigger"
import Lenis from "lenis"

/** Layered scroll adapted from Osmo's Parallax Scrolling component on 21st.dev.
 * Accepts real page content rather than the demo's mountain assets.
 */
export function ParallaxComponent({ children, ...props }: ComponentPropsWithoutRef<"section">) {
  const root = useRef<HTMLElement>(null)
  useEffect(() => {
    gsap.registerPlugin(ScrollTrigger)
    const media = gsap.matchMedia()
    media.add("(prefers-reduced-motion: no-preference)", () => {
      const element = root.current
      if (!element) return
      const timeline = gsap.timeline({ scrollTrigger: { trigger: element, start: "top top", end: "bottom top", scrub: true, invalidateOnRefresh: true } })
      for (const [layer, distance] of [[1, 55], [2, 35], [3, 20], [4, 8]]) {
        const targets = element.querySelectorAll(`[data-parallax-layer="${layer}"]`)
        if (targets.length) timeline.to(targets, { yPercent: distance, ease: "none" }, 0)
      }
      const lenis = new Lenis({ allowNestedScroll: true, duration: 1.05 })
      const tick = (seconds: number) => lenis.raf(seconds * 1000)
      lenis.on("scroll", ScrollTrigger.update)
      gsap.ticker.add(tick)
      const observer = new ResizeObserver(() => ScrollTrigger.refresh())
      observer.observe(element)
      return () => { observer.disconnect(); gsap.ticker.remove(tick); lenis.destroy() }
    }, root)
    return () => media.revert()
  }, [])
  return <section ref={root} data-parallax-layers {...props}>{children}</section>
}
