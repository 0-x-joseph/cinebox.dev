"use client";

import { collectionText, collectionCreator } from "@/lib/collection-text";
import { WatchlistArtwork } from "./watchlist-artwork";

import Link from "@/components/ui/app-link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ArrowRight, Bookmark, Globe2, LockKeyhole, Plus, Search, Users } from "lucide-react";
import { watchlistRefreshEvents } from "@/lib/watchlist-events";
import { usersApi, ProfileError } from "@/lib/users-api";
import { watchlistApi, visibilityLabels, type Watchlist } from "@/lib/watchlist-api";
import { Dialog } from "./dialog";
import { useWatchlistRevision } from "./use-watchlist-revision";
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
  const revision = useWatchlistRevision();
  const [viewer, setViewer] = useState<string | null>();
  const initialized = useRef(false);
  const [days, setDays] = useState(7);
  const [limit, setLimit] = useState(20);
  useEffect(() => {
    let active = true;
    usersApi
      .me()
      .then((me) => {
        if (!active) return;
        setViewer(me?.username ?? null);
        if (!initialized.current || !me) {
          setTab(me ? "mine" : "public");
          initialized.current = true;
        }
      })
      .catch(() => {
        if (active) {
          setViewer(null);
          setTab("public");
        }
      });
    return () => {
      active = false;
    };
  }, [revision]);
  const [page, setPage] = useState(1);
  const [next, setNext] = useState(false);
  const [query, setQuery] = useState("");
  const [search, setSearch] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [create, setCreate] = useState(false);
  useEffect(() => {
    const resetPages = () => {
      setPage(1);
      setLists([]);
      setLoading(true);
    };
    for (const event of watchlistRefreshEvents) window.addEventListener(event, resetPages);
    return () => {
      for (const event of watchlistRefreshEvents) window.removeEventListener(event, resetPages);
    };
  }, []);
  useEffect(() => {
    if (!username && viewer === undefined) return;
    let cancelled = false;
    async function load() {
      try {
        let owner = username;
        if (!username && tab === "mine") {
          if (!viewer) return;
          owner = viewer;
        }
        const data = owner
          ? await watchlistApi.user(owner, page, search)
          : await watchlistApi.browse(tab === "trending" ? "trending" : "public", { days, limit });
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
    const frame = requestAnimationFrame(() => {
      setLoading(true);
      setError(null);
      void load();
    });
    return () => {
      cancelAnimationFrame(frame);
      cancelled = true;
    };
  }, [username, viewer, tab, page, search, attempt, days, limit, revision]);
  function reset() {
    setLoading(true);
    setError(null);
    setPage(1);
    setLists([]);
    setAttempt((n) => n + 1);
  }
  function submit(event: FormEvent) {
    event.preventDefault();
    if (username || tab === "mine") {
      reset();
      setSearch(query.trim());
    }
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
            <button
              className={styles.primary}
              disabled={viewer === undefined}
              onClick={() => setCreate(true)}
            >
              <Plus size={17} /> New watchlist
            </button>
          )}
        </section>
        {!username && (
          <div className={styles.tabs} aria-label="Watchlist collection">
            {viewer ? (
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
            ) : (
              <Link className={styles.secondary} href="/login?next=%2Fwatchlists">
                Sign in for your watchlists
              </Link>
            )}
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
              Trending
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
              placeholder={
                username || tab === "mine" ? "Find a collection…" : "Filter loaded collections…"
              }
            />
            <button aria-label="Search lists">
              <ArrowRight size={18} />
            </button>
          </form>
          <span className={styles.muted}>
            {username || tab === "mine"
              ? "Made personal. Shared on your terms."
              : "Search filters only the loaded collections, not all Community lists."}
          </span>
        </div>
        {!username && tab !== "mine" && (
          <div className={styles.toolbar}>
            {tab === "trending" && (
              <label>
                Trending window{" "}
                <select
                  className={styles.select}
                  aria-label="Trending window"
                  value={days}
                  onChange={(event) => {
                    reset();
                    setDays(Number(event.target.value));
                  }}
                >
                  <option value={7}>Last 7 days</option>
                  <option value={30}>Last 30 days</option>
                </select>
              </label>
            )}
            <label>
              Result limit{" "}
              <select
                className={styles.select}
                aria-label="Result limit"
                value={limit}
                onChange={(event) => {
                  reset();
                  setLimit(Number(event.target.value));
                }}
              >
                {[20, 50, 100].map((value) => (
                  <option key={value} value={value}>
                    {value} collections
                  </option>
                ))}
              </select>
            </label>
          </div>
        )}
        {error && (
          <div role="alert" className={styles.error}>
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
          </div>
        )}
        <div className={styles.grid}>
          {!error &&
            !loading &&
            visible.map((list) => (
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
        (!viewer ? (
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
