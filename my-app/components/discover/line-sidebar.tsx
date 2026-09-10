"use client"

import { useCallback, useEffect, useRef, type CSSProperties } from "react"

type Falloff = "linear" | "smooth" | "sharp"

interface LineSidebarProps {
  items: string[]
  activeIndex: number
  onItemClick: (index: number, label: string) => void
  accentColor?: string
  textColor?: string
  markerColor?: string
  proximityRadius?: number
  maxShift?: number
  falloff?: Falloff
  markerLength?: number
  itemGap?: number
  fontSize?: number
  smoothing?: number
}

const curves: Record<Falloff, (proximity: number) => number> = {
  linear: (proximity) => proximity,
  smooth: (proximity) => proximity * proximity * (3 - 2 * proximity),
  sharp: (proximity) => proximity * proximity * proximity,
}

export function LineSidebar({
  items,
  activeIndex,
  onItemClick,
  accentColor = "#45f0d0",
  textColor = "#737b83",
  markerColor = "#343a40",
  proximityRadius = 92,
  maxShift = 22,
  falloff = "smooth",
  markerLength = 44,
  itemGap = 22,
  fontSize = 1,
  smoothing = 110,
}: LineSidebarProps) {
  const listRef = useRef<HTMLUListElement>(null)
  const itemRefs = useRef<(HTMLLIElement | null)[]>([])
  const targetsRef = useRef<number[]>([])
  const currentRef = useRef<number[]>([])
  const frameRef = useRef<number | null>(null)
  const activeRef = useRef(activeIndex)

  const startLoop = useCallback(() => {
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current)
    let lastFrame = performance.now()

    function step(now: number) {
      const elapsed = Math.min((now - lastFrame) / 1000, 0.05)
      const amount = 1 - Math.exp(-elapsed / Math.max(smoothing / 1000, 0.001))
      let moving = false

      itemRefs.current.forEach((element, index) => {
        if (!element) return
        const target = Math.max(targetsRef.current[index] || 0, activeRef.current === index ? 1 : 0)
        const current = currentRef.current[index] || 0
        const next = current + (target - current) * amount
        const value = Math.abs(target - next) < 0.0015 ? target : next
        currentRef.current[index] = value
        element.style.setProperty("--line-effect", value.toFixed(4))
        if (value !== target) moving = true
      })

      lastFrame = now
      frameRef.current = moving ? requestAnimationFrame(step) : null
    }

    frameRef.current = requestAnimationFrame(step)
  }, [smoothing])

  useEffect(() => {
    activeRef.current = activeIndex
    startLoop()
  }, [activeIndex, startLoop])

  useEffect(() => () => {
    if (frameRef.current !== null) cancelAnimationFrame(frameRef.current)
  }, [])

  const handlePointerMove = (event: React.PointerEvent<HTMLUListElement>) => {
    const list = listRef.current
    if (!list) return
    const pointerY = event.clientY - list.getBoundingClientRect().top
    const curve = curves[falloff]

    itemRefs.current.forEach((element, index) => {
      if (!element) return
      const distance = Math.abs(pointerY - (element.offsetTop + element.offsetHeight / 2))
      targetsRef.current[index] = curve(Math.max(0, 1 - distance / proximityRadius))
    })
    startLoop()
  }

  const style = {
    "--line-accent": accentColor,
    "--line-text": textColor,
    "--line-marker": markerColor,
    "--line-length": `${markerLength}px`,
    "--line-shift": `${maxShift}px`,
    "--line-gap": `${itemGap}px`,
    "--line-font-size": `${fontSize}rem`,
  } as CSSProperties

  return (
    <nav className="discover-line-sidebar" style={style} aria-label="Media type">
      <ul
        ref={listRef}
        className="discover-line-sidebar__list"
        onPointerMove={handlePointerMove}
        onPointerLeave={() => {
          targetsRef.current = items.map(() => 0)
          startLoop()
        }}
      >
        {items.map((label, index) => (
          <li
            key={label}
            ref={(element) => { itemRefs.current[index] = element }}
            className="discover-line-sidebar__item"
          >
            <span className="discover-line-sidebar__marker" aria-hidden="true" />
            <button
              type="button"
              aria-current={activeIndex === index ? "page" : undefined}
              onClick={() => onItemClick(index, label)}
            >
              <span>{String(index + 1).padStart(2, "0")}</span>
              {label}
            </button>
          </li>
        ))}
      </ul>
    </nav>
  )
}
