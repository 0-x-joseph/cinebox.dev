"use client";

import { useEffect, useState } from "react";
import { watchlistRefreshEvents } from "@/lib/watchlist-events";

export function useWatchlistRevision() {
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const refresh = () => setRevision((value) => value + 1);
    for (const event of watchlistRefreshEvents) window.addEventListener(event, refresh);
    return () => {
      for (const event of watchlistRefreshEvents) window.removeEventListener(event, refresh);
    };
  }, []);
  return revision;
}
