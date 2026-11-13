"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { getSession } from "@/lib/auth-session";

import Link from "@/components/ui/app-link";
import { useCallback, useEffect, useRef, useState } from "react";
import Image from "next/image";
import { Film, MessageSquare, PenLine } from "lucide-react";
import { Button } from "@/components/ui/button";
import { usersApi } from "@/lib/users-api";
import { postsApi, type Post, type PostSort } from "@/lib/posts-api";
import type { MediaDetail } from "@/lib/media-api";
import { PostComposer } from "./post-composer";
import { PostThread } from "./post-thread";
import styles from "./media-discussion.module.css";

export function MediaDiscussion({ media }: { media: MediaDetail }) {
  const [viewer, setViewer] = useState<string | null>(null);
  const [sessionReady, setSessionReady] = useState(false);
  const [sessionVersion, setSessionVersion] = useState(0);
  const [sessionError, setSessionError] = useState("");
  const [sort, setSort] = useState<PostSort>("hot");
  const [posts, setPosts] = useState<Post[]>([]);
  const [count, setCount] = useState<number | null>(null);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const generation = useRef(0);
  const loadingRef = useRef(false);
  const offsetRef = useRef(0);
  const loginHref = `/login?next=${encodeURIComponent(`/media/${media.media_type}/${media.tmdb_id}`)}`;

  const invalidate = useCallback(() => {
    generation.current++;
  }, []);

  useEffect(() => {
    let active = true;
    let identityVersion = 0;
    async function identify() {
      const version = ++identityVersion;
      try {
        const signedIn = await getSession();
        const user = signedIn ? await usersApi.me() : null;
        if (active && version === identityVersion) {
          setViewer(user?.username ?? null);
          setSessionError("");
        }
      } catch {
        if (active && version === identityVersion) {
          setViewer(null);
          setSessionError("We couldn’t verify your session. Sign in to join the conversation.");
        }
      } finally {
        if (active && version === identityVersion) setSessionReady(true);
      }
    }
    void identify();
    const changed = () => {
      setSessionVersion((value) => value + 1);
      setViewer(null);
      setSessionReady(false);
      void identify();
    };
    window.addEventListener("storage", changed);
    return () => {
      active = false;
      window.removeEventListener("storage", changed);
    };
  }, []);

  const load = useCallback(
    async (reset: boolean) => {
      if (!reset && loadingRef.current) return;
      const version = ++generation.current;
      loadingRef.current = true;
      setLoading(true);
      setError("");
      if (reset) {
        offsetRef.current = 0;
        setPosts([]);
        setCount(null);
        setHasMore(false);
      }
      const offset = reset ? 0 : offsetRef.current;
      try {
        const result = await postsApi.feed(media.id, sort, offset);
        if (version !== generation.current) return;
        setPosts((current) =>
          reset
            ? result.posts.filter((post) => !post.is_deleted)
            : [
                ...current,
                ...result.posts.filter(
                  (post) => !post.is_deleted && !current.some((item) => item.id === post.id),
                ),
              ],
        );
        offsetRef.current = offset + result.posts.length;
        setCount(result.count);
        setHasMore(result.hasMore);
      } catch (caught) {
        if (version === generation.current)
          setError(caught instanceof Error ? caught.message : "The discussion couldn’t load.");
      } finally {
        if (version === generation.current) {
          loadingRef.current = false;
          setLoading(false);
        }
      }
    },
    [media.id, sort],
  );

  useEffect(() => {
    const frame = requestAnimationFrame(() => void load(true));
    return () => {
      cancelAnimationFrame(frame);
      invalidate();
    };
  }, [load, sessionVersion, invalidate]);

  function created(post: Post) {
    generation.current++;
    loadingRef.current = false;
    setLoading(false);
    setError("");
    setPosts((current) => [post, ...current.filter((item) => item.id !== post.id)]);
    setNotice("Your discussion is live.");
    // Re-read the newest feed so its ordering and pagination remain server-owned.
    if (sort === "new") void load(true);
    else setSort("new");
  }

  function updated(saved: Post) {
    setPosts((current) =>
      saved.is_deleted
        ? current.filter((item) => item.id !== saved.id)
        : current.map((item) => (item.id === saved.id ? saved : item)),
    );
    if (saved.is_deleted) {
      setNotice("Post deleted.");
      setCount((value) => (value === null ? null : Math.max(0, value - 1)));
    }
  }

  function focusComposer() {
    document.querySelector<HTMLTextAreaElement>('[data-post-composer="create"]')?.focus();
  }

  return (
    <section
      id="discussion"
      aria-labelledby="discussion-heading"
      className={`${styles.discussion} ${styles.layout}`}
    >
      <div className={styles.timeline}>
        <header className={styles.feedHeader}>
          <div className="flex items-center justify-between gap-3 px-4 py-4 sm:px-5">
            <div className="min-w-0">
              <h2 id="discussion-heading" className="text-xl font-bold tracking-tight">
                The conversation
              </h2>
              <p className="mt-0.5 truncate text-xs text-muted-foreground">
                {count !== null ? `${count} ${count === 1 ? "post" : "posts"} · ` : ""}
                {media.title}
              </p>
            </div>
            {viewer && (
              <Button
                variant="ghost"
                size="icon"
                className="size-11 rounded-full text-primary"
                aria-label="Write a post"
                onClick={focusComposer}
              >
                <PenLine />
              </Button>
            )}
          </div>
          <div role="group" aria-label="Sort discussions" className={styles.tabs}>
            {(
              [
                ["hot", "Trending"],
                ["new", "Latest"],
                ["top", "Top"],
              ] as const
            ).map(([value, label]) => (
              <Button
                key={value}
                variant="ghost"
                className={styles.tab}
                aria-pressed={sort === value}
                onClick={() => setSort(value)}
              >
                <span>{label}</span>
              </Button>
            ))}
          </div>
        </header>
        <div className={styles.composeArea}>
          {!sessionReady ? (
            <p role="status" className="px-5 py-8 text-sm text-muted-foreground">
              Getting the conversation ready…
            </p>
          ) : viewer ? (
            <PostComposer
              key={viewer}
              viewer={viewer}
              mediaTitle={media.title}
              loginHref={loginHref}
              onSubmit={(fields) => postsApi.create(media.id, fields)}
              onSaved={created}
            />
          ) : (
            <div className="flex items-start gap-3 px-4 py-5 sm:px-5">
              <span aria-hidden="true" className={styles.avatar}>
                <MessageSquare className="size-5" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-lg text-muted-foreground">What’s your take?</p>
                <p className="mt-2 text-sm leading-6 text-muted-foreground">
                  {sessionError || "Join the conversation with people who love a good story."}
                </p>
                <Link
                  href={loginHref}
                  className="mt-4 inline-flex min-h-10 items-center rounded-full bg-primary px-5 text-sm font-bold text-primary-foreground hover:opacity-90"
                >
                  Join the conversation
                </Link>
              </div>
            </div>
          )}
        </div>
        <FeedbackAlert tone="success">{notice}</FeedbackAlert>
        {loading && posts.length === 0 && (
          <div role="status" aria-label="Loading discussions" className="motion-safe:animate-pulse">
            {[0, 1, 2].map((i) => (
              <div key={i} className="flex gap-3 border-b border-border p-5">
                <div className="size-10 shrink-0 rounded-full bg-muted" />
                <div className="flex-1 space-y-3">
                  <div className="h-3 w-1/3 rounded bg-muted" />
                  <div className="h-3 w-5/6 rounded bg-muted" />
                  <div className="h-3 w-2/3 rounded bg-muted" />
                </div>
              </div>
            ))}
            <span className="sr-only">Loading discussions…</span>
          </div>
        )}
        {!loading && !error && posts.length === 0 && (
          <div className="px-8 py-14 sm:px-16">
            <h3 className="text-2xl font-bold tracking-tight">The first take is yours.</h3>
            <p className="mt-3 max-w-sm text-sm leading-6 text-muted-foreground">
              That scene. That ending. That one detail. Start the conversation about {media.title}.
            </p>
            {viewer && (
              <Button className="mt-6 min-h-11 rounded-full px-6 font-bold" onClick={focusComposer}>
                Write the first post
              </Button>
            )}
          </div>
        )}
        <div key={`${sort}:${sessionVersion}`}>
          {posts.map((post) => (
            <PostThread
              key={post.id}
              post={post}
              viewer={viewer}
              loginHref={loginHref}
              onUpdate={updated}
            />
          ))}
        </div>
        {error && (
          <FeedbackAlert tone="error">
            <p>{error}</p>
            <Button
              variant="outline"
              className="mt-3 min-h-11 rounded-full"
              onClick={() => void load(posts.length === 0)}
            >
              Try again
            </Button>
          </FeedbackAlert>
        )}
        {hasMore && !error && (
          <Button
            variant="ghost"
            className="min-h-14 w-full rounded-none text-primary"
            disabled={loading}
            onClick={() => void load(false)}
          >
            {loading ? "Loading more…" : "Load more discussions"}
          </Button>
        )}
      </div>
      <aside className={styles.sidebar} aria-label="About this conversation">
        <div className="overflow-hidden rounded-2xl border border-border">
          <div className="flex gap-4 p-5">
            <div className="relative grid h-24 w-16 shrink-0 place-items-center overflow-hidden rounded-lg bg-muted">
              {media.poster_path ? (
                <Image
                  loading="eager"
                  src={media.poster_path}
                  alt=""
                  fill
                  sizes="64px"
                  unoptimized
                  className="object-cover"
                />
              ) : (
                <Film className="size-6 text-primary" />
              )}
            </div>
            <div className="min-w-0">
              <p className="mb-2 text-[11px] font-medium uppercase tracking-widest text-primary">
                Now discussing
              </p>
              <h3 className="break-words text-lg font-bold leading-snug">{media.title}</h3>
              <p className="mt-2 text-xs text-muted-foreground">
                {media.release_date?.slice(0, 4)} ·{" "}
                {media.media_type === "movie" ? "Film" : "Series"}
              </p>
            </div>
          </div>
          <div className="border-t border-border px-5 py-4">
            <p className="text-sm font-semibold">Every perspective adds something.</p>
            <p className="mt-2 text-sm leading-6 text-muted-foreground">
              Share your take, find a different one, and keep the conversation going.
            </p>
          </div>
        </div>
        <div className="px-4 py-6">
          <p className="text-xs font-semibold text-foreground">
            A little consideration goes a long way.
          </p>
          <p className="mt-2 text-xs leading-6 text-muted-foreground">
            Mark spoilers. Be kind to other viewers. Like the takes that make you think.
          </p>
          <p className="mt-5 text-xs text-muted-foreground">CineBox · For the love of the story.</p>
        </div>
      </aside>
    </section>
  );
}
