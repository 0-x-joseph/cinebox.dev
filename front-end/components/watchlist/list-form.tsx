"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import { useRef, useState, type FormEvent } from "react";
import { Globe2, LockKeyhole, Users } from "lucide-react";
import { usersApi } from "@/lib/users-api";
import {
  visibilityLabels,
  watchlistApi,
  type Visibility,
  type Watchlist,
} from "@/lib/watchlist-api";
import { Dialog } from "./dialog";
import styles from "./watchlist.module.css";

export function ListForm({
  list,
  onSaved,
  onClose,
}: {
  list?: Watchlist;
  onSaved: (list: Watchlist) => void;
  onClose: () => void;
}) {
  const [name, setName] = useState(list?.name ?? "");
  const [description, setDescription] = useState(list?.description ?? "");
  const [visibility, setVisibility] = useState<Visibility>(list?.visibility ?? "private");
  const [busy, setBusy] = useState(false);
  const lock = useRef(false);
  const [error, setError] = useState("");
  async function save(event: FormEvent) {
    event.preventDefault();
    if (lock.current || !name.trim()) return;
    lock.current = true;
    setBusy(true);
    setError("");
    try {
      const fields = { name: name.trim(), description: description.trim(), visibility };
      const me = list ? null : await usersApi.me();
      if (!list && !me) throw new Error("Sign in to create a watchlist.");
      const saved = list
        ? await watchlistApi.edit(list.id, fields)
        : await watchlistApi.create(me!.username, fields);
      onSaved(saved);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "We couldn’t save this list.");
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  return (
    <Dialog
      title={list ? "Edit watchlist" : "Make room for a new obsession."}
      onClose={onClose}
      busy={busy}
    >
      <form onSubmit={save} className={styles.form}>
        <fieldset disabled={busy}>
          <label>
            List name
            <input
              required
              maxLength={100}
              value={name}
              onChange={(event) => setName(event.target.value)}
              placeholder="Sunday night cinema"
            />
          </label>
          <label>
            Description <span>Optional</span>
            <textarea
              rows={3}
              maxLength={2000}
              value={description}
              onChange={(event) => setDescription(event.target.value)}
              placeholder="What brings these stories together?"
            />
          </label>
          <fieldset className={styles.visibility}>
            <legend>Who can see this list?</legend>
            {(Object.keys(visibilityLabels) as Visibility[]).map((value) => {
              const Icon = value === "private" ? LockKeyhole : value === "public" ? Globe2 : Users;
              return (
                <label key={value} data-selected={visibility === value}>
                  <Icon size={19} />
                  <span>
                    <strong>{visibilityLabels[value]}</strong>
                    <small>
                      {value === "private"
                        ? "Just you. Your own little collection."
                        : value === "public"
                          ? "Anyone, including people without an account."
                          : "You and people who follow you."}
                    </small>
                  </span>
                  <input
                    type="radio"
                    name="visibility"
                    value={value}
                    checked={visibility === value}
                    onChange={() => setVisibility(value)}
                  />
                </label>
              );
            })}
          </fieldset>
        </fieldset>
        {error && <FeedbackAlert tone="error">{error}</FeedbackAlert>}
        <div className={styles.formActions}>
          <button type="button" className={styles.secondary} onClick={onClose} disabled={busy}>
            Cancel
          </button>
          <button className={styles.primary} disabled={busy || !name.trim()}>
            {busy ? "Saving…" : list ? "Save changes" : "Create watchlist"}
          </button>
        </div>
      </form>
    </Dialog>
  );
}
