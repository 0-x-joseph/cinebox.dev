"use client"

import { useEffect, useState, type ReactNode } from "react"
import ParticleText from "./ParticleText"
import styles from "./cinebox-intro.module.css"

const INTRO_SEEN_KEY = "cinebox:intro-seen"

export function CineboxIntro({ children }: { children: ReactNode }) {
  const [visible, setVisible] = useState(false)

  useEffect(() => {
    if (sessionStorage.getItem(INTRO_SEEN_KEY)) return
    sessionStorage.setItem(INTRO_SEEN_KEY, "1")
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return

    const frame = requestAnimationFrame(() => {
      setVisible(true)
    })
    const timer = window.setTimeout(() => setVisible(false), 4200)

    return () => {
      cancelAnimationFrame(frame)
      window.clearTimeout(timer)
    }
  }, [])

  useEffect(() => {
    if (!visible) return
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => { document.body.style.overflow = overflow }
  }, [visible])

  return <>
    <div inert={visible}>{children}</div>
    {visible && (
      <div className={styles.overlay} aria-label="Cinebox intro">
        <ParticleText
          text="CINEBOX"
          particleSize={2.2}
          density={4}
          color="#f5fff9"
          highlightColor="#84e8c0"
          scatter={190}
          gatherDuration={2000}
          stagger={420}
          pointerRepel={42}
          repelRadius={140}
          idleDrift={0.8}
          trigger="mount"
          fontSize="clamp(3.5rem, 13vw, 9rem)"
          style={{}}
          fontWeight={800}
          fontFamily="inherit"
          glow
        />
      </div>
    )}
  </>
}
