"use client";

import { collectionText, collectionCreator } from "@/lib/collection-text";
import { WatchlistArtwork } from "./watchlist-artwork";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import Link from "next/link";
import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight, Bookmark, Globe2, LockKeyhole, Plus, Search, Users } from "lucide-react";
import { usersApi, ProfileError } from "@/lib/users-api";
import { watchlistApi, visibilityLabels, type Watchlist } from "@/lib/watchlist-api";
import { Dialog } from "./dialog";
import { useLibrary } from "./library-provider";
import { ListForm } from "./list-form";
import styles from "./watchlist.module.css";

export function VisibilityBadge({ list }: { list: Watchlist }) {
  const Icon =
    list.visibility === "private" ? LockKeyhole : list.visibility === "public" ? Globe2 : Users;
  return (
    <span>
      <Icon size={13} />
      {visibilityLabels[list.visibility]}
    </span>
  );
}
export function WatchlistLibrary({ username }: { username?: string }) {
  const [tab, setTab] = useState<"mine" | "public" | "trending">("mine");
  const [lists, setLists] = useState<Watchlist[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<Error | null>(null);
  const library = useLibrary();
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(false);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [create, setCreate] = useState(false);
  useEffect(() => {
    let cancelled = false;
    async function load() {
      try {
        let owner = username;
        if (!username && tab === "mine") {
          const user = await usersApi.me();
          if (!user) throw new ProfileError(401, "Sign in to see your watchlists.");
          owner = user.username;
        }
        const data = owner
          ? await watchlistApi.user(owner, page, search)
          : await watchlistApi.browse(tab === "trending" ? "trending" : "public");
        if (!cancelled) {
          setLists((previous) => (page === 1 ? data.results : [...previous, ...data.results]));
          setNext(!!data.next);
        }
      } catch (caught) {
        if (!cancelled)
          setError(caught instanceof Error ? caught : new Error("Your lists couldn’t load."));
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    void load();
    return () => {
      cancelled = true;
    };
  }, [username, tab, page, search, attempt]);
  function reset() {
    setLoading(true);
    setError(null);
    setPage(1);
    setLists([]);
    setAttempt((n) => n + 1);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    reset();
    setSearch(query.trim());
    setAttempt((n) => n + 1);
  }
  const visible =
    !username && tab !== "mine" && query.trim()
      ? lists.filter((list) =>
          `${list.name} ${list.description} ${list.owner_username}`
            .toLowerCase()
            .includes(query.toLowerCase().trim()),
        )
      : lists;
  return (
    <main className={styles.page}>
      <div className={styles.container}>
        <section className={styles.hero}>
          <div>
            <p className={styles.eyebrow}>
              {username ? `CURATED BY @${username}` : "YOUR NEXT GREAT WATCH STARTS HERE"}
            </p>
            <h1>{username ? "Their stories, collected." : "A good film is worth saving."}</h1>
            <p>
              {username
                ? "Explore the collections this member shares with you."
                : "The ones you’ve been meaning to watch. The collections only you could make. Keep them all in one place."}
            </p>
          </div>
          {!username && (
            <button className={styles.primary} onClick={() => setCreate(true)}>
              <Plus size={17} /> New watchlist
            </button>
          )}
        </section>
        {!username && (
          <div className={styles.tabs} aria-label="Watchlist collection">
            <button
              aria-pressed={tab === "mine"}
              onClick={() => {
                reset();
                setSearch("");
                setQuery("");
                setTab("mine");
              }}
            >
              My watchlists
            </button>
            <button
              aria-pressed={tab === "public"}
              onClick={() => {
                reset();
                setSearch("");
                setQuery("");
                setTab("public");
              }}
            >
              Community
            </button>
            <button
              aria-pressed={tab === "trending"}
              onClick={() => {
                reset();
                setSearch("");
                setQuery("");
                setTab("trending");
              }}
            >
              Trending this week
            </button>
          </div>
        )}
        <div className={styles.toolbar}>
          <form className={styles.search} onSubmit={submit}>
            <Search size={17} />
            <input
              aria-label="Search watchlists"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
              placeholder="Find a collection…"
            />
            <button aria-label="Search lists">
              <ArrowRight size={18} />
            </button>
          </form>
          <span className={styles.muted}>
            {username || tab === "mine"
              ? "Made personal. Shared on your terms."
              : "Collections from the CineBox community"}
          </span>
        </div>
        {error && (
          <FeedbackAlert tone="error">
            {error.message}{" "}
            {error instanceof ProfileError && error.status === 401 ? (
              <Link href="/login?next=%2Fwatchlists">Sign in to continue</Link>
            ) : (
              <button
                onClick={() => {
                  setError(null);
                  setLoading(true);
                  setAttempt((n) => n + 1);
                }}
              >
                Try again
              </button>
            )}
          </FeedbackAlert>
        )}
        <div className={styles.grid}>
          {visible.map((list) => (
            <Link className={styles.listCard} key={list.id} href={`/watchlists/${list.id}`}>
              <WatchlistArtwork list={list} />
              <div className={styles.listBody}>
                <div className={styles.badges}>
                  <VisibilityBadge list={list} />
                  {list.is_default && (
                    <span className={styles.default}>
                      <Bookmark size={12} /> Default
                    </span>
                  )}
                </div>
                <h2>{collectionText(list.name)}</h2>
                <p>{collectionText(list.description) || "No description provided."}</p>
                <div className={styles.listMeta}>
                  <span>{collectionCreator(list.owner_username)}</span>
                  <span>Open collection ↗</span>
                </div>
              </div>
            </Link>
          ))}
        </div>
        {loading && (
          <p role="status" className={styles.empty}>
            Gathering your collections…
          </p>
        )}
        {!loading && !error && visible.length === 0 && (
          <div className={styles.empty}>
            <Bookmark size={36} />
            <h2>{query ? "No matching collections." : "Every collection starts with one film."}</h2>
            <p>
              {query
                ? "Try another name or clear your search."
                : username
                  ? "No watchlists are shared with you yet."
                  : "Save a title from Discover, or create a watchlist for your next movie night."}
            </p>
            {!username && (
              <Link href="/discover" className={styles.secondary}>
                Find something to watch <ArrowRight size={16} />
              </Link>
            )}
          </div>
        )}
        {next && !loading && !error && (
          <div className={styles.more}>
            <button
              className={styles.secondary}
              onClick={() => {
                setLoading(true);
                setPage((n) => n + 1);
              }}
            >
              Load more watchlists
            </button>
          </div>
        )}
      </div>
      {create &&
        (library.state === "guest" ? (
          <Dialog title="Start your own collection" onClose={() => setCreate(false)}>
            <p className={styles.muted}>Sign in to create and manage your watchlists.</p>
            <Link className={styles.primary} href="/login?next=%2Fwatchlists">
              Sign in to continue
            </Link>
          </Dialog>
        ) : (
          <ListForm
            onClose={() => setCreate(false)}
            onSaved={() => {
              setCreate(false);
              reset();
              setTab("mine");
              setSearch("");
              setQuery("");
              setAttempt((n) => n + 1);
            }}
          />
        ))}
    </main>
  );
}
