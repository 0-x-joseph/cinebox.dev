"use client";

import { collectionText, collectionCreator } from "@/lib/collection-text";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { getSession } from "@/lib/auth-session";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import Link from "@/components/ui/app-link";
import Image from "next/image";
import {
  ArrowLeft,
  ArrowRight,
  Bookmark,
  Film,
  Plus,
  Search,
  Settings2,
  Share2,
  Trash2,
} from "lucide-react";
import { ProfileError } from "@/lib/users-api";
import { tmdbImage } from "@/lib/media-api";
import {
  allMyLists,
  statusLabels,
  watchlistApi,
  type WatchItem,
  type Watchlist,
  type WatchStats,
  type WatchStatus,
} from "@/lib/watchlist-api";
import { VisibilityBadge } from "./watchlist-library";
import { AddTitles } from "./add-titles";
import { ListForm } from "./list-form";
import { Dialog } from "./dialog";
import { useLibrary } from "./library-provider";
import { useWatchlistRevision } from "./use-watchlist-revision";
import styles from "./watchlist.module.css";

export function WatchlistDetail({ id }: { id: number }) {
  const router = useRouter();
  const library = useLibrary();
  const [list, setList] = useState<Watchlist | null>(null);
  const [items, setItems] = useState<WatchItem[]>([]);
  const [stats, setStats] = useState<WatchStats | null>(null);
  const [owner, setOwner] = useState(false);
  const [guest, setGuest] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const [notice, setNoticeValue] = useState("");
  const [noticeTone, setNoticeTone] = useState<"success" | "error" | "info">("info");
  function setNotice(value: string, tone: "success" | "error" | "info" = "success") {
    setNoticeValue(value);
    setNoticeTone(tone);
  }
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(false);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [edit, setEdit] = useState(false);
  const [addTitles, setAddTitles] = useState(false);
  const [deleteList, setDeleteList] = useState(false);
  const [move, setMove] = useState<WatchItem | null>(null);
  const [destinations, setDestinations] = useState<Watchlist[] | null>(null);
  const [destination, setDestination] = useState("");
  const [remove, setRemove] = useState<WatchItem | null>(null);
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);

  const revision = useWatchlistRevision();
  const metadata = useRef<{
    key: string;
    detail: Awaited<ReturnType<typeof watchlistApi.detail>>;
    me: Awaited<ReturnType<typeof getSession>>;
  } | null>(null);
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        const key = `${id}:${attempt}:${revision}`;
        let cached = metadata.current;
        if (!cached || cached.key !== key) {
          setList(null);
          setItems([]);
          const [detail, me] = await Promise.all([watchlistApi.detail(id), getSession()]);
          if (cancelled) return;
          cached = { key, detail, me };
          metadata.current = cached;
        }
        const { detail, me } = cached;
        const [result, totals] = await Promise.all([
          me
            ? watchlistApi.items(id, page, search, status)
            : Promise.resolve({
                results: detail.items.filter(
                  (item) =>
                    (!search || item.media_title.toLowerCase().includes(search.toLowerCase())) &&
                    (!status || item.status === status),
                ),
                next: null,
              }),
          Promise.resolve(
            detail.items.reduce<WatchStats>(
              (sum, item) => ({
                ...sum,
                total: sum.total + 1,
                [item.status]: sum[item.status] + 1,
              }),
              { total: 0, plan_to_watch: 0, watching: 0, completed: 0, dropped: 0 },
            ),
          ),
        ]);
        if (cancelled) return;
        setList(detail);
        setOwner(me?.username === detail.owner_username);
        setGuest(!me);
        setItems(result.results);
        setNext(!!result.next);
        setStats(totals);
      } catch (caught) {
        if (!cancelled) {
          setList(null);
          setItems([]);
          setError(caught instanceof Error ? caught : new Error("This list couldn’t load."));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    const frame = requestAnimationFrame(() => {
      setLoading(true);
      setError(null);
      setOwner(false);
      void load();
    });
    return () => {
      cancelAnimationFrame(frame);
      cancelled = true;
    };
  }, [id, page, search, status, attempt, revision]);

  function reload(resetPage = true) {
    setError(null);
    setLoading(true);
    if (resetPage) setPage(1);
    setAttempt((n) => n + 1);
  }
  async function mutate(action: () => Promise<unknown>, message: string, after?: () => void) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setNotice("");
    try {
      await action();
      await library.refresh();
      setNotice(message);
      after?.();
      setPage(1);
    } catch (caught) {
      setNotice(
        caught instanceof Error
          ? caught.message
          : "We couldn’t confirm that change. Refresh before trying again.",
        "error",
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    setSearch(query.trim());
    setStatus("");
    setPage(1);
  }
  async function openMove(item: WatchItem) {
    setMove(item);
    setDestinations(null);
    setDestination("");
    setNotice("");
    try {
      const lists = await allMyLists();
      setDestinations(lists.filter((list) => list.id !== id));
    } catch {
      setNotice("Your other lists couldn’t load. Close this dialog and try again.", "error");
    }
  }

  return (
    <main className={styles.page}>
      <div className={styles.container}>
        <Link href="/watchlists" className={styles.back}>
          <ArrowLeft size={15} /> All watchlists
        </Link>
        {error && (
          <div role="alert" className={styles.error}>
            <h1>
              {error instanceof ProfileError && error.status === 403
                ? "This collection is for a smaller circle."
                : "This collection couldn’t load."}
            </h1>
            <p>{error.message}</p>
            <button className={styles.secondary} onClick={() => reload()}>
              Try again
            </button>
            <Link href={`/login?next=${encodeURIComponent(`/watchlists/${id}`)}`}>
              Sign in with another account
            </Link>
          </div>
        )}
        {list && !error && (
          <>
            <section className={styles.hero}>
              <div>
                <div className={styles.badges}>
                  <VisibilityBadge list={list} />
                  {list.is_default && <span className={styles.default}>Default watchlist</span>}
                </div>
                <h1>{collectionText(list.name)}</h1>
                <p>{collectionText(list.description) || "No description provided."}</p>
                <Link
                  href={`/users/${encodeURIComponent(list.owner_username)}/watchlists`}
                  className={styles.back}
                >
                  Curated by {collectionCreator(list.owner_username)} · {stats?.total ?? "—"}{" "}
                  {stats?.total === 1 ? "title" : "titles"}
                </Link>
              </div>
              <div className={styles.heroActions}>
                <button
                  className={styles.secondary}
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(window.location.href);
                      setNotice("Link copied. Viewers still need permission to open this list.");
                    } catch {
                      setNotice("Copy the address from your browser to share this list.", "info");
                    }
                  }}
                >
                  <Share2 size={16} /> Share
                </button>
                {owner && (
                  <>
                    <button
                      className={styles.secondary}
                      onClick={() => setEdit(true)}
                      disabled={busy}
                    >
                      <Settings2 size={16} /> Edit list
                    </button>
                    <button
                      className={styles.primary}
                      disabled={busy}
                      onClick={() => setAddTitles(true)}
                    >
                      <Plus size={16} /> Add titles
                    </button>
                  </>
                )}
              </div>
            </section>
            {owner && (
              <div className={styles.heroActions}>
                {!list.is_default && (
                  <button
                    className={styles.secondary}
                    disabled={busy}
                    onClick={() =>
                      void mutate(
                        () => watchlistApi.setDefault(id),
                        "This is now your default watchlist.",
                      )
                    }
                  >
                    <Bookmark size={15} /> Make default
                  </button>
                )}
                <button
                  className={styles.secondary}
                  disabled={busy || list.is_default}
                  title={
                    list.is_default
                      ? "Choose another default list before deleting this one."
                      : "Delete this watchlist"
                  }
                  onClick={() => setDeleteList(true)}
                >
                  <Trash2 size={15} /> Delete list
                </button>
                {list.is_default && <span className={styles.muted}>Your default watchlist.</span>}
              </div>
            )}
            <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
            <div className={styles.stats}>
              {(Object.keys(statusLabels) as WatchStatus[]).map((key) => (
                <button
                  key={key}
                  aria-pressed={status === key}
                  onClick={() => {
                    setStatus(status === key ? "" : key);
                    setSearch("");
                    setQuery("");
                    setPage(1);
                  }}
                >
                  <strong>{stats?.[key] ?? "—"}</strong>
                  <span>{statusLabels[key]}</span>
                </button>
              ))}
            </div>
            <div className={styles.toolbar}>
              <form className={styles.search} onSubmit={submit}>
                <Search size={17} />
                <input
                  aria-label="Search titles in this watchlist"
                  placeholder="Find a title in this collection…"
                  value={query}
                  onChange={(event) => setQuery(event.target.value)}
                />
                <button aria-label="Search titles">
                  <ArrowRight size={17} />
                </button>
              </form>
              <button
                className={styles.secondary}
                onClick={() => {
                  setStatus("");
                  setSearch("");
                  setQuery("");
                  setPage(1);
                }}
              >
                All titles
              </button>
            </div>
            {!loading && (
              <div className={styles.posterGrid}>
                {items.map((item) => {
                  const media = {
                    id: item.media,
                    tmdb_id: item.media_tmdb_id,
                    media_type: item.media_type,
                    title: item.media_title,
                    poster_path: tmdbImage(item.media_poster, "w500"),
                  };
                  return (
                    <article key={item.id} className={styles.movie}>
                      <Link href={`/media/${media.media_type}/${media.tmdb_id}`}>
                        <div className={styles.poster}>
                          <Film size={30} />
                          {media.poster_path && (
                            <Image
                              src={media.poster_path}
                              alt={`${media.title} poster`}
                              fill
                              unoptimized
                              sizes="(min-width: 900px) 220px, 45vw"
                              onError={(event) => {
                                event.currentTarget.style.opacity = "0";
                              }}
                            />
                          )}
                        </div>
                        <h2>{media.title}</h2>
                      </Link>
                      {owner ? (
                        <>
                          <select
                            aria-label={`Watch status for ${media.title}`}
                            disabled={busy}
                            value={item.status}
                            onChange={(event) =>
                              void mutate(
                                () =>
                                  watchlistApi.status(
                                    id,
                                    item.media,
                                    event.target.value as WatchStatus,
                                  ),
                                "Watch status updated.",
                              )
                            }
                          >
                            {(Object.keys(statusLabels) as WatchStatus[]).map((key) => (
                              <option key={key} value={key}>
                                {statusLabels[key]}
                              </option>
                            ))}
                          </select>
                          <div className={styles.itemButtons}>
                            <button disabled={busy} onClick={() => void openMove(item)}>
                              Move to…
                            </button>
                            <button disabled={busy} onClick={() => setRemove(item)}>
                              Remove
                            </button>
                          </div>
                        </>
                      ) : (
                        <p className={styles.muted}>{statusLabels[item.status]}</p>
                      )}
                    </article>
                  );
                })}
              </div>
            )}
            {!loading && !items.length && (
              <div className={styles.empty}>
                <Film size={36} />
                <h2>
                  {search || status
                    ? "No titles match just yet."
                    : "The opening credits start with you."}
                </h2>
                <p>
                  {search || status
                    ? "Try another search or view all titles."
                    : owner
                      ? "Explore Discover and save your first title to this list."
                      : "There are no titles in this collection yet."}
                </p>
                {owner && (
                  <Link className={styles.primary} href="/discover">
                    Explore films
                  </Link>
                )}
              </div>
            )}
            {!loading && (next || page > 1) && (
              <div className={styles.more}>
                <button
                  className={styles.secondary}
                  disabled={page === 1}
                  onClick={() => {
                    setLoading(true);
                    setPage((n) => n - 1);
                  }}
                >
                  Previous
                </button>
                <span className={styles.secondary}>Page {page}</span>
                <button
                  className={styles.secondary}
                  disabled={!next}
                  onClick={() => {
                    setLoading(true);
                    setPage((n) => n + 1);
                  }}
                >
                  Next page
                </button>
              </div>
            )}
            {guest && (
              <p className={styles.muted}>
                <Link href={`/login?next=${encodeURIComponent(`/watchlists/${id}`)}`}>Sign in</Link>{" "}
                to save these titles to your own collections.
              </p>
            )}
          </>
        )}
        {loading && (
          <p role="status" className={styles.empty}>
            Opening the collection…
          </p>
        )}
      </div>
      {addTitles && (
        <AddTitles
          listId={id}
          onClose={() => {
            setAddTitles(false);
            reload();
          }}
        />
      )}
      {edit && list && (
        <ListForm
          list={list}
          onClose={() => setEdit(false)}
          onSaved={() => {
            setEdit(false);
            reload();
            setNotice("Watchlist updated.");
          }}
        />
      )}
      {deleteList && list && (
        <Dialog title={`Delete “${list.name}”?`} onClose={() => setDeleteList(false)} busy={busy}>
          <p className={styles.muted}>
            This deletes the list and its saved entries. Titles saved in your other lists stay
            there.
          </p>
          <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
          <div className={styles.formActions}>
            <button
              className={styles.secondary}
              disabled={busy}
              onClick={() => setDeleteList(false)}
            >
              Keep list
            </button>
            <button
              className={styles.danger}
              disabled={busy}
              onClick={() =>
                void mutate(
                  () => watchlistApi.remove(id),
                  "Watchlist deleted.",
                  () => {
                    setDeleteList(false);
                    router.replace("/watchlists");
                  },
                )
              }
            >
              Delete watchlist
            </button>
          </div>
        </Dialog>
      )}
      {remove && (
        <Dialog title="Remove this title?" onClose={() => setRemove(null)} busy={busy}>
          <p className={styles.muted}>
            Remove “{remove.media_title}” from this list? Other collections are unaffected.
          </p>
          <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
          <div className={styles.formActions}>
            <button className={styles.secondary} disabled={busy} onClick={() => setRemove(null)}>
              Keep title
            </button>
            <button
              className={styles.danger}
              disabled={busy}
              onClick={() =>
                void mutate(
                  () => watchlistApi.removeItem(id, remove.media),
                  "Title removed from this list.",
                  () => setRemove(null),
                )
              }
            >
              Remove title
            </button>
          </div>
        </Dialog>
      )}
      {move && (
        <Dialog title="Move to another watchlist" onClose={() => setMove(null)} busy={busy}>
          <p className={styles.muted}>{move.media_title} · Its watch status will be preserved.</p>
          {!destinations ? (
            <p role="status">Loading your lists…</p>
          ) : destinations.length ? (
            <label>
              Destination
              <select
                className={styles.select}
                aria-label="Destination watchlist"
                value={destination}
                onChange={(event) => setDestination(event.target.value)}
              >
                <option value="">Choose a watchlist</option>
                {destinations.map((list) => (
                  <option key={list.id} value={list.id}>
                    {list.name}
                  </option>
                ))}
              </select>
            </label>
          ) : (
            <p>Create another watchlist first.</p>
          )}
          <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
          <div className={styles.formActions}>
            <button className={styles.secondary} disabled={busy} onClick={() => setMove(null)}>
              Cancel
            </button>
            <button
              className={styles.primary}
              disabled={!destination || busy}
              onClick={() =>
                void mutate(
                  () => watchlistApi.move(move.media, id, Number(destination)),
                  "Title moved.",
                  () => setMove(null),
                )
              }
            >
              Move title
            </button>
          </div>
        </Dialog>
      )}
    </main>
  );
}
