"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { useEffect, useRef, useState } from "react";
import Link from "@/components/ui/app-link";
import { blocksApi, type BlockStatus, type BlockedUser } from "@/lib/community-api";
import { Button } from "@/components/ui/button";

export function BlockControl({
  userId,
  username,
  onStatus,
}: {
  userId: string | number;
  username: string;
  onStatus: (value: BlockStatus | null) => void;
}) {
  const [status, setStatus] = useState<BlockStatus | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const lock = useRef(false);
  useEffect(() => {
    let active = true;
    blocksApi
      .status(userId)
      .then((value) => {
        if (active) {
          setStatus(value);
          onStatus(value);
          setError("");
        }
      })
      .catch(() => {
        if (active) setError("Couldn’t check block status.");
      });
    return () => {
      active = false;
    };
  }, [userId, attempt, onStatus]);
  async function change() {
    if (!status || lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    onStatus(null);
    try {
      if (status.has_blocked) await blocksApi.unblock(userId);
      else await blocksApi.block(userId);
      const next = await blocksApi.status(userId);
      setStatus(next);
      onStatus(next);
      setConfirm(false);
    } catch {
      setError("Couldn’t confirm the change. Refresh block status before trying again.");
      setStatus(null);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <div className="space-y-2 text-sm">
      {error && (
        <FeedbackAlert tone="error">
          {error}{" "}
          <button className="underline" onClick={() => setAttempt((value) => value + 1)}>
            Refresh block status
          </button>
        </FeedbackAlert>
      )}
      {status && (
        <Button
          variant={status.has_blocked ? "outline" : "destructive"}
          disabled={busy}
          onClick={() => (status.has_blocked ? void change() : setConfirm(true))}
        >
          {busy ? "Updating…" : status.has_blocked ? `Unblock @${username}` : `Block @${username}`}
        </Button>
      )}
      {confirm && status && !status.has_blocked && (
        <div className="rounded-lg border border-white/15 p-3">
          <p>Block @{username}? You won’t be able to follow or message each other while blocked.</p>
          <div className="mt-2 flex gap-2">
            <Button variant="destructive" disabled={busy} onClick={() => void change()}>
              Confirm block
            </Button>
            <Button variant="ghost" disabled={busy} onClick={() => setConfirm(false)}>
              Cancel
            </Button>
          </div>
        </div>
      )}
      {status?.is_blocked && (
        <p className="text-white/60">
          {status.has_blocked
            ? "You have blocked this member."
            : "Interactions with this member are unavailable."}
        </p>
      )}
    </div>
  );
}

export function BlockedUsers() {
  const [items, setItems] = useState<BlockedUser[]>([]);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const lock = useRef(false);
  useEffect(() => {
    let active = true;
    async function load() {
      const all: BlockedUser[] = [];
      for (let page = 1; active; page++) {
        const batch = await blocksApi.list(page);
        all.push(...batch);
        if (batch.length < 20) break;
      }
      if (active) {
        setItems(all);
        setError("");
      }
    }
    load()
      .catch(() => {
        if (active) setError("Couldn’t load blocked users.");
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, [revision]);
  async function unblock(id: string) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      await blocksApi.unblock(id);
      setItems((current) => current.filter((item) => item.user_id !== id));
    } catch {
      setError("Couldn’t unblock this member. Please try again.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <section className="p-5 sm:p-8">
      <h2 className="text-2xl font-semibold">Blocked users</h2>
      <p className="mt-2 text-sm text-white/60">Manage the members you’ve blocked.</p>
      {loading && (
        <p role="status" className="mt-5">
          Loading blocked users…
        </p>
      )}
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
            Retry
          </button>
        </FeedbackAlert>
      )}
      {!loading && !error && !items.length && <p className="mt-5">You haven’t blocked anyone.</p>}
      <ul className="mt-5 space-y-3">
        {items.map((item) => (
          <li
            key={item.user_id}
            className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-white/10 p-4"
          >
            <Link href={`/users/${encodeURIComponent(item.username)}`} className="break-all">
              @{item.username}
            </Link>
            <Button variant="outline" disabled={busy} onClick={() => void unblock(item.user_id)}>
              Unblock @{item.username}
            </Button>
          </li>
        ))}
      </ul>
    </section>
  );
}
