"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "@/components/ui/app-link";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { communityApi, mediaHref, type RatingSummary } from "@/lib/community-api";
import { mediaRatingsApi, type MediaRating } from "@/lib/media-ratings-api";
import { mediaApi, type MediaItem } from "@/lib/media-api";
import { resolveMediaId } from "@/lib/watchlist-api";

export function MyRatings() {
  const [ratings, setRatings] = useState<MediaRating[]>([]);
  const [summary, setSummary] = useState<RatingSummary | null>(null);
  const [drafts, setDrafts] = useState<Record<string, { title: string; rate: number }>>({});
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<MediaItem[]>([]);
  const [searched, setSearched] = useState(false);
  const [searching, setSearching] = useState(false);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [revision, setRevision] = useState(0);
  const lock = useRef(false);
  const searchVersion = useRef(0);
  useEffect(() => {
    let active = true;
    const invalidateSearch = () => {
      searchVersion.current++;
    };
    Promise.all([communityApi.ratings(), communityApi.summary()])
      .then(([items, totals]) => {
        if (active) {
          setRatings(items.filter((item) => item.rate !== null));
          setSummary(totals);
          setError("");
        }
      })
      .catch(() => {
        if (active) setError("Couldn’t load your ratings.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      invalidateSearch();
    };
  }, [revision]);
  async function search(event: FormEvent) {
    event.preventDefault();
    if (!query.trim()) return;
    const version = ++searchVersion.current;
    setSearching(true);
    setError("");
    setSearched(false);
    try {
      const page = await mediaApi.search(query.trim());
      if (version === searchVersion.current) {
        setResults(page.results);
        setSearched(true);
      }
    } catch {
      if (version === searchVersion.current) setError("Couldn’t search titles. Please try again.");
    } finally {
      if (version === searchVersion.current) setSearching(false);
    }
  }
  async function add(item: MediaItem) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const id = String(await resolveMediaId(item));
      setDrafts((current) => ({
        ...current,
        [id]: current[id] ?? {
          title: item.title,
          rate: ratings.find((row) => row.media === id)?.rate ?? 5,
        },
      }));
      setMessage(`${item.title} added to your rating changes.`);
    } catch {
      setError("Couldn’t prepare this title for rating. Please try again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function save(remove?: string) {
    if (lock.current) return;
    const changes = Object.entries(drafts).map(([media, value]) => ({ media, rate: value.rate }));
    if (
      !remove &&
      (!changes.length ||
        changes.some((item) => !Number.isFinite(item.rate) || item.rate < 1 || item.rate > 5))
    ) {
      setError("Choose a score from 1 to 5 for each title.");
      return;
    }
    lock.current = true;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      if (remove) await mediaRatingsApi.remove(remove);
      else await communityApi.bulk(changes);
      setDrafts((current) =>
        remove ? Object.fromEntries(Object.entries(current).filter(([id]) => id !== remove)) : {},
      );
      setMessage(remove ? "Rating removed." : "Your ratings were saved.");
      window.dispatchEvent(new Event("ratings-changed"));
      const [items, totals] = await Promise.all([communityApi.ratings(), communityApi.summary()]);
      setRatings(items.filter((item) => item.rate !== null));
      setSummary(totals);
    } catch {
      setError("Couldn’t finish updating your ratings. Refresh to check what was saved.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  const rows = [
    ...ratings.map((item) => ({
      media: item.media,
      title: item.media_title,
      rate: item.rate!,
      saved: true,
    })),
    ...Object.entries(drafts)
      .filter(([id]) => !ratings.some((item) => item.media === id))
      .map(([media, value]) => ({ media, ...value, saved: false })),
  ];
  return (
    <section className="space-y-6 p-5 sm:p-8" aria-labelledby="my-ratings-title">
      <div>
        <h2 id="my-ratings-title" className="text-2xl font-semibold">
          My ratings
        </h2>
        <p className="mt-2 text-sm text-white/60">
          Review your history or rate several titles together.
        </p>
        {summary && (
          <p className="mt-3 text-sm">
            {summary.total_rated} titles rated · Average given:{" "}
            {summary.average_given?.toFixed(1) ?? "—"} / 5
          </p>
        )}
      </div>
      {error && (
        <FeedbackAlert tone="error">
          {error}{" "}
          <button
            className="underline"
            disabled={busy}
            onClick={() => {
              setLoading(true);
              setRevision((value) => value + 1);
            }}
          >
            Refresh ratings
          </button>
        </FeedbackAlert>
      )}
      <p role="status" className="text-sm text-[#45f0d0]">
        {message}
      </p>
      <form onSubmit={search} className="flex flex-wrap items-end gap-3">
        <div className="min-w-0 flex-1">
          <label htmlFor="rating-search" className="mb-2 block text-sm">
            Find titles to rate
          </label>
          <Input
            id="rating-search"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Movie or TV title"
            required
          />
        </div>
        <Button disabled={searching || busy || !query.trim()} type="submit">
          {searching ? "Searching…" : "Search titles"}
        </Button>
      </form>
      {searched && (
        <div className="max-h-72 overflow-auto rounded-lg border border-white/10 p-3">
          {!results.length ? (
            <p>No titles found.</p>
          ) : (
            <ul className="space-y-3">
              {results.map((item) => (
                <li
                  key={`${item.media_type}:${item.tmdb_id}`}
                  className="flex items-center justify-between gap-3"
                >
                  <span className="min-w-0 break-words">
                    {item.title}{" "}
                    <small className="text-white/50">
                      {item.media_type === "tv" ? "TV" : "Movie"}
                    </small>
                  </span>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() => void add(item)}
                    aria-label={`Add ${item.title} to ratings`}
                  >
                    Add
                  </Button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
      {loading ? (
        <p role="status">Loading your ratings…</p>
      ) : (
        <>
          {!rows.length && <p>You haven’t rated any titles. Search above to add your first.</p>}
          <ul className="space-y-3">
            {rows.map((item) => {
              const href = mediaHref(item.media);
              return (
                <li
                  key={item.media}
                  className="flex flex-wrap items-center gap-3 rounded-lg border border-white/10 p-4"
                >
                  <div className="min-w-0 flex-1">
                    {href ? (
                      <Link href={href} className="break-words hover:text-[#45f0d0]">
                        {item.title}
                      </Link>
                    ) : (
                      item.title
                    )}
                    {drafts[item.media] && <p className="text-xs text-[#45f0d0]">Unsaved change</p>}
                  </div>
                  <label className="flex items-center gap-2 text-sm">
                    <span className="sr-only">Rating for {item.title}</span>
                    <input
                      type="number"
                      min={1}
                      max={5}
                      step="any"
                      disabled={busy}
                      value={drafts[item.media]?.rate ?? item.rate}
                      onChange={(event) =>
                        setDrafts((current) => ({
                          ...current,
                          [item.media]: { title: item.title, rate: Number(event.target.value) },
                        }))
                      }
                      className="h-10 w-16 rounded border border-white/20 bg-black/30 px-2"
                    />{" "}
                    / 5
                  </label>
                  {item.saved ? (
                    <Button
                      variant="ghost"
                      disabled={busy}
                      onClick={() => void save(item.media)}
                      aria-label={`Remove rating for ${item.title}`}
                    >
                      Remove
                    </Button>
                  ) : (
                    <Button
                      variant="ghost"
                      disabled={busy}
                      onClick={() =>
                        setDrafts((current) =>
                          Object.fromEntries(
                            Object.entries(current).filter(([id]) => id !== item.media),
                          ),
                        )
                      }
                    >
                      Discard
                    </Button>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="flex flex-wrap gap-3">
            <Button disabled={busy || !Object.keys(drafts).length} onClick={() => void save()}>
              {busy ? "Updating…" : `Save rating changes (${Object.keys(drafts).length})`}
            </Button>
            {!!Object.keys(drafts).length && (
              <Button variant="ghost" disabled={busy} onClick={() => setDrafts({})}>
                Discard changes
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}
