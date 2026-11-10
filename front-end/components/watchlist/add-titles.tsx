"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { Check, Plus, Search } from "lucide-react";
import { mediaApi, type MediaItem } from "@/lib/media-api";
import { resolveMediaId, watchlistApi } from "@/lib/watchlist-api";
import { Dialog } from "./dialog";
import { mediaKey, useLibrary } from "./library-provider";
import { StatusSelect } from "./status-select";
import type { WatchStatus } from "@/lib/watchlist-api";
import styles from "./watchlist.module.css";

export function AddTitles({ listId, onClose }: { listId: number; onClose: () => void }) {
  const library = useLibrary();
  const [status, setStatus] = useState<WatchStatus>("plan_to_watch");
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [items, setItems] = useState<MediaItem[]>([]);
  const [added, setAdded] = useState(new Set<string>());
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [error, setError] = useState("");
  const [page, setPage] = useState(1);
  const [pages, setPages] = useState(1);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    watchlistApi
      .detail(listId)
      .then((list) => {
        if (!cancelled)
          setAdded(new Set(list.items.map((item) => `${item.media_type}:${item.media_tmdb_id}`)));
      })
      .catch(() => {
        if (!cancelled)
          setError("Existing titles couldn’t load. Adding a title again won’t create a duplicate.");
      });
    return () => {
      cancelled = true;
    };
  }, [listId]);
  useEffect(() => {
    if (!search) return;
    let cancelled = false;
    mediaApi
      .search(search, { page })
      .then((result) => {
        if (!cancelled) {
          setItems(result.results);
          setPages(result.total_pages);
        }
      })
      .catch(() => {
        if (!cancelled) setError("Search couldn’t load. Try again.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [search, page, attempt]);
  function submit(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    setSearch(query.trim());
    setPage(1);
    setError("");
    setLoading(true);
    setAttempt((n) => n + 1);
  }
  async function add(media: MediaItem) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const id = await resolveMediaId(media);
      await watchlistApi.add(listId, id, status);
      await library.refresh();
      setAdded((previous) => new Set([...previous, mediaKey(media)]));
    } catch {
      setError("This title couldn’t be added. Please try again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <Dialog title="Find your next great watch" onClose={onClose} busy={busy}>
      <StatusSelect value={status} onChange={setStatus} disabled={busy} />
      <form className={styles.search} onSubmit={submit}>
        <Search size={16} />
        <input
          aria-label="Search movies and series"
          placeholder="Search movies and series…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
        <button aria-label="Find titles" disabled={busy || !query.trim()}>
          <Search size={17} />
        </button>
      </form>
      {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
      {loading ? (
        <p role="status" className={styles.empty}>
          Looking for your next watch…
        </p>
      ) : (
        <div className={styles.saveLists}>
          {items.map((item) => (
            <button
              key={mediaKey(item)}
              disabled={busy || added.has(mediaKey(item))}
              onClick={() => void add(item)}
              aria-label={`${added.has(mediaKey(item)) ? "Added" : "Add"} ${item.title}`}
            >
              <span>
                <strong>{item.title}</strong>
                <small>
                  {item.media_type === "tv" ? "TV series" : "Movie"}
                  {item.release_date ? ` · ${item.release_date.slice(0, 4)}` : ""}
                </small>
              </span>
              {added.has(mediaKey(item)) ? <Check size={18} /> : <Plus size={18} />}
            </button>
          ))}
        </div>
      )}
      {!loading && !items.length && (
        <p className={styles.empty}>
          {search
            ? "No matching titles. Try another search."
            : "Search for a film or series to add it directly to this collection."}
        </p>
      )}
      {!loading && pages > 1 && (
        <div className={styles.formActions}>
          <button
            disabled={page === 1 || busy}
            className={styles.secondary}
            onClick={() => {
              setLoading(true);
              setPage((n) => n - 1);
            }}
          >
            Previous
          </button>
          <button
            disabled={page >= pages || busy}
            className={styles.secondary}
            onClick={() => {
              setLoading(true);
              setPage((n) => n + 1);
            }}
          >
            Next results
          </button>
        </div>
      )}
      <div className={styles.formActions}>
        <button className={styles.primary} disabled={busy} onClick={onClose}>
          Done
        </button>
      </div>
    </Dialog>
  );
}
