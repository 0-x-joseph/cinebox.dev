"use client";

import Image from "next/image";
import Link from "@/components/ui/app-link";
import { useEffect, useRef, useState } from "react";
import { ArrowUpRight, ArrowBigUp, Film, MessageCircle } from "lucide-react";
import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { tmdbImage } from "@/lib/media-api";
import { watchlistApi, type Watchlist } from "@/lib/watchlist-api";
import { postsApi, type PublicMovieComment } from "@/lib/posts-api";
import { socialApi } from "@/lib/social-api";
import { avatarUrl, type PublicProfile } from "@/lib/users-api";
import styles from "./social-profile.module.css";

export function ProfileAvatar({ user, small = false }: { user: PublicProfile; small?: boolean }) {
  const src = avatarUrl(user.avatar);
  return (
    <span className={small ? styles.smallAvatar : styles.avatar}>
      {(user.display_name || user.username).slice(0, 2).toUpperCase()}
      {src && (
        <Image
          src={src}
          alt=""
          fill
          unoptimized
          sizes={small ? "48px" : "112px"}
          onError={(event) => {
            event.currentTarget.style.opacity = "0";
          }}
        />
      )}
    </span>
  );
}

function Collection({ list }: { list: Watchlist }) {
  const [posters, setPosters] = useState<{ src: string; title: string }[]>([]);
  useEffect(() => {
    let active = true;
    watchlistApi
      .detail(list.id)
      .then((detail) => {
        if (active)
          setPosters(
            detail.items
              .flatMap((item) => {
                const src = tmdbImage(item.media_poster, "w500");
                return src ? [{ src, title: item.media_title }] : [];
              })
              .slice(0, 4),
          );
      })
      .catch(() => {
        /* The collection remains usable without artwork. */
      });
    return () => {
      active = false;
    };
  }, [list.id]);
  return (
    <Link href={`/watchlists/${list.id}`} className={styles.collection}>
      <div className={styles.collage}>
        {posters.length ? (
          posters.map((poster, index) => (
            <div key={`${poster.src}-${index}`}>
              <Image
                src={poster.src}
                alt={poster.title}
                fill
                unoptimized
                sizes="110px"
                onError={(event) => {
                  event.currentTarget.style.opacity = "0";
                }}
              />
            </div>
          ))
        ) : (
          <Film aria-label="No poster artwork" size={32} />
        )}
      </div>
      <h3>{list.name}</h3>
      <p>
        {list.item_count == null
          ? "Public watchlist"
          : `${list.item_count} ${list.item_count === 1 ? "title" : "titles"} · Public`}
      </p>
      <span className={styles.collectionOwner}>by @{list.owner_username}</span>
    </Link>
  );
}

