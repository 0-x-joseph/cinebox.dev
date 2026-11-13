"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { Bookmark, ThumbsDown, ThumbsUp } from "lucide-react";
import { useRef, useState } from "react";
import Link from "@/components/ui/app-link";
import type { MediaItem, MediaId } from "@/lib/media-api";
import { toggleReaction } from "@/lib/library-api";
import { resolveMediaId } from "@/lib/watchlist-api";
import { libraryEntry, mediaKey, useLibrary } from "./library-provider";
import { SaveDialog } from "./save-dialog";
import { Dialog } from "./dialog";
import styles from "./watchlist.module.css";

export function MediaActions({ media }: { media: MediaItem }) {
  const library = useLibrary();
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [dialog, setDialog] = useState<MediaId | null>(null);
  const [guest, setGuest] = useState(false);
  const saved = libraryEntry(library.data?.saved, media);
  const reaction = libraryEntry(library.data?.reactions, media)?.value ?? null;
  const active = library.state === "ready";
  async function act(kind: "save" | "like" | "dislike") {
    if (lock.current) return;
    if (library.state === "guest") {
      setGuest(true);
      return;
    }
    if (!active) {
      await library.refresh();
      return;
    }
    lock.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const id = saved?.media_id ?? (await resolveMediaId(media));
      if (kind === "save") {
        setDialog(id);
        return;
      }
      await library.run(mediaKey(media), async () => {
        await toggleReaction(id, kind);
      });
      setMessage("Your preference was updated.");
    } catch {
      setError("We couldn’t confirm that change. Refresh your library before trying again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <div className={styles.movieActions}>
      <div className={styles.actionRow} aria-label={`Actions for ${media.title}`}>
        {(["like", "dislike", "save"] as const).map((kind) => {
          const Icon = kind === "like" ? ThumbsUp : kind === "dislike" ? ThumbsDown : Bookmark;
          const selected = kind === "save" ? !!saved : kind === reaction;
          const label =
            kind === "save" ? (saved ? "Saved" : "Save") : kind === "like" ? "Like" : "Dislike";
          return (
            <button
              key={kind}
              type="button"
              title={`${label} ${media.title}`}
              aria-label={`${label} ${media.title}`}
              aria-pressed={selected}
              aria-haspopup={kind === "save" ? "dialog" : undefined}
              disabled={busy || library.state === "loading" || !!error}
              onClick={() => void act(kind)}
            >
              <Icon size={18} fill={selected ? "currentColor" : "none"} />
              <span>{label}</span>
            </button>
          );
        })}
      </div>
      {(error || library.state === "error") && (
        <FeedbackAlert tone="error">
          {error || "Your library couldn’t load."}{" "}
          <button
            onClick={async () => {
              await library.refresh();
              setError("");
            }}
          >
            Refresh
          </button>
        </FeedbackAlert>
      )}
      <FeedbackAlert tone="success">{message}</FeedbackAlert>
      {dialog !== null && (
        <SaveDialog mediaId={dialog} title={media.title} onClose={() => setDialog(null)} />
      )}
      {guest && (
        <Dialog title="Keep your next great watch close." onClose={() => setGuest(false)}>
          <p className={styles.muted}>
            Sign in to save titles, create watchlists and remember what you like.
          </p>
          <Link
            className={styles.primary}
            href={`/login?next=${encodeURIComponent(`/media/${media.media_type}/${media.tmdb_id}`)}`}
          >
            Sign in to continue
          </Link>
        </Dialog>
      )}
    </div>
  );
}
