"use client";

import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";

import { cn } from "@/lib/utils";

import styles from "./option-wheel.module.css";

type Side = "left" | "right";

export interface OptionWheelProps {
  items: string[];
  defaultSelected?: number;
  onChange?: (index: number, item: string) => void;
  textColor?: string;
  activeColor?: string;
  side?: Side;
  fontSize?: number;
  spacing?: number;
  curve?: number;
  tilt?: number;
  blur?: number;
  fade?: number;
  minOpacity?: number;
  smoothing?: number;
  inset?: number;
  loop?: boolean;
  draggable?: boolean;
  className?: string;
}

interface WheelConfig {
  count: number;
  items: string[];
  rowH: number;
  curve: number;
  tilt: number;
  blur: number;
  fade: number;
  minOpacity: number;
  side: Side;
  loop: boolean;
  smoothing: number;
  draggable: boolean;
}

type OptionWheelVars = CSSProperties & Record<`--ow-${string}`, string | number>;

const getNearestIndex = (value: number, count: number) =>
  count > 0 ? ((Math.round(value) % count) + count) % count : 0;

export function OptionWheel({
  items,
  defaultSelected = 0,
  onChange,
  textColor = "#94a3b8",
  activeColor = "#45f0d0",
  side = "left",
  fontSize = 2.35,
  spacing = 1.25,
  curve = 1,
  tilt = 6,
  blur = 1.4,
  fade = 0.27,
  minOpacity = 0.12,
  smoothing = 180,
  inset = 24,
  loop = true,
  draggable = true,
  className,
}: OptionWheelProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const itemRefs = useRef<(HTMLDivElement | null)[]>([]);
  const posRef = useRef(defaultSelected);
  const targetRef = useRef(defaultSelected);
  const rafRef = useRef<number | null>(null);
  const lastRef = useRef(0);
  const wheelTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const dragRef = useRef<{ y: number; start: number; id: number } | null>(null);
  const dragMovedRef = useRef(false);
  const selectedRef = useRef(defaultSelected);
  const onChangeRef = useRef(onChange);
  const [selectedIndex, setSelectedIndex] = useState(defaultSelected);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    onChangeRef.current = onChange;
  }, [onChange]);

  const config = useMemo<WheelConfig>(
    () => ({
      count: items.length,
      items,
      rowH: Math.max(fontSize * spacing * 16, 1),
      curve,
      tilt,
      blur,
      fade,
      minOpacity,
      side,
      loop,
      smoothing,
      draggable,
    }),
    [
      items,
      fontSize,
      spacing,
      curve,
      tilt,
      blur,
      fade,
      minOpacity,
      side,
      loop,
      smoothing,
      draggable,
    ],
  );
  const configRef = useRef(config);

  useEffect(() => {
    configRef.current = config;
  }, [config]);

  const runFrame = useCallback(function animateFrame(now: number) {
    const dt = Math.min((now - lastRef.current) / 1000, 0.05);
    lastRef.current = now;

    const cfg = configRef.current;
    const tau = Math.max(cfg.smoothing, 1) / 1000;
    const k = 1 - Math.exp(-dt / tau);
    const target = targetRef.current;
    const current = posRef.current;
    let next = current + (target - current) * k;
    const settled = Math.abs(target - next) < 0.001;

    if (settled) {
      next = target;
    }

    posRef.current = next;

    const tiltRad = (cfg.tilt * Math.PI) / 180;
    const radius = tiltRad > 0.0005 ? cfg.rowH / tiltRad : 0;
    const mirror = cfg.side === "right" ? -1 : 1;

    for (let index = 0; index < cfg.count; index += 1) {
      const element = itemRefs.current[index];

      if (!element) {
        continue;
      }

      let distanceFromActive = index - next;

      if (cfg.loop && cfg.count > 1) {
        distanceFromActive = ((distanceFromActive % cfg.count) + cfg.count) % cfg.count;

        if (distanceFromActive > cfg.count / 2) {
          distanceFromActive -= cfg.count;
        }
      }

      const distance = Math.abs(distanceFromActive);
      let x = 0;
      let y = distanceFromActive * cfg.rowH;
      let rotation = 0;

      if (radius > 0) {
        const angle = Math.max(-Math.PI / 2, Math.min(Math.PI / 2, distanceFromActive * tiltRad));

        y = radius * Math.sin(angle);
        x = -mirror * radius * (1 - Math.cos(angle)) * cfg.curve;
        rotation = (mirror * angle * 180) / Math.PI;
      }

      element.style.transform = `translate(${x.toFixed(2)}px, calc(${y.toFixed(2)}px - 50%)) rotate(${rotation.toFixed(3)}deg)`;
      element.style.opacity = String(Math.max(cfg.minOpacity, 1 - distance * cfg.fade));
      element.style.filter = cfg.blur > 0 ? `blur(${(distance * cfg.blur).toFixed(2)}px)` : "none";
      element.style.setProperty("--ow-p", Math.max(0, 1 - Math.min(distance, 1)).toFixed(4));
    }

    rafRef.current = settled ? null : requestAnimationFrame(animateFrame);
  }, []);

  const startLoop = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current);
    }

    lastRef.current = performance.now();
    rafRef.current = requestAnimationFrame(runFrame);
  }, [runFrame]);

  const applyTarget = useCallback(
    (value: number, snap: boolean) => {
      const cfg = configRef.current;

      if (cfg.count === 0) {
        return;
      }

      let nextValue = value;

      if (!cfg.loop) {
        nextValue = Math.min(Math.max(nextValue, 0), Math.max(cfg.count - 1, 0));
      }

      if (snap) {
        nextValue = Math.round(nextValue);
      }

      targetRef.current = nextValue;

      const nextIndex = getNearestIndex(nextValue, cfg.count);

      if (nextIndex !== selectedRef.current) {
        selectedRef.current = nextIndex;
        setSelectedIndex(nextIndex);
        onChangeRef.current?.(nextIndex, cfg.items[nextIndex]);
      }

      startLoop();
    },
    [startLoop],
  );

  useEffect(() => {
    applyTarget(targetRef.current, false);
  }, [config, applyTarget]);

  useEffect(() => {
    const element = rootRef.current;

    if (!element) {
      return;
    }

    const onWheel = (event: WheelEvent) => {
      // Vertical gestures always belong to the page, even over this selector.
      if (Math.abs(event.deltaX) <= Math.abs(event.deltaY)) return;
      event.preventDefault();

      const cfg = configRef.current;
      const delta = event.deltaMode === 1 ? event.deltaX * 24 : event.deltaX;
      const step = Math.max(-1, Math.min(1, delta / cfg.rowH));

      applyTarget(targetRef.current + step, false);

      if (wheelTimerRef.current) {
        clearTimeout(wheelTimerRef.current);
      }

      wheelTimerRef.current = setTimeout(() => applyTarget(targetRef.current, true), 140);
    };

    element.addEventListener("wheel", onWheel, { passive: false });

    return () => {
      element.removeEventListener("wheel", onWheel);

      if (wheelTimerRef.current) {
        clearTimeout(wheelTimerRef.current);
      }
    };
  }, [applyTarget]);

  useEffect(
    () => () => {
      if (rafRef.current !== null) {
        cancelAnimationFrame(rafRef.current);
      }
    },
    [],
  );

  const handlePointerDown = useCallback((event: React.PointerEvent<HTMLDivElement>) => {
    if (!configRef.current.draggable) {
      return;
    }

    dragRef.current = { y: event.clientY, start: targetRef.current, id: event.pointerId };
    dragMovedRef.current = false;
    setIsDragging(true);
  }, []);

  const handlePointerMove = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      const drag = dragRef.current;

      if (!drag) {
        return;
      }

      const dy = event.clientY - drag.y;

      if (!dragMovedRef.current && Math.abs(dy) > 4) {
        dragMovedRef.current = true;
        rootRef.current?.setPointerCapture(drag.id);
      }

      if (dragMovedRef.current) {
        applyTarget(drag.start - dy / configRef.current.rowH, false);
      }
    },
    [applyTarget],
  );

  const handlePointerEnd = useCallback(() => {
    if (!dragRef.current) {
      return;
    }

    dragRef.current = null;
    setIsDragging(false);

    if (dragMovedRef.current) {
      applyTarget(targetRef.current, true);
    }
  }, [applyTarget]);

  const handleItemClick = useCallback(
    (index: number) => {
      if (dragMovedRef.current) {
        return;
      }

      const cfg = configRef.current;
      const current = targetRef.current;
      let distance = index - (((current % cfg.count) + cfg.count) % cfg.count);

      if (cfg.loop && cfg.count > 1) {
        if (distance > cfg.count / 2) {
          distance -= cfg.count;
        } else if (distance < -cfg.count / 2) {
          distance += cfg.count;
        }
      }

      applyTarget(current + distance, true);
    },
    [applyTarget],
  );

  const handleKeyDown = useCallback(
    (event: React.KeyboardEvent<HTMLDivElement>) => {
      let delta: number | null = null;

      if (event.key === "ArrowUp" || event.key === "ArrowLeft") {
        delta = -1;
      } else if (event.key === "ArrowDown" || event.key === "ArrowRight") {
        delta = 1;
      }

      if (delta === null) {
        return;
      }

      event.preventDefault();
      applyTarget(Math.round(targetRef.current) + delta, true);
    },
    [applyTarget],
  );

  return (
    <div
      ref={rootRef}
      role="listbox"
      tabIndex={0}
      aria-label="Movie type selector"
      className={cn(
        styles.optionWheel,
        side === "right" && styles.right,
        isDragging && styles.dragging,
        className,
      )}
      style={
        {
          "--ow-text-color": textColor,
          "--ow-active-color": activeColor,
          "--ow-font-size": `${fontSize}rem`,
          "--ow-inset": `${inset}px`,
        } as OptionWheelVars
      }
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerEnd}
      onPointerCancel={handlePointerEnd}
      onKeyDown={handleKeyDown}
    >
      {items.map((label, index) => (
        <div
          key={`${label}-${index}`}
          ref={(element) => {
            itemRefs.current[index] = element;
          }}
          role="option"
          aria-selected={selectedIndex === index}
          className={cn(styles.item, selectedIndex === index && styles.selected)}
          onClick={() => handleItemClick(index)}
        >
          {label}
        </div>
      ))}
    </div>
  );
}
