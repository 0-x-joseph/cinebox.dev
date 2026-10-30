"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useCallback, useEffect, useRef, useState } from "react";
import { Bell } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { notificationsApi, type InboxNotification } from "@/lib/notifications-api";

function description(item: InboxNotification) {
  const actions: Record<string, string> = {
    follow: "followed you",
    like: "liked your post",
    reply: "replied to your post",
    mention: "mentioned you in a post",
    followed_user: "followed you",
    unfollowed_user: "unfollowed you",
    post_created: item.subject.parent_id ? "replied to a post" : "created a post",
    post_updated: "updated a post",
    post_deleted: "deleted a post",
    liked_post: "upvoted your post",
    downvote_post: "downvoted your post",
  };
  return actions[item.event_type] ?? item.event_type.replaceAll("_", " ");
}

export function Notifications() {
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<InboxNotification[]>([]);
  const [count, setCount] = useState<number | null>(null);
  const [page, setPage] = useState(0);
  const [hasMore, setHasMore] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const inboxRequest = useRef<AbortController | null>(null);
  const busy = useRef(false);
  const countVersion = useRef(0);
  const refreshCount = useCallback(async (signal?: AbortSignal) => {
    const version = ++countVersion.current;
    const result = await notificationsApi.count(signal);
    if (!signal?.aborted && version === countVersion.current) setCount(result.unread_count);
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    const refresh = () => {
      if (!document.hidden) void refreshCount(controller.signal).catch(() => {});
    };
    refresh();
    const interval = window.setInterval(refresh, 30000);
    window.addEventListener("focus", refresh);
    return () => {
      controller.abort();
      clearInterval(interval);
      window.removeEventListener("focus", refresh);
    };
  }, [refreshCount]);

  const load = useCallback(
    async (nextPage: number, signal?: AbortSignal) => {
      setLoading(true);
      setError("");
      try {
        const result = await notificationsApi.list(nextPage, signal);
        if (signal?.aborted) return;
        setItems((previous) =>
          nextPage === 1
            ? result.results
            : [
                ...previous,
                ...result.results.filter(
                  (item) => !previous.some((existing) => existing.id === item.id),
                ),
              ],
        );
        setPage(nextPage);
        setHasMore(!!result.next);
        await refreshCount(signal);
      } catch (cause) {
        if (!signal?.aborted)
          setError(cause instanceof Error ? cause.message : "Couldn’t load notifications.");
      } finally {
        if (!signal?.aborted) setLoading(false);
      }
    },
    [refreshCount],
  );

  useEffect(() => () => inboxRequest.current?.abort(), []);

  function changeOpen(value: boolean) {
    setOpen(value);
    inboxRequest.current?.abort();
    if (value) {
      const controller = new AbortController();
      inboxRequest.current = controller;
      void load(1, controller.signal);
    }
  }

  async function markRead(item?: InboxNotification) {
    if (busy.current || loading || item?.read) return;
    busy.current = true;
    setSaving(true);
    setError("");
    ++countVersion.current;
    try {
      if (item) await notificationsApi.read(item.id);
      else await notificationsApi.readAll();
      setItems((previous) =>
        previous.map((entry) => (!item || entry.id === item.id ? { ...entry, read: true } : entry)),
      );
      setCount((previous) => (item ? (previous === null ? null : Math.max(0, previous - 1)) : 0));
      await refreshCount();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Couldn’t mark notifications read.");
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }

  return (
    <Popover open={open} onOpenChange={changeOpen}>
      <PopoverTrigger asChild>
        <button
          type="button"
          aria-label={`Open notifications${count ? `, ${count} unread` : ""}`}
          className="relative grid size-12 sm:size-14 place-items-center rounded-full border border-white/15 bg-white/5 text-[#45f0d0] hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-[#45f0d0]"
        >
          <Bell size={20} aria-hidden />
          {!!count && (
            <span className="absolute -right-1 -top-1 min-w-5 rounded-full bg-[#45f0d0] px-1 text-center text-[10px] font-bold leading-5 text-[#080c0d]">
              {count > 99 ? "99+" : count}
            </span>
          )}
        </button>
      </PopoverTrigger>
      <PopoverContent
        align="end"
        sideOffset={12}
        aria-label="Notifications"
        className="w-[min(24rem,calc(100vw-1.5rem))] border-white/15 bg-[#102022] p-1 text-white"
      >
        <div className="flex items-center justify-between gap-3 px-3 py-3">
          <h2 className="text-sm font-semibold">Notifications</h2>
          {!!count && (
            <button
              type="button"
              disabled={saving || loading}
              onClick={() => void markRead()}
              className="text-xs text-[#45f0d0] hover:underline disabled:opacity-50"
            >
              Mark all as read
            </button>
          )}
        </div>
        <div role="separator" className="h-px bg-white/10" />
        {error && (
          <FeedbackAlert tone="error">
            {error}{" "}
            <button
              disabled={loading || saving}
              onClick={() => void load(page || 1)}
              className="underline"
            >
              Retry
            </button>
          </FeedbackAlert>
        )}
        {!loading && !error && !items.length && (
          <p className="p-6 text-center text-sm text-white/60">
            You’re all caught up. No notifications yet.
          </p>
        )}
        <ul
          aria-label="Inbox"
          aria-busy={loading}
          className="max-h-[min(26rem,60dvh)] overflow-y-auto"
        >
          {items.map((item) => (
            <li key={item.id}>
              <button
                type="button"
                disabled={saving || loading}
                onClick={() => void markRead(item)}
                className="flex w-full items-start gap-3 rounded-md px-3 py-3 text-left text-sm hover:bg-white/5 focus-visible:outline-2 focus-visible:outline-[#45f0d0] disabled:opacity-60"
              >
                <span className="min-w-0 flex-1 space-y-1">
                  <span className="block text-white/80">
                    <strong className="text-white">
                      {item.actor?.display_name || item.actor?.username || "Someone"}
                    </strong>{" "}
                    {description(item)}.
                  </span>
                  {item.subject.available ? (
                    (item.subject.title || item.subject.excerpt || item.subject.media?.title) && (
                      <span className="line-clamp-2 block text-xs text-white/60">
                        {item.subject.title || item.subject.excerpt || item.subject.media?.title}
                      </span>
                    )
                  ) : (
                    <span className="block text-xs text-white/50">Content no longer available</span>
                  )}
                  <time dateTime={item.timestamp} className="block text-xs text-white/50">
                    {new Date(item.timestamp).toLocaleString()}
                  </time>
                </span>
                {!item.read && (
                  <span className="mt-2 size-1.5 shrink-0 rounded-full bg-[#45f0d0]">
                    <span className="sr-only">Unread</span>
                  </span>
                )}
              </button>
            </li>
          ))}
        </ul>
        {loading && (
          <p role="status" className="p-3 text-center text-sm text-white/60">
            Loading notifications…
          </p>
        )}
        {hasMore && (
          <button
            type="button"
            disabled={loading || saving}
            onClick={() => void load(page + 1)}
            className="w-full p-3 text-sm text-[#45f0d0] disabled:opacity-50"
          >
            Load more
          </button>
        )}
      </PopoverContent>
    </Popover>
  );
}
