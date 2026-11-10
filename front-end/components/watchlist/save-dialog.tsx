"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useEffect, useRef, useState } from "react";
import { Check, Plus } from "lucide-react";
import { allMyLists, watchlistApi, visibilityLabels, type Watchlist } from "@/lib/watchlist-api";
import { Dialog } from "./dialog";
import { ListForm } from "./list-form";
import { useLibrary } from "./library-provider";
import type { MediaId } from "@/lib/media-api";
import { StatusSelect } from "./status-select";
import type { WatchStatus } from "@/lib/watchlist-api";
import styles from "./watchlist.module.css";

export function SaveDialog({
  mediaId,
  title,
  onClose,
}: {
  mediaId: MediaId;
  title: string;
  onClose: () => void;
}) {
  const library = useLibrary();
  const [status, setStatus] = useState<WatchStatus>("plan_to_watch");
  const [lists, setLists] = useState<Watchlist[]>([]);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [create, setCreate] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    allMyLists()
      .then(async (lists) => {
        // List detail includes all items, so membership remains correct beyond the first page.
        const details = await Promise.all(lists.map((list) => watchlistApi.detail(list.id)));
        if (!cancelled) {
          setLists(lists);
          setSelected(
            new Set(
              details
                .filter((list) => list.items.some((item) => item.media === mediaId))
                .map((list) => list.id),
            ),
          );
        }
      })
      .catch(() => {
        if (!cancelled) setError("We couldn’t load your lists. Please try again.");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [mediaId, attempt]);
  async function toggle(list: Watchlist) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await library.run(`save:${mediaId}`, () =>
        selected.has(list.id)
          ? watchlistApi.removeItem(list.id, mediaId)
          : watchlistApi.add(list.id, mediaId, status),
      );
      const fresh = await watchlistApi.detail(list.id);
      setSelected((previous) => {
        const next = new Set(previous);
        if (fresh.items.some((item) => item.media === mediaId)) next.add(list.id);
        else next.delete(list.id);
        return next;
      });
    } catch {
      setError("We couldn’t confirm that change. Refresh your lists before trying again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  if (create)
    return (
      <ListForm
        onClose={() => setCreate(false)}
        onSaved={async (list) => {
          setCreate(false);
          setLoading(true);
          setError("");
          try {
            await watchlistApi.add(list.id, mediaId, status);
            await library.refresh();
          } catch {
            setError("Your list was created, but the title wasn’t added. Try adding it below.");
          }
          setAttempt((n) => n + 1);
        }}
      />
    );
  return (
    <Dialog title="Save to a watchlist" onClose={onClose} busy={busy}>
      <p className={styles.muted}>{title}</p>
      <StatusSelect value={status} onChange={setStatus} disabled={busy || loading} />
      {loading ? (
        <p role="status" className={styles.empty}>
          Loading your lists…
        </p>
      ) : (
        <div className={styles.saveLists}>
          {lists.map((list) => (
            <button
              key={list.id}
              type="button"
              disabled={busy || !!error}
              aria-pressed={selected.has(list.id)}
              onClick={() => void toggle(list)}
            >
              <span>
                <strong>{list.name}</strong>
                <small>
                  {visibilityLabels[list.visibility]}
                  {list.is_default ? " · Default" : ""}
                </small>
              </span>
              <span className={styles.checkbox}>
                {selected.has(list.id) && <Check size={16} />}
              </span>
            </button>
          ))}
        </div>
      )}
      {!loading && !lists.length && !error && (
        <p className={styles.empty}>Create your first collection. Make it yours.</p>
      )}
      {error && (
        <FeedbackAlert tone="error">
          {error}
          <button
            className={styles.secondary}
            disabled={busy}
            onClick={() => {
              setError("");
              setLoading(true);
              setAttempt((n) => n + 1);
            }}
          >
            Refresh lists
          </button>
        </FeedbackAlert>
      )}
      <div className={styles.formActions}>
        <button className={styles.secondary} disabled={busy} onClick={() => setCreate(true)}>
          <Plus size={16} /> New watchlist
        </button>
        <button className={styles.primary} disabled={busy} onClick={onClose}>
          Done
        </button>
      </div>
    </Dialog>
  );
}
