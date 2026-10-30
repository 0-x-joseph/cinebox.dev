"use client";

import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { gdprApi, type DataExport } from "@/lib/gdpr-api";
import styles from "./profile.module.css";

const date = (value: string) => new Date(value).toLocaleString();

export function DataExports() {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  const [items, setItems] = useState<DataExport[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [confirmId, setConfirmId] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();
    gdprApi
      .list(controller.signal)
      .then(setItems)
      .catch((error) => {
        if (!controller.signal.aborted) setError(error.message);
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [attempt]);

  useEffect(() => {
    if (busy || !items.some((item) => item.status === "pending")) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      gdprApi
        .list(controller.signal)
        .then(setItems)
        .catch((error) => {
          if (!controller.signal.aborted) setError(error.message);
        });
    }, 5000);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [items, busy, attempt]);

  async function run(action: () => Promise<void>) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await action();
    } catch (error) {
      setError(error instanceof Error ? error.message : "Please try again.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className={styles.editor} aria-labelledby="exports-title">
      <div className={styles.sectionTitle}>
        <div>
          <p className={styles.eyebrow}>YOUR PERSONAL DATA</p>
          <h1 id="exports-title">Download your data</h1>
        </div>
      </div>
      <p className="my-6 text-sm leading-7 text-white/65">
        Request a copy of your personal data as a compressed JSON archive. Preparation may take a
        few minutes. Download it here or have a temporary download link emailed to your account
        address.
      </p>
      <div className="flex flex-wrap gap-3">
        <Button
          disabled={busy || loading || items.some((item) => item.status === "pending")}
          onClick={() =>
            void run(async () => {
              const item = await gdprApi.create();
              setItems((all) => [item, ...all.filter((other) => other.id !== item.id)]);
              setMessage("Export requested. Its status will update automatically.");
            })
          }
        >
          Request data export
        </Button>
        <Button
          variant="outline"
          disabled={busy || loading}
          onClick={() => {
            setError("");
            setLoading(true);
            setAttempt((value) => value + 1);
          }}
        >
          Refresh
        </Button>
      </div>
      {error && (
        <FeedbackAlert tone="error" className="mt-5">
          {error}
        </FeedbackAlert>
      )}
      <p role="status" className="my-5 text-sm text-[#45f0d0]">
        {busy ? "Please wait…" : loading ? "Loading exports…" : message}
      </p>
      {!loading && !error && !items.length && (
        <p className="text-sm text-white/60">You have no exports yet.</p>
      )}
      <ul className="divide-y divide-white/10">
        {items.map((item) => {
          const expired = new Date(item.expires_at).getTime() <= now;
          const ready = item.status === "ready" && !expired;
          return (
            <li key={item.id} className="py-6">
              <div className="flex flex-wrap justify-between gap-3">
                <h2 className="font-medium">Requested {date(item.created_at)}</h2>
                <span className="text-sm text-[#45f0d0]">
                  {expired
                    ? "Expired"
                    : item.status === "pending"
                      ? "Preparing"
                      : item.status === "ready"
                        ? "Ready"
                        : "Failed"}
                </span>
              </div>
              <p className="mt-2 text-sm text-white/55">
                Expires {date(item.expires_at)}
                {item.size_bytes != null ? ` · ${(item.size_bytes / 1024).toFixed(1)} KB` : ""}
              </p>
              {item.status === "failed" && (
                <p className="mt-2 text-sm text-white/65">
                  This export could not be prepared. Request a new one.
                </p>
              )}
              <div className="mt-4 flex flex-wrap gap-3">
                <Button
                  variant="outline"
                  disabled={busy || !ready}
                  onClick={() =>
                    void run(async () => {
                      await gdprApi.download(item.id);
                      setMessage("Download started.");
                    })
                  }
                >
                  Download archive
                </Button>
                <Button
                  variant="outline"
                  disabled={busy || !ready}
                  onClick={() =>
                    void run(async () => {
                      await gdprApi.email(item.id);
                      setMessage(
                        "Email queued. A temporary link will be sent to your account address.",
                      );
                    })
                  }
                >
                  Email download link
                </Button>
                <Button variant="ghost" disabled={busy} onClick={() => setConfirmId(item.id)}>
                  Delete export
                </Button>
              </div>
              {confirmId === item.id && (
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <p className="text-sm">Delete this archive and invalidate its download link?</p>
                  <Button
                    variant="destructive"
                    disabled={busy}
                    onClick={() =>
                      void run(async () => {
                        await gdprApi.revoke(item.id);
                        setItems((all) => all.filter((other) => other.id !== item.id));
                        setConfirmId(null);
                        setMessage("Export deleted.");
                      })
                    }
                  >
                    Confirm deletion
                  </Button>
                  <Button variant="ghost" disabled={busy} onClick={() => setConfirmId(null)}>
                    Cancel
                  </Button>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
