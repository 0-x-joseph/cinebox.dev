"use client";

import Image from "next/image";
import {
  type CSSProperties,
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";

import { cn } from "@/lib/utils";

import styles from "./drift-wall.module.css";

export interface DriftWallItem {
  image: string;
  title?: string;
  href?: string;
}

export interface DriftWallProps {
  items: DriftWallItem[];
  columns?: number;
  tileWidth?: number;
  tileHeight?: number;
  gap?: number;
  radius?: number;
  tilt?: number;
  turn?: number;
  roll?: number;
  perspective?: number;
  depth?: number;
  speed?: number;
  direction?: "up" | "down";
  variance?: number;
  parallax?: number;
  pauseOnHover?: boolean;
  lift?: number;
  fade?: number;
  dim?: number;
  grayscale?: boolean;
  overlayColor?: string;
  className?: string;
  style?: CSSProperties;
}

interface ColumnMeta {
  copyHeight: number;
  copies: number;
}

type DriftWallVars = CSSProperties & Record<`--dw-${string}`, string | number>;

const prefersReducedMotion = (): boolean =>
  typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const columnFactor = (index: number, variance: number): number => {
  const pseudo = ((index * 0.6180339887 + 0.35) % 1) * 2 - 1;
  return 1 + variance * pseudo;
};

export function DriftWall({
  items,
  columns = 6,
  tileWidth = 170,
  tileHeight = 255,
  gap = 18,
  radius = 8,
  tilt = 14,
  turn = -15,
  roll = -2,
  perspective = 1200,
  depth = 110,
  speed = 34,
  direction = "up",
  variance = 0.38,
  parallax = 0.55,
  pauseOnHover = false,
  lift = 62,
  fade = 0.62,
  dim = 0.58,
  grayscale = false,
  overlayColor = "#aaafb9",
  className,
  style,
}: DriftWallProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const planeRef = useRef<HTMLDivElement>(null);
  const trackRefs = useRef<(HTMLDivElement | null)[]>([]);
  const rafRef = useRef<number | null>(null);
  const offsetsRef = useRef<number[]>([]);
  const velocitiesRef = useRef<number[]>([]);
  const hoveredColRef = useRef<number>(-1);
  const wallHoveredRef = useRef<boolean>(false);
  const pointerRef = useRef({ x: 0, y: 0 });
  const pointerDampedRef = useRef({ x: 0, y: 0 });
  const lastTsRef = useRef<number | null>(null);

  const [containerHeight, setContainerHeight] = useState(600);
  const [activeId, setActiveId] = useState<string | null>(null);
  const activeIdRef = useRef<string | null>(null);
  const [reduced, setReduced] = useState(() => prefersReducedMotion());

  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const onChange = (event: MediaQueryListEvent) => setReduced(event.matches);

    mq.addEventListener("change", onChange);

    return () => mq.removeEventListener("change", onChange);
  }, []);

  const columnItems = useMemo<DriftWallItem[][]>(() => {
    const cols: DriftWallItem[][] = Array.from({ length: columns }, () => []);
    items.forEach((item, index) => cols[index % columns].push(item));

    return cols.map((col) => (col.length ? col : items.slice(0, 1)));
  }, [items, columns]);

  const columnMeta = useMemo<ColumnMeta[]>(() => {
    const unit = tileHeight + gap;

    return columnItems.map((col) => {
      const copyHeight = Math.max(unit, col.length * unit);
      const copies = Math.max(2, Math.ceil((containerHeight * 1.8) / copyHeight) + 1);

      return { copyHeight, copies };
    });
  }, [columnItems, tileHeight, gap, containerHeight]);

  useLayoutEffect(() => {
    if (!containerRef.current) {
      return;
    }

    const resizeObserver = new ResizeObserver(([entry]) => {
      setContainerHeight(entry.contentRect.height || 600);
    });

    resizeObserver.observe(containerRef.current);

    return () => resizeObserver.disconnect();
  }, []);

  const baseVelocities = useMemo<number[]>(() => {
    const dirSign = direction === "up" ? 1 : -1;

    return columnItems.map((_, colIndex) => {
      const altSign = colIndex % 2 === 0 ? 1 : -1;
      return speed * columnFactor(colIndex, variance) * dirSign * altSign;
    });
  }, [columnItems, speed, direction, variance]);

  useEffect(() => {
    offsetsRef.current = columnMeta.map(
      (meta, colIndex) => meta.copyHeight * ((colIndex * 0.37) % 1),
    );
    velocitiesRef.current = columnItems.map(() => 0);
  }, [columnMeta, columnItems]);

  const applyPlaneTransform = useCallback(
    (pointerX: number, pointerY: number) => {
      const plane = planeRef.current;

      if (!plane) {
        return;
      }

      plane.style.transform =
        `translate(-50%, -50%) scale(1.18) ` +
        `rotateX(${tilt + pointerY}deg) rotateY(${turn + pointerX}deg) rotateZ(${roll}deg) ` +
        `translateZ(${-depth}px)`;
    },
    [tilt, turn, roll, depth],
  );

  useEffect(() => {
    const animate = (timestamp: number) => {
      if (lastTsRef.current === null) {
        lastTsRef.current = timestamp;
      }

      const dt = Math.min(0.05, Math.max(0, timestamp - lastTsRef.current) / 1000);
      lastTsRef.current = timestamp;

      const maxTilt = parallax * 8;
      const targetX = pointerRef.current.x * maxTilt;
      const targetY = -pointerRef.current.y * maxTilt;
      const damp = 1 - Math.exp(-dt / 0.12);

      pointerDampedRef.current.x += (targetX - pointerDampedRef.current.x) * damp;
      pointerDampedRef.current.y += (targetY - pointerDampedRef.current.y) * damp;
      applyPlaneTransform(pointerDampedRef.current.x, pointerDampedRef.current.y);

      for (let colIndex = 0; colIndex < trackRefs.current.length; colIndex += 1) {
        const meta = columnMeta[colIndex];
        const track = trackRefs.current[colIndex];

        if (!meta || !track) {
          continue;
        }

        if (!reduced) {
          const paused = wallHoveredRef.current && pauseOnHover;
          const factor = paused || hoveredColRef.current === colIndex ? 0 : 1;
          const target = baseVelocities[colIndex] * factor;
          const ease = 1 - Math.exp(-dt / (target === 0 ? 0.16 : 0.28));

          velocitiesRef.current[colIndex] += (target - velocitiesRef.current[colIndex]) * ease;

          const currentOffset = offsetsRef.current[colIndex] ?? 0;
          const next = currentOffset + velocitiesRef.current[colIndex] * dt;

          offsetsRef.current[colIndex] =
            ((next % meta.copyHeight) + meta.copyHeight) % meta.copyHeight;
        }

        track.style.transform = `translate3d(0, ${-(offsetsRef.current[colIndex] ?? 0)}px, 0)`;
      }

      rafRef.current = requestAnimationFrame(animate);
    };

    rafRef.current = requestAnimationFrame(animate);

    return () => {
      if (rafRef.current) {
        cancelAnimationFrame(rafRef.current);
      }

      rafRef.current = null;
      lastTsRef.current = null;
    };
  }, [baseVelocities, columnMeta, pauseOnHover, parallax, reduced, applyPlaneTransform]);

  const release = useCallback((): void => {
    activeIdRef.current = null;
    hoveredColRef.current = -1;
    setActiveId(null);
  }, []);

  const handlePointerMove = useCallback(
    (event: React.PointerEvent<HTMLDivElement>) => {
      const rect = containerRef.current?.getBoundingClientRect();

      if (!rect) {
        return;
      }

      if (parallax > 0 && !reduced) {
        pointerRef.current = {
          x: (event.clientX - rect.left) / rect.width - 0.5,
          y: (event.clientY - rect.top) / rect.height - 0.5,
        };
      }

      const hit = document.elementFromPoint(event.clientX, event.clientY);
      const tile =
        hit && hit.closest ? (hit.closest("[data-tile-id]") as HTMLElement | null) : null;

      if (!tile) {
        return;
      }

      const id = tile.dataset.tileId ?? null;

      if (id === activeIdRef.current) {
        return;
      }

      activeIdRef.current = id;
      hoveredColRef.current = Number(tile.dataset.col);
      setActiveId(id);
    },
    [parallax, reduced],
  );

  const handlePointerLeaveWall = useCallback((): void => {
    wallHoveredRef.current = false;
    pointerRef.current = { x: 0, y: 0 };
    release();
  }, [release]);

  const cssVars = useMemo<DriftWallVars>(
    () => ({
      "--dw-tile-w": `${tileWidth}px`,
      "--dw-tile-h": `${tileHeight}px`,
      "--dw-gap": `${gap}px`,
      "--dw-radius": `${radius}px`,
      "--dw-perspective": `${perspective}px`,
      "--dw-lift": `${lift}px`,
      "--dw-dim": dim,
      "--dw-gray": grayscale ? 1 : 0,
      "--dw-overlay": overlayColor,
      "--dw-edge": `${Math.max(0, (1 - fade) * 100)}%`,
      ...style,
    }),
    [
      tileWidth,
      tileHeight,
      gap,
      radius,
      perspective,
      lift,
      dim,
      grayscale,
      overlayColor,
      fade,
      style,
    ],
  );

  return (
    <div
      ref={containerRef}
      aria-hidden="true"
      className={cn(styles.driftWall, className)}
      style={cssVars}
      onPointerMove={handlePointerMove}
      onPointerEnter={() => {
        wallHoveredRef.current = true;
      }}
      onPointerLeave={handlePointerLeaveWall}
    >
      <div ref={planeRef} className={styles.plane}>
        {columnItems.map((col, colIndex) => {
          const meta = columnMeta[colIndex];
          const copies = Array.from({ length: meta.copies });

          return (
            <div className={styles.col} key={`col-${colIndex}`}>
              <div
                className={styles.track}
                ref={(element) => {
                  trackRefs.current[colIndex] = element;
                }}
              >
                {copies.map((_, copyIndex) =>
                  col.map((item, itemIndex) => {
                    const id = `${colIndex}-${copyIndex}-${itemIndex}-${item.title ?? "movie"}`;

                    return (
                      <div
                        key={id}
                        className={cn(styles.tile, activeId === id && styles.active)}
                        data-tile-id={id}
                        data-col={colIndex}
                      >
                        <span className={styles.inner}>
                          <Image
                            className={styles.image}
                            src={item.image}
                            alt={item.title ?? ""}
                            width={342}
                            height={513}
                            loading="eager"
                            sizes="(max-width: 640px) 126px, 168px"
                            decoding="async"
                            draggable={false}
                          />
                          <span className={styles.overlay} />
                        </span>
                      </div>
                    );
                  }),
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
