"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import type { MediaItem } from "@/lib/media-api";
import { resolveMediaId, watchlistApi, type Page, type Watchlist } from "@/lib/watchlist-api";
import { collectionText, collectionCreator } from "@/lib/collection-text";
import { WatchlistArtwork } from "./watchlist-artwork";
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
        .then((id) => watchlistApi.byMedia(id, page))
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
      <h2 id="media-collections-title" className="mb-5 text-2xl font-semibold">
        Watchlisted
      </h2>
      <p className={styles.muted}>Collections that include {media.title}.</p>
      {error ? (
        <div role="alert" className={styles.error}>
          {error} <button onClick={() => setAttempt((value) => value + 1)}>Try again</button>
        </div>
      ) : !data ? (
        <p role="status">Loading collections…</p>
      ) : data.results.length === 0 ? (
        <p className={styles.muted}>No collections are available to you for this title yet.</p>
      ) : (
        <div className={styles.grid}>
          {data.results.map((list) => (
            <Link key={list.id} className={styles.listCard} href={`/watchlists/${list.id}`}>
              <WatchlistArtwork list={list} />
              <div className={styles.listBody}>
                <h3>{collectionText(list.name)}</h3>
                <p>{collectionCreator(list.owner_username)}</p>
                <span>{list.item_count ?? "—"} titles · Open collection ↗</span>
              </div>
            </Link>
          ))}
        </div>
      )}
      {data && (data.next || page > 1) && (
        <div className={styles.more}>
          <button
            className={styles.secondary}
            disabled={page === 1}
            onClick={() => setPage((value) => value - 1)}
          >
            Previous collections
          </button>
          <span>Page {page}</span>
          <button
            className={styles.secondary}
            disabled={!data.next}
            onClick={() => setPage((value) => value + 1)}
          >
            Next collections
          </button>
        </div>
      )}
    </section>
  );
}
