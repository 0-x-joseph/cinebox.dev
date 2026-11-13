"use client";

import { useEffect, useState } from "react";
import type { MediaItem } from "@/lib/media-api";
import { resolveMediaId, watchlistApi, type Page, type Watchlist } from "@/lib/watchlist-api";
import {
  WatchlistedCollections,
  WatchlistedCollectionsSkeleton,
} from "@/components/ui/watchlisted-collections";
import { Layers3 } from "lucide-react";
import { useWatchlistRevision } from "./use-watchlist-revision";
import styles from "./watchlist.module.css";

export function MediaCollections({ media }: { media: MediaItem }) {
  const revision = useWatchlistRevision();
  return <CollectionsPage key={`${media.id}:${revision}`} media={media} />;
}

function CollectionsPage({ media }: { media: MediaItem }) {
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [data, setData] = useState<Page<Watchlist> | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    const frame = requestAnimationFrame(() => {
      setData(null);
      setError("");
      resolveMediaId(media)
        .then((id) => watchlistApi.byMedia(id, page, 5))
        .then((result) => {
          if (active) setData(result);
        })
        .catch((caught) => {
          if (active)
            setError(caught instanceof Error ? caught.message : "Collections couldn’t load.");
        });
    });
    return () => {
      cancelAnimationFrame(frame);
      active = false;
    };
  }, [media, page, attempt]);
  return (
    <section
      className="mt-12 border-t border-white/10 pt-8"
      aria-labelledby="media-collections-title"
    >
      <div className={styles.collectionsHeader}>
        <div>
          <p className={styles.collectionsEyebrow}>Your saved worlds</p>
          <h2 id="media-collections-title">Watchlisted collections</h2>
          <p className={styles.muted}>Collections that include {media.title}.</p>
        </div>
        {data && data.count > 0 && (
          <span className={styles.collectionsCount}>{data.count} total</span>
        )}
      </div>
      {error ? (
        <div className={styles.collectionsError} role="alert">
          <span>{error}</span>
          <button onClick={() => setAttempt((value) => value + 1)}>Try again</button>
        </div>
      ) : !data ? (
        <WatchlistedCollectionsSkeleton />
      ) : data.results.length === 0 ? (
        <div className={styles.collectionsEmpty}>
          <Layers3 size={28} aria-hidden="true" />
          <h3>No watchlisted collections yet</h3>
          <p>Save this title to a collection and it will appear here.</p>
        </div>
      ) : (
        <WatchlistedCollections collections={data.results} />
      )}
      {data && (data.next || page > 1) && (
        <div className={styles.collectionsPagination} aria-label="Collection pagination">
          <button
            className={styles.secondary}
            disabled={page === 1}
            onClick={() => setPage((value) => value - 1)}
          >
            Previous
          </button>
          <span aria-live="polite">Page {page}</span>
          <button
            className={styles.secondary}
            disabled={!data.next}
            onClick={() => setPage((value) => value + 1)}
          >
            Next
          </button>
        </div>
      )}
    </section>
  );
}
