"use client";

import Link from "@/components/ui/app-link";
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

export interface MediaMasonryItem {
  href: string;
  id: string;
  image: string;
  alt: string;
  height: number;
}

interface MediaMasonryProps {
  items: MediaMasonryItem[];
  onSelect?: (index: number) => void;
}

interface PositionedItem extends MediaMasonryItem {
  index: number;
  x: number;
  y: number;
  width: number;
  renderedHeight: number;
}

const columnQueries = ["(min-width: 1180px)", "(min-width: 820px)", "(min-width: 560px)"];
const columnValues = [4, 3, 2];

function useColumns() {
  const readColumns = () => {
    if (typeof window === "undefined") return 1;
    const matchIndex = columnQueries.findIndex((query) => window.matchMedia(query).matches);
    return columnValues[matchIndex] ?? 1;
  };

  const [columns, setColumns] = useState(readColumns);

  useEffect(() => {
    const update = () => setColumns(readColumns());
    const queries = columnQueries.map((query) => window.matchMedia(query));
    queries.forEach((query) => query.addEventListener("change", update));
    return () => queries.forEach((query) => query.removeEventListener("change", update));
  }, []);

  return columns;
}

export function MediaMasonry({ items, onSelect }: MediaMasonryProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  const columns = useColumns();

  useLayoutEffect(() => {
    const container = containerRef.current;
    if (!container) return;
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width));
    observer.observe(container);
    return () => observer.disconnect();
  }, []);

  const { grid, height } = useMemo(() => {
    if (!width || items.length === 0) return { grid: [], height: 0 };
    const gap = 10;
    const columnWidth = (width - gap * (columns - 1)) / columns;
    const columnHeights = new Array(columns).fill(0) as number[];

    const positioned = items.map<PositionedItem>((item, index) => {
      const column = columnHeights.indexOf(Math.min(...columnHeights));
      const renderedHeight = Math.max(230, columnWidth * item.height);
      const positionedItem = {
        ...item,
        index,
        x: column * (columnWidth + gap),
        y: columnHeights[column],
        width: columnWidth,
        renderedHeight,
      };
      columnHeights[column] += renderedHeight + gap;
      return positionedItem;
    });

    return { grid: positioned, height: Math.max(...columnHeights) - gap };
  }, [columns, items, width]);

  return (
    <div
      ref={containerRef}
      className="media-masonry"
      style={{ height }}
      aria-label="Discover media"
    >
      {grid.map((item) => (
        <div
          key={item.id}
          className="media-masonry__item"
          style={{
            transform: `translate3d(${item.x}px, ${item.y}px, 0)`,
            width: item.width,
            height: item.renderedHeight,
          }}
        >
          <Link
            href={item.href}
            aria-label={`View ${item.alt.replace(/ poster$/, "")} details`}
            onClick={() => onSelect?.(item.index)}
            className="media-masonry__poster"
          >
            <span
              className="media-masonry__image"
              style={{ backgroundImage: `url(${item.image})` }}
            />
          </Link>
        </div>
      ))}
    </div>
  );
}
