"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import Link from "@/components/ui/app-link";
import { Star } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { getSession } from "@/lib/auth-session";
import type { MediaDetail } from "@/lib/media-api";
import { mediaRatingsApi } from "@/lib/media-ratings-api";
import { ProfileError } from "@/lib/users-api";

type RatingState = { status: "loading" | "guest" | "ready" | "error"; rate: number | null };
export function PersonalRating({ media }: { media: MediaDetail }) {
  const [state, setState] = useState<RatingState>({ status: "loading", rate: null });
  const [draft, setDraft] = useState(5);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const generation = useRef(0);
  const locked = useRef(false);
  useEffect(() => {
    let active = true;
    const invalidate = () => {
      generation.current++;
    };
    async function load() {
      const version = ++generation.current;
      setState({ status: "loading", rate: null });
      setMessage("");
      setError("");
      locked.current = false;
      setSaving(false);
      try {
        const user = await getSession();
        if (!active || version !== generation.current) return;
        if (!user) {
          setState({ status: "guest", rate: null });
          return;
        }
        const rating = await mediaRatingsApi.get(media.id);
        if (!active || version !== generation.current) return;
        setState({ status: "ready", rate: rating?.rate ?? null });
        setDraft(rating?.rate ?? 5);
      } catch (caught) {
        if (!active || version !== generation.current) return;
        setState({
          status: caught instanceof ProfileError && caught.status === 401 ? "guest" : "error",
          rate: null,
        });
      }
    }
    const start = window.setTimeout(() => void load(), 0);
    const refresh = () => {
      void load();
    };
    const storage = (event: StorageEvent) => {
      if (event.key === "auth-session-event" || event.key === null) refresh();
    };
    window.addEventListener("auth-session-changed", refresh);
    window.addEventListener("storage", storage);
    return () => {
      active = false;
      invalidate();
      clearTimeout(start);
      window.removeEventListener("auth-session-changed", refresh);
      window.removeEventListener("storage", storage);
    };
  }, [media.id, revision]);
  async function save(remove = false) {
    if (locked.current || state.status !== "ready") return;
    locked.current = true;
    setSaving(true);
    setError("");
    setMessage("");
    const version = generation.current;
    try {
      const rating = remove
        ? (await mediaRatingsApi.remove(media.id), { rate: null })
        : await mediaRatingsApi.save(media.id, draft);
      if (version !== generation.current) return;
      setState({ status: "ready", rate: rating.rate });
      setMessage(remove ? "Your rating was removed." : "Your rating was saved.");
      window.dispatchEvent(new Event("ratings-changed"));
    } catch (caught) {
      if (version !== generation.current) return;
      if (caught instanceof ProfileError && caught.status === 401)
        setState({ status: "guest", rate: null });
      else setError("Your rating couldn’t be updated. Please try again.");
    } finally {
      if (version === generation.current) {
        locked.current = false;
        setSaving(false);
      }
    }
  }
  return (
    <section aria-label="Your rating" className="border-b border-white/10 py-5">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.18em] text-white/55">
        Your rating
      </h2>
      {state.status === "loading" ? (
        <p role="status" className="mt-3 text-sm text-white/60">
          Loading your rating…
        </p>
      ) : state.status === "guest" ? (
        <Link
          className="mt-2 inline-flex min-h-11 items-center text-sm text-[#45f0d0]"
          href={`/login?next=${encodeURIComponent(`/media/${media.media_type}/${media.tmdb_id}`)}`}
        >
          Sign in to rate this {media.media_type === "tv" ? "series" : "movie"}
        </Link>
      ) : state.status === "error" ? (
        <div className="mt-3 text-sm">
          <FeedbackAlert tone="error">Your rating couldn’t load.</FeedbackAlert>
          <button
            className="min-h-11 text-[#45f0d0] underline"
            onClick={() => setRevision((value) => value + 1)}
          >
            Retry rating
          </button>
        </div>
      ) : (
        <>
          <p className="mt-3 flex items-center gap-3">
            <Star
              size={20}
              className={state.rate === null ? "text-white/30" : "fill-amber-300 text-amber-300"}
            />
            <span className="text-2xl tabular-nums">
              {state.rate ?? "—"}
              <span className="ml-1 text-sm text-white/50">/ 5</span>
            </span>
          </p>
          {state.rate === null && (
            <p className="mt-2 text-xs text-white/60">You haven’t rated this title yet.</p>
          )}
          <form
            className="mt-4"
            onSubmit={(event) => {
              event.preventDefault();
              void save();
            }}
          >
            <fieldset disabled={saving}>
              <legend className="text-xs text-white/65">Choose your rating</legend>
              <div className="mt-2 flex" role="radiogroup" aria-label="Your score">
                {[1, 2, 3, 4, 5].map((score) => (
                  <label
                    key={score}
                    className="relative flex min-h-11 min-w-0 flex-1 cursor-pointer items-center justify-center rounded focus-within:outline-2 focus-within:outline-[#45f0d0]"
                  >
                    <input
                      type="radio"
                      name="personal-rating"
                      value={score}
                      checked={draft === score}
                      onChange={() => setDraft(score)}
                      aria-label={`${score} ${score === 1 ? "star" : "stars"}`}
                      className="absolute inset-0 z-10 h-full w-full cursor-pointer opacity-0"
                    />
                    <Star
                      aria-hidden
                      size={25}
                      className={score <= draft ? "fill-amber-300 text-amber-300" : "text-white/35"}
                    />
                  </label>
                ))}
              </div>
              <p className="mt-1 text-xs text-white/60" aria-live="polite">
                {draft} / 5
              </p>
            </fieldset>
            <button
              disabled={
                saving || !Number.isFinite(draft) || draft < 1 || draft > 5 || draft === state.rate
              }
              className="mt-3 min-h-11 w-full rounded bg-[#45f0d0] px-3 text-sm font-semibold text-black disabled:opacity-40"
            >
              {saving ? "Saving…" : state.rate === null ? "Save rating" : "Update rating"}
            </button>
          </form>
          {state.rate !== null && (
            <button
              type="button"
              disabled={saving}
              onClick={() => void save(true)}
              className="mt-2 min-h-11 w-full rounded border border-white/15 text-sm disabled:opacity-40"
            >
              Remove rating
            </button>
          )}
          {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
          <p role="status" className="mt-2 text-xs text-[#45f0d0]">
            {message}
          </p>
        </>
      )}
    </section>
  );
}
