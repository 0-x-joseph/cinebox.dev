"use client"

import { Film } from "lucide-react"
import { useEffect, useRef, useState, type ReactNode } from "react"
import styles from "./cinebox-intro.module.css"

export function CineboxIntro({ children }: { children: ReactNode }) {
  const [visible, setVisible] = useState(false)
  const previousFocus = useRef<HTMLElement | null>(null)
  const timer = useRef<number | undefined>(undefined)

  useEffect(() => {
    const frame = requestAnimationFrame(() => {
      try {
        if (sessionStorage.getItem("cinebox-intro-seen")) return
        sessionStorage.setItem("cinebox-intro-seen", "1")
      } catch { /* The welcome still works when browser storage is disabled. */ }
      if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return
      previousFocus.current = document.activeElement as HTMLElement
      setVisible(true)
      timer.current = window.setTimeout(() => {
        setVisible(false)
        requestAnimationFrame(() => previousFocus.current?.focus())
      }, 5000)
    })
    return () => { cancelAnimationFrame(frame); window.clearTimeout(timer.current) }
  }, [])

  useEffect(() => {
    if (!visible) return
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => { document.body.style.overflow = overflow }
  }, [visible])

  const close = () => { window.clearTimeout(timer.current); setVisible(false); requestAnimationFrame(() => previousFocus.current?.focus()) }

  return <>
    <div inert={visible}>{children}</div>
    {visible && <div className={styles.overlay} role="dialog" aria-modal="true" aria-label="Welcome to CineBox" onKeyDown={(event) => {
      if (event.key === "Escape") close()
      if (event.key === "Tab") event.preventDefault()
    }}>
      <div className={styles.card} aria-hidden="true"><div className={styles.border} /><div className={styles.content}><div className={styles.logo}><Film size={38} strokeWidth={1.5} /><span>CineBox<span className={styles.dot}>.</span></span><i className={styles.trail} /></div><p>YOUR LIFE IN FILM</p></div><span className={styles.bottomText}>THE NEXT GREAT STORY IS YOURS</span></div>
      <button autoFocus type="button" onClick={close} className={styles.skip}>Skip intro <span>↗</span></button>
    </div>}
  </>
}
