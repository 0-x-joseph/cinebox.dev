"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import Link from "@/components/ui/app-link";
import { useRef, useState } from "react";
import {
  ArrowBigDown,
  ArrowBigUp,
  ChevronDown,
  ChevronUp,
  MessageCircle,
  MoreHorizontal,
  Pencil,
  Trash2,
} from "lucide-react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuTrigger,
  DropdownMenuContent,
  DropdownMenuItem,
} from "@/components/ui/dropdown-menu";
import { postsApi, type Post } from "@/lib/posts-api";
import { ProfileError } from "@/lib/users-api";
import { PostComposer } from "./post-composer";
import styles from "./media-discussion.module.css";

function PostItem({
  post: savedPost,
  viewer,
  loginHref,
  onUpdate,
  onReply,
  disabled = false,
  parentName,
}: {
  post: Post;
  viewer: string | null;
  loginHref: string;
  onUpdate: (post: Post) => void;
  onReply: (post: Post) => void;
  disabled?: boolean;
  parentName?: string | null;
}) {
  const [mode, setMode] = useState<"reply" | "edit" | "delete" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const [preview, setPreview] = useState<Post | null>(null);
  const [expanded, setExpanded] = useState(false);
  const lock = useRef(false);
  const article = useRef<HTMLElement>(null);
  const post = preview ?? savedPost;
  const owner = viewer !== null && viewer === post.author_username;
  function closeEditor() {
    setMode(null);
    requestAnimationFrame(() => article.current?.focus({ preventScroll: true }));
  }
  async function mutate(action: () => Promise<Post>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError(null);
    try {
      onUpdate(await action());
      if (mode) closeEditor();
    } catch (caught) {
      setError(
        caught instanceof Error
          ? caught
          : new Error("We couldn’t save this change. Please try again."),
      );
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  async function vote(value: 1 | -1) {
    if (lock.current) return;
    const nextVote = savedPost.my_vote === value ? 0 : value;
    setPreview({
      ...savedPost,
      my_vote: nextVote,
      score: savedPost.score - (savedPost.my_vote ?? 0) + nextVote,
      upvotes: savedPost.upvotes - Number(savedPost.my_vote === 1) + Number(nextVote === 1),
      downvotes: savedPost.downvotes - Number(savedPost.my_vote === -1) + Number(nextVote === -1),
    });
    await mutate(() => postsApi.vote(savedPost, value));
    setPreview(null);
  }
  const locked = disabled || busy || mode !== null;
  const longBody = post.body.length > 500 || post.body.split("\n").length > 6;
  const date = new Date(post.created_at);
  if (post.is_deleted) return null;
  return (
    <article
      ref={article}
      tabIndex={-1}
      id={`post-${post.id}`}
      aria-label={
        post.is_deleted
          ? "Deleted post"
          : post.title || `Reply by ${post.author_username ?? "a viewer"}`
      }
      className={styles.post}
    >
      <div className="flex items-start gap-3">
        <span
          aria-hidden="true"
          className={styles.avatar}
          data-muted={post.is_deleted || undefined}
        >
          {post.is_deleted ? "–" : (post.author_username ?? "?").slice(0, 2).toUpperCase()}
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex items-start justify-between gap-1">
            <div className="flex min-w-0 flex-wrap items-baseline gap-x-1.5 gap-y-0.5 text-sm">
              {!post.is_deleted && post.author_username ? (
                <Link
                  href={`/users/${encodeURIComponent(post.author_username)}`}
                  className="truncate font-bold hover:underline"
                >
                  {post.author_username}
                </Link>
              ) : (
                <span className="text-muted-foreground">
                  {post.is_deleted ? "Deleted post" : "A viewer"}
                </span>
              )}
              {owner && !post.is_deleted && <span className="text-xs text-primary">you</span>}
              <span className="text-muted-foreground" aria-hidden="true">
                ·
              </span>
              <time
                className="text-xs text-muted-foreground"
                dateTime={post.created_at}
                title={date.toLocaleString()}
              >
                {date.toLocaleDateString("en", {
                  month: "short",
                  day: "numeric",
                  ...(date.getFullYear() !== new Date().getFullYear()
                    ? { year: "numeric" as const }
                    : {}),
                })}
              </time>
              {!post.is_deleted && post.updated_at !== post.created_at && (
                <span className="text-xs text-muted-foreground">edited</span>
              )}
            </div>
            {!post.is_deleted && owner && (
              <DropdownMenu modal={false}>
                <DropdownMenuTrigger
                  render={
                    <Button
                      variant="ghost"
                      size="icon"
                      className="-mt-3 -mr-2 size-11 rounded-full text-muted-foreground"
                    />
                  }
                  aria-label="Post options"
                  disabled={locked}
                >
                  <MoreHorizontal />
                </DropdownMenuTrigger>
                <DropdownMenuContent
                  align="end"
                  className={`${styles.discussion} w-52 border border-border bg-background p-1.5 text-foreground shadow-xl`}
                >
                  {owner && (
                    <>
                      <DropdownMenuItem
                        className="min-h-11 gap-3 px-3"
                        onClick={() => setMode("edit")}
                      >
                        <Pencil />
                        Edit post
                      </DropdownMenuItem>
                      <DropdownMenuItem
                        variant="destructive"
                        className="min-h-11 gap-3 px-3"
                        onClick={() => setMode("delete")}
                      >
                        <Trash2 />
                        Delete post
                      </DropdownMenuItem>
                    </>
                  )}
                </DropdownMenuContent>
              </DropdownMenu>
            )}
          </div>
          {parentName && (
            <p className="mb-2 text-xs text-muted-foreground">
              Replying to <span className="text-primary">@{parentName}</span>
            </p>
          )}
          {
            <>
              {post.title && (
                <h3 className="break-words text-[15px] font-semibold leading-6 [overflow-wrap:anywhere]">
                  {post.title}
                </h3>
              )}
              {post.body && (
                <p
                  id={`post-body-${post.id}`}
                  className={`mt-1 whitespace-pre-wrap break-words text-[15px] leading-6 text-foreground/90 [overflow-wrap:anywhere] ${longBody && !expanded ? "line-clamp-6" : ""}`}
                >
                  {post.body}
                </p>
              )}
              {longBody && (
                <Button
                  variant="link"
                  className="h-auto min-h-11 px-0 font-normal"
                  aria-expanded={expanded}
                  aria-controls={`post-body-${post.id}`}
                  onClick={() => setExpanded(!expanded)}
                >
                  {expanded ? "Show less" : "Show more"}
                </Button>
              )}
              <div className={styles.actions}>
                <div
                  role="group"
                  aria-label="Post voting"
                  className={styles.voteGroup}
                  data-vote={post.my_vote ?? 0}
                  data-reply={post.depth > 0 || undefined}
                  aria-busy={busy}
                >
                  {viewer ? (
                    <Button
                      variant="ghost"
                      className={styles.voteAction}
                      aria-label={post.my_vote === 1 ? "Remove upvote" : "Upvote"}
                      aria-pressed={post.my_vote === 1}
                      disabled={locked}
                      onClick={() => void vote(1)}
                    >
                      <ArrowBigUp fill={post.my_vote === 1 ? "currentColor" : "none"} />
                    </Button>
                  ) : (
                    <Link
                      href={loginHref}
                      className={styles.voteAction}
                      aria-label="Sign in to upvote"
                    >
                      <ArrowBigUp />
                    </Link>
                  )}
                  <span
                    className={styles.voteScore}
                    aria-live="polite"
                    aria-atomic="true"
                    aria-label={`Score: ${post.score}`}
                    title={`${post.upvotes} upvotes · ${post.downvotes} downvotes`}
                  >
                    {new Intl.NumberFormat("en", {
                      notation: "compact",
                      maximumFractionDigits: 1,
                    }).format(post.score)}
                  </span>
                  {viewer ? (
                    <Button
                      variant="ghost"
                      className={styles.voteAction}
                      aria-label={post.my_vote === -1 ? "Remove downvote" : "Downvote"}
                      aria-pressed={post.my_vote === -1}
                      disabled={locked}
                      onClick={() => void vote(-1)}
                    >
                      <ArrowBigDown fill={post.my_vote === -1 ? "currentColor" : "none"} />
                    </Button>
                  ) : (
                    <Link
                      href={loginHref}
                      className={styles.voteAction}
                      aria-label="Sign in to downvote"
                    >
                      <ArrowBigDown />
                    </Link>
                  )}
                </div>
                {post.depth < 10 &&
                  (viewer ? (
                    <Button
                      variant="ghost"
                      className={styles.replyAction}
                      aria-label="Reply"
                      disabled={locked}
                      onClick={() => setMode("reply")}
                    >
                      <MessageCircle />
                      <span>{post.replies_count || "Reply"}</span>
                    </Button>
                  ) : (
                    <Link
                      href={loginHref}
                      className={styles.replyAction}
                      aria-label="Sign in to reply"
                    >
                      <MessageCircle className="size-4" />
                      <span>Reply</span>
                    </Link>
                  ))}
              </div>
            </>
          }
          {error && (
            <FeedbackAlert tone="error">
              {error.message}{" "}
              {error instanceof ProfileError && error.status === 401 && (
                <Link href={loginHref} className="underline">
                  Sign in
                </Link>
              )}
            </FeedbackAlert>
          )}
        </div>
      </div>
      {(mode === "reply" || mode === "edit") && (
        <div className={styles.inlineComposer}>
          <PostComposer
            mode={mode}
            initial={mode === "edit" ? post : undefined}
            viewer={viewer}
            loginHref={loginHref}
            onCancel={closeEditor}
            onSubmit={(fields) =>
              mode === "edit" ? postsApi.edit(post.id, fields) : postsApi.reply(post.id, fields)
            }
            onSaved={(saved) => {
              if (mode === "reply") onReply(saved);
              else onUpdate(saved);
              closeEditor();
            }}
          />
        </div>
      )}
      {mode === "delete" && (
        <div
          role="group"
          aria-label="Confirm deletion"
          className="mt-4 space-y-3 rounded-xl border border-destructive/30 bg-destructive/5 p-4"
        >
          <p className="text-sm">
            Delete this post? It will disappear from the discussion. This can’t be undone.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="destructive"
              className="min-h-11 rounded-full"
              disabled={busy}
              onClick={() => void mutate(() => postsApi.remove(post.id))}
            >
              {busy ? "Deleting…" : "Delete permanently"}
            </Button>
            <Button
              variant="ghost"
              className="min-h-11 rounded-full"
              disabled={busy}
              onClick={() => {
                closeEditor();
                setError(null);
              }}
            >
              Keep post
            </Button>
          </div>
        </div>
      )}
    </article>
  );
}

export function PostThread({
  post,
  viewer,
  loginHref,
  onUpdate,
}: {
  post: Post;
  viewer: string | null;
  loginHref: string;
  onUpdate: (post: Post) => void;
}) {
  const [replies, setReplies] = useState<Post[]>([]);
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const lock = useRef(false);
  async function load(focusId?: number) {
    if (lock.current) return;
    lock.current = true;
    setOpen(true);
    setLoading(true);
    setError("");
    try {
      const thread = await postsApi.thread(post.id);
      const root = thread.find((item) => item.id === post.id);
      if (root)
        onUpdate({
          ...root,
          replies_count: thread.filter((item) => item.id !== post.id && !item.is_deleted).length,
        });
      setReplies(thread.filter((item) => item.id !== post.id && !item.is_deleted));
      if (focusId)
        requestAnimationFrame(() =>
          document.getElementById(`post-${focusId}`)?.focus({ preventScroll: true }),
        );
    } catch (caught) {
      setError(
        caught instanceof Error ? caught.message : "Replies couldn’t load. Please try again.",
      );
    } finally {
      lock.current = false;
      setLoading(false);
    }
  }
  function updated(saved: Post) {
    if (saved.id === post.id) onUpdate(saved);
    else {
      setReplies((current) =>
        saved.is_deleted
          ? current.filter((item) => item.id !== saved.id)
          : current.map((item) => (item.id === saved.id ? saved : item)),
      );
      if (saved.is_deleted) void load();
    }
    setNotice(saved.is_deleted ? "Post deleted." : "Changes saved.");
  }
  function replied(saved: Post) {
    setNotice("Reply posted.");
    void load(saved.id);
  }
  const authors = new Map(
    [post, ...replies].map((item) => [item.id, item.is_deleted ? null : item.author_username]),
  );
  if (post.is_deleted) return null;
  return (
    <div className="min-w-0 border-b border-border last:border-b-0">
      <PostItem
        post={post}
        viewer={viewer}
        loginHref={loginHref}
        onUpdate={updated}
        onReply={replied}
        disabled={loading}
      />
      <FeedbackAlert tone="success">{notice}</FeedbackAlert>
      {(post.replies_count > 0 || open) && (
        <Button
          variant="ghost"
          className="mb-2 ml-14 min-h-11 rounded-full text-xs text-primary sm:ml-16"
          aria-expanded={open}
          aria-controls={`thread-${post.id}`}
          disabled={loading}
          onClick={() => {
            if (open) setOpen(false);
            else void load();
          }}
        >
          {open ? <ChevronUp /> : <ChevronDown />}
          {loading
            ? "Loading replies…"
            : open
              ? "Hide replies"
              : `View ${post.replies_count} ${post.replies_count === 1 ? "reply" : "replies"}`}
        </Button>
      )}
      {open && (
        <div
          id={`thread-${post.id}`}
          className={styles.thread}
          aria-label="Replies"
          aria-busy={loading}
        >
          {loading && (
            <p role="status" className="px-4 py-4 text-sm text-muted-foreground">
              Loading conversation…
            </p>
          )}
          {error && (
            <FeedbackAlert tone="error">
              {error}
              <Button variant="ghost" className="ml-2 min-h-11" onClick={() => void load()}>
                Retry replies
              </Button>
            </FeedbackAlert>
          )}
          {!loading &&
            replies.map((reply) => (
              <div key={reply.id} className="border-t border-border/50">
                <PostItem
                  post={reply}
                  viewer={viewer}
                  loginHref={loginHref}
                  onUpdate={updated}
                  onReply={replied}
                  parentName={reply.parent === null ? null : authors.get(reply.parent)}
                />
              </div>
            ))}
          {!loading && !error && replies.length === 0 && (
            <p className="px-4 py-4 text-sm text-muted-foreground">
              No replies yet. Add your perspective.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