export function PublicCollections({
  username,
  preview,
  viewAll,
}: {
  username: string;
  preview: boolean;
  viewAll: () => void;
}) {
  const [items, setItems] = useState<Watchlist[]>([]);
  const [page, setPage] = useState(1);
  const [next, setNext] = useState<number | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    watchlistApi
      .publicByUser(username, page)
      .then((result) => {
        if (!active) return;
        // Fail closed on an outdated backend: never render non-public results.
        if (result.results.some((list) => list.visibility !== "public"))
          throw new Error("Public watchlists are unavailable until the server is updated.");
        setItems((previous) => [
          ...new Map([...previous, ...result.results].map((list) => [list.id, list])).values(),
        ]);
        const nextPage = result.next
          ? Number(new URL(result.next, "https://localhost").searchParams.get("page"))
          : null;
        if (nextPage !== null && (!Number.isInteger(nextPage) || nextPage <= page))
          throw new Error("Invalid watchlist pagination.");
        setNext(nextPage);
      })
      .catch((caught) => {
        if (active)
          setError(caught instanceof Error ? caught.message : "Couldn’t load public watchlists.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [username, page, attempt]);
  function load(value: number) {
    setLoading(true);
    setError("");
    setPage(value);
    setAttempt((n) => n + 1);
  }
  return (
    <section aria-labelledby="public-watchlists-heading">
      <div className={styles.sectionHeading}>
        <h2 id="public-watchlists-heading">Public watchlists</h2>
        {preview && (
          <button onClick={viewAll}>
            View all <ArrowUpRight size={16} />
          </button>
        )}
      </div>
      <div className={styles.collections}>
        {(preview ? items.slice(0, 2) : items).map((list) => (
          <Collection key={list.id} list={list} />
        ))}
      </div>
      {loading && (
        <p role="status" className={styles.loading}>
          Loading public watchlists…
        </p>
      )}
      {error && (
        <FeedbackAlert tone="error">
          {error} <button onClick={() => load(page)}>Try again</button>
        </FeedbackAlert>
      )}
      {!loading && !error && !items.length && (
        <p className={styles.panelEmpty}>No public watchlists yet.</p>
      )}
      {!preview && !loading && !error && next !== null && (
        <button className={styles.loadMore} onClick={() => load(next)}>
          Load more watchlists
        </button>
      )}
    </section>
  );
}

function Comment({
  comment,
  profile,
  signInHref,
}: {
  comment: PublicMovieComment;
  profile: PublicProfile;
  signInHref?: string;
}) {
  const [post, setPost] = useState(comment);
  const [revealed, setRevealed] = useState(false);
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const lock = useRef(false);
  const movieHref = `/media/${post.media_type}/${post.media_tmdb_id}`;
  const long = post.body.length > 180 || post.body.split("\n").length > 3;
  async function vote() {
    if (signInHref || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const updated = await postsApi.vote(post, 1);
      setPost((current) => ({ ...current, ...updated }));
    } catch {
      setError("Couldn’t confirm your vote. Open the discussion to check before trying again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <article className={styles.comment}>
      <div className={styles.commentContent}>
        <div className={styles.commentAuthor}>
          <Link href={`/users/${encodeURIComponent(profile.username)}`}>{profile.username}</Link>
          <time dateTime={post.created_at}>
            {new Date(post.created_at).toLocaleDateString("en", {
              month: "short",
              day: "numeric",
              year: "numeric",
            })}
          </time>
        </div>
        <p className={styles.commentContext}>
          {post.parent ? "Replied on" : "Commented on"}{" "}
          <Link href={movieHref}>
            {post.media_title}
            {post.media_year ? ` (${post.media_year})` : ""}
          </Link>
        </p>
        {post.is_spoiler && !revealed ? (
          <button
            className={styles.spoiler}
            onClick={() => setRevealed(true)}
            aria-expanded={false}
          >
            Spoiler · Reveal comment
          </button>
        ) : (
          <div className={styles.commentBody}>
            {post.title && <h4>{post.title}</h4>}
            <p className={!expanded ? styles.commentExcerpt : undefined}>{post.body}</p>
            {long && (
              <button
                className={styles.mintLink}
                aria-expanded={expanded}
                onClick={() => setExpanded((value) => !value)}
              >
                {expanded ? "See less" : "See more"}
              </button>
            )}
            {post.is_spoiler && (
              <button
                className={styles.mintLink}
                onClick={() => setRevealed(false)}
                aria-expanded={true}
              >
                Hide spoiler
              </button>
            )}
          </div>
        )}
        <Link href={`${movieHref}#discussion`} className={styles.mintLink}>
          View discussion <ArrowUpRight size={13} />
        </Link>
        <div className={styles.commentActions}>
          {signInHref ? (
            <Link href={signInHref} aria-label="Sign in to upvote comment">
              <ArrowBigUp size={18} /> {post.upvotes}
            </Link>
          ) : (
            <button
              disabled={busy || !!error}
              aria-label={post.my_vote === 1 ? "Remove upvote" : "Upvote comment"}
              aria-pressed={post.my_vote === 1}
              onClick={() => void vote()}
            >
              <ArrowBigUp size={18} /> {post.upvotes}
            </button>
          )}
          <Link href={`${movieHref}#discussion`}>
            <MessageCircle size={16} /> {post.replies_count} replies
          </Link>
        </div>
        {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
      </div>
    </article>
  );
}

export function ProfileComments({
  profile,
  signInHref,
}: {
  profile: PublicProfile;
  signInHref?: string;
}) {
  const [items, setItems] = useState<PublicMovieComment[]>([]);
  const [offset, setOffset] = useState(0);
  const [next, setNext] = useState<number | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    postsApi
      .byPublicAuthor(profile.username, offset)
      .then((result) => {
        if (!active) return;
        setItems((previous) => [
          ...new Map(
            [...previous, ...result.results.filter((post) => !post.is_deleted)].map((post) => [
              post.id,
              post,
            ]),
          ).values(),
        ]);
        const end = offset + result.results.length;
        setNext(result.results.length && end < result.count ? end : null);
      })
      .catch(() => {
        if (active) setError("Comments couldn’t be loaded. Please try again.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [profile.username, offset, attempt]);
  function load(value: number) {
    setLoading(true);
    setError("");
    setOffset(value);
    setAttempt((n) => n + 1);
  }
  return (
    <section aria-labelledby="movie-comments-heading">
      <div className={styles.sectionHeading}>
        <h2 id="movie-comments-heading">Comments</h2>
      </div>
      <p className={styles.sectionIntro}>Posts and replies shared on movies and TV series.</p>
      {items.map((post) => (
        <Comment key={post.id} comment={post} profile={profile} signInHref={signInHref} />
      ))}
      {loading && (
        <p role="status" className={styles.loading}>
          Loading comments…
        </p>
      )}
      {error && (
        <FeedbackAlert tone="error">
          {error} <button onClick={() => load(offset)}>Try again</button>
        </FeedbackAlert>
      )}
      {!loading && !error && !items.length && <p className={styles.panelEmpty}>No comments yet.</p>}
      {!loading && !error && next !== null && (
        <button className={styles.loadMore} onClick={() => load(next)}>
          Load more comments
        </button>
      )}
    </section>
  );
}

export function FollowerPreview({
  username,
  count,
  viewAll,
}: {
  username: string;
  count: number | undefined;
  viewAll: () => void;
}) {
  const [users, setUsers] = useState<PublicProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    socialApi
      .list(username, "followers")
      .then((result) => {
        if (active) setUsers(result.users.slice(0, 4));
      })
      .catch(() => {
        if (active) setError(true);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [username, count, attempt]);
  return (
    <section className={styles.followerPanel}>
      <h2>Followers</h2>
      {count !== undefined && <p>{count.toLocaleString()} people</p>}
      {loading && <p role="status">Loading followers…</p>}
      {error && (
        <FeedbackAlert tone="error">
          Couldn’t load followers.{" "}
          <button
            onClick={() => {
              setError(false);
              setLoading(true);
              setAttempt((n) => n + 1);
            }}
          >
            Try again
          </button>
        </FeedbackAlert>
      )}
      {!loading && !error && !users.length && <p>No followers yet.</p>}
      <ul className={styles.memberList}>
        {users.map((user) => (
          <li key={user.username}>
            <Link href={`/users/${encodeURIComponent(user.username)}`}>
              <ProfileAvatar user={user} small />
              <span>
                <strong>{user.display_name || user.username}</strong>
                <span>@{user.username}</span>
              </span>
              <ArrowUpRight size={16} />
            </Link>
          </li>
        ))}
      </ul>
      <button className={styles.mintLink} onClick={viewAll}>
        View all followers <ArrowUpRight size={16} />
      </button>
    </section>
  );
}
