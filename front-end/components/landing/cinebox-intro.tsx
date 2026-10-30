"use client";

import { useCallback, useEffect, useState, type ReactNode } from "react";
import { usePathname } from "next/navigation";
import ScrollMorphHero from "@/components/ui/scroll-morph-hero";

const INTRO_SEEN_KEY = "cinebox:intro-seen";
let seenInMemory = false;

export function CineboxIntro({ children }: { children: ReactNode }) {
  const [visible, setVisible] = useState(false);
  const pathname = usePathname();
  const finish = useCallback(() => {
    setVisible(false);
  }, []);
  useEffect(() => {
    // Do not interrupt sign-in, OAuth callbacks or deep links.
    if (!["/", "/home"].includes(pathname)) return;
    let seen = seenInMemory;
    try {
      seen ||= !!localStorage.getItem(INTRO_SEEN_KEY);
    } catch {
      /* In-memory fallback when storage is blocked. */
    }
    if (seen) return;
    const frame = requestAnimationFrame(() => {
      seenInMemory = true;
      try {
        localStorage.setItem(INTRO_SEEN_KEY, "1");
      } catch {
        /* Intro must never block access. */
      }
      if (!window.matchMedia("(prefers-reduced-motion: reduce)").matches) setVisible(true);
    });
    return () => cancelAnimationFrame(frame);
  }, [pathname]);
  return (
    <>
      <div inert={visible}>{children}</div>
      {visible && <ScrollMorphHero onDone={finish} />}
    </>
  );
}
