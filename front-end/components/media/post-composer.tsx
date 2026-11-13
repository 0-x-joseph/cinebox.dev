"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import Link from "@/components/ui/app-link";
import { useId, useRef, useState } from "react";
import { Globe2, LoaderCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { ProfileError } from "@/lib/users-api";
import type { Post, PostFields } from "@/lib/posts-api";
import styles from "./media-discussion.module.css";

export function PostComposer({
  mode = "create",
  initial,
  onSubmit,
  onSaved,
  onCancel,
  loginHref,
  viewer,
  mediaTitle,
}: {
  mode?: "create" | "reply" | "edit";
  initial?: Post;
  onSubmit: (fields: PostFields) => Promise<Post>;
  onSaved: (post: Post) => void;
  onCancel?: () => void;
  loginHref: string;
  viewer?: string | null;
  mediaTitle?: string;
}) {
  const id = useId();
  const needsTitle = mode === "create" || (mode === "edit" && initial?.parent === null);
  const [text, setText] = useState(
    initial
      ? needsTitle
        ? [initial.title, initial.body].filter(Boolean).join("\n")
        : initial.body
      : "",
  );
  const [focused, setFocused] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const lock = useRef(false);
  const [firstLine, ...rest] = text.trim().split("\n");
  const title = needsTitle ? firstLine.trim() : (initial?.title ?? "");
  const body = needsTitle ? rest.join("\n").trim() : text.trim();
  const tooLong = needsTitle && title.length > 300;
  const label = mode === "edit" ? "Save changes" : mode === "reply" ? "Reply" : "Post";

  return (
    <form
      aria-label={
        mode === "create" ? "Start a discussion" : mode === "reply" ? "Write a reply" : "Edit post"
      }
      aria-busy={busy}
      className={styles.composer}
      onKeyDown={(event) => {
        if (
          (event.metaKey || event.ctrlKey) &&
          event.key === "Enter" &&
          !event.nativeEvent.isComposing
        ) {
          event.preventDefault();
          event.currentTarget.requestSubmit();
        }
      }}
      onSubmit={async (event) => {
        event.preventDefault();
        if (lock.current) return;
        if (!text.trim() || tooLong) {
          setError(
            new Error(
              tooLong
                ? "Keep your first line within 300 characters. Move the rest to a new line."
                : "Write something before posting.",
            ),
          );
          return;
        }
        lock.current = true;
        setBusy(true);
        setError(null);
        try {
          const post = await onSubmit({ title, body });
          setText("");
          setFocused(false);
          onSaved(post);
        } catch (caught) {
          setError(
            caught instanceof Error
              ? caught
              : new Error("Your post couldn’t be saved. Please try again."),
          );
        } finally {
          lock.current = false;
          setBusy(false);
        }
      }}
    >
      <span aria-hidden="true" className={styles.avatar}>
        {(viewer ?? "You").slice(0, 2).toUpperCase()}
      </span>
      <div className="min-w-0 flex-1">
        <label htmlFor={`${id}-text`} className="sr-only">
          {needsTitle ? "Your post" : "Your reply"}
        </label>
        <Textarea
          id={`${id}-text`}
          data-post-composer={mode}
          value={text}
          onFocus={() => setFocused(true)}
          onChange={(event) => {
            setText(event.target.value);
            setError(null);
          }}
          placeholder={
            needsTitle
              ? mediaTitle
                ? `What’s your take on ${mediaTitle}?`
                : "What’s on your mind?"
              : "Post your reply"
          }
          required
          disabled={busy}
          autoFocus={mode !== "create"}
          rows={2}
          className={styles.composerInput}
          aria-invalid={tooLong || undefined}
          aria-describedby={needsTitle ? `${id}-hint` : undefined}
        />
        {needsTitle && (
          <p
            id={`${id}-hint`}
            className={`${styles.composerHint} ${tooLong ? "text-destructive" : "text-muted-foreground"}`}
            hidden={!focused && !text}
          >
            {tooLong
              ? "First line is too long. Continue on a new line."
              : "First line = your title. Add a new line for more."}
            <span className="shrink-0 tabular-nums">{title.length}/300</span>
          </p>
        )}
        {(focused || text) && (
          <p className="mb-3 flex items-center gap-1.5 text-xs font-medium text-primary">
            <Globe2 className="size-3.5" />
            {mode === "reply" ? "Your reply is public" : "Everyone can reply"}
          </p>
        )}
        {error && (
          <FeedbackAlert tone="error">
            <p>{error.message}</p>
            {error instanceof ProfileError && error.status === 401 && (
              <Link href={loginHref} className="inline-flex min-h-11 items-center underline">
                Sign in again
              </Link>
            )}
          </FeedbackAlert>
        )}
        <div className={styles.composerFooter}>
          <span className="text-xs text-muted-foreground">
            {mode === "create" ? "Good films start conversations." : "Keep the conversation going."}
          </span>
          <div className="flex items-center gap-2">
            {onCancel && (
              <Button
                type="button"
                variant="ghost"
                className="min-h-11 rounded-full"
                onClick={onCancel}
                disabled={busy}
              >
                Cancel
              </Button>
            )}
            <Button
              type="submit"
              className="min-h-10 rounded-full px-6 font-bold"
              disabled={busy || !text.trim() || tooLong}
            >
              {busy && <LoaderCircle className="motion-safe:animate-spin" />}
              {busy ? "Posting…" : label}
            </Button>
          </div>
        </div>
      </div>
    </form>
  );
}
