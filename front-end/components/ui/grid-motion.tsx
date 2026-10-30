"use client";

import { useEffect, useMemo, useRef, type ReactNode } from "react";
import gsap from "gsap";

import styles from "./grid-motion.module.css";

interface GridMotionProps {
  items?: (string | ReactNode)[];
  gradientColor?: string;
}

export function GridMotion({ items = [], gradientColor = "#05070b" }: GridMotionProps) {
  const mouseXRef = useRef(0);
  const rowsRef = useRef<(HTMLDivElement | null)[]>([]);
  const combinedItems = useMemo(() => {
    const fallback = Array.from({ length: 28 }, (_, index) => `Movie ${index + 1}`);
    const source = items.length ? items : fallback;
    return Array.from({ length: 28 }, (_, index) => source[index % source.length]);
  }, [items]);

  useEffect(() => {
    mouseXRef.current = window.innerWidth / 2;
    const onMouseMove = (event: MouseEvent) => {
      mouseXRef.current = event.clientX;
    };
    const update = () => {
      const maxMove = 260;
      const progress = window.innerWidth ? mouseXRef.current / window.innerWidth : 0.5;
      rowsRef.current.forEach((row, index) => {
        if (!row) return;
        gsap.to(row, {
          x: (progress * maxMove - maxMove / 2) * (index % 2 === 0 ? 1 : -1),
          duration: 1.1 + (index % 4) * 0.16,
          ease: "power3.out",
          overwrite: "auto",
        });
      });
    };
    gsap.ticker.lagSmoothing(0);
    gsap.ticker.add(update);
    window.addEventListener("mousemove", onMouseMove);
    return () => {
      gsap.ticker.remove(update);
      window.removeEventListener("mousemove", onMouseMove);
    };
  }, []);

  return (
    <div className={styles.root} aria-hidden="true">
      <section
        className={styles.intro}
        style={{ background: `radial-gradient(circle at center, ${gradientColor} 0%, #000 72%)` }}
      >
        <div className={styles.container}>
          {Array.from({ length: 4 }, (_, rowIndex) => (
            <div
              key={rowIndex}
              className={styles.row}
              ref={(element) => {
                rowsRef.current[rowIndex] = element;
              }}
            >
              {Array.from({ length: 7 }, (_, itemIndex) => {
                const content = combinedItems[rowIndex * 7 + itemIndex];
                const isImage = typeof content === "string" && content.startsWith("http");
                return (
                  <div key={itemIndex} className={styles.item}>
                    <div className={styles.inner}>
                      {isImage ? (
                        <div
                          className={styles.image}
                          style={{ backgroundImage: `url(${content})` }}
                        />
                      ) : (
                        <div className={styles.content}>{content}</div>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
        <div className={styles.vignette} />
      </section>
    </div>
  );
}
