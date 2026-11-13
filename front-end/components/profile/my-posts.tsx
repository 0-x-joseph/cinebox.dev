"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useEffect, useState } from "react";
import Link from "@/components/ui/app-link";
import { communityApi, mediaHref } from "@/lib/community-api";
import type { Post } from "@/lib/posts-api";
import { Button } from "@/components/ui/button";

export function MyPosts() {
  const [items, setItems] = useState<Post[]>([]);
  const [count, setCount] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    communityApi
      .posts(offset)
      .then((page) => {
        if (active) {
          setItems(page.results.filter((post) => !post.is_deleted));
          setCount(page.count);
          setError(false);
        }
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
  }, [offset, revision]);
  return (
    <section className="space-y-5 p-5 sm:p-8">
      <h2 className="text-2xl font-semibold">My posts</h2>
      <p className="text-sm text-white/60">
        Your posts and replies, newest first. Open a discussion to reply, edit, or delete.
      </p>
      {loading ? (
        <p role="status">Loading posts…</p>
      ) : error ? (
        <FeedbackAlert tone="error">
          Couldn’t load your posts.{" "}
          <button
            className="underline"
            onClick={() => {
              setLoading(true);
              setRevision((value) => value + 1);
            }}
          >
            Retry posts
          </button>
        </FeedbackAlert>
      ) : (
        <>
          {!items.length && <p>You have no posts on this page.</p>}
          <ul className="space-y-4">
            {items.map((item) => {
              const href = mediaHref(item.media);
              return (
                <li key={item.id} className="rounded-xl border border-white/10 p-4">
                  <p className="text-xs text-white/50">
                    {item.parent ? "Reply" : "Post"} · {new Date(item.created_at).toLocaleString()}
                  </p>
                  <h3 className="mt-2 font-semibold">
                    {item.is_deleted ? "Deleted post" : item.title || "Discussion reply"}
                  </h3>
                  {!item.is_deleted && (
                    <p className="mt-2 whitespace-pre-wrap break-words text-sm text-white/70">
                      {item.body}
                    </p>
                  )}
                  <p className="mt-3 text-xs text-white/60">
                    {item.score} score · {item.replies_count} replies
                  </p>
                  {href && (
                    <Link
                      href={`${href}#discussion`}
                      className="mt-3 inline-block text-sm text-[#45f0d0]"
                    >
                      Open discussion
                    </Link>
                  )}
                </li>
              );
            })}
          </ul>
          <div className="flex flex-wrap items-center gap-3">
            <Button
              variant="outline"
              disabled={!offset}
              onClick={() => {
                setLoading(true);
                setOffset((value) => Math.max(0, value - 20));
              }}
            >
              Previous posts
            </Button>
            <span className="text-sm">
              {count ? `${offset + 1}–${offset + items.length} of ${count}` : "0 posts"}
            </span>
            <Button
              variant="outline"
              disabled={offset + 20 >= count}
              onClick={() => {
                setLoading(true);
                setOffset((value) => value + 20);
              }}
            >
              Next posts
            </Button>
          </div>
        </>
      )}
    </section>
  );
}
