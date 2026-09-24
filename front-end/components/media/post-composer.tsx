"use client"

import Link from "next/link"
import { useId, useRef, useState } from "react"
import { ArrowUpRight, LoaderCircle } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { ProfileError } from "@/lib/users-api"
import type { Post, PostFields } from "@/lib/posts-api"

export function PostComposer({ mode = "create", initial, onSubmit, onSaved, onCancel, loginHref }: {
  mode?: "create" | "reply" | "edit"
  initial?: Post
  onSubmit: (fields: PostFields) => Promise<Post>
  onSaved: (post: Post) => void
  onCancel?: () => void
  loginHref: string
}) {
  const id = useId()
  const [title, setTitle] = useState(initial?.title ?? "")
  const [body, setBody] = useState(initial?.body ?? "")
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const lock = useRef(false)
  const needsTitle = mode === "create" || (mode === "edit" && initial?.parent === null)
  const label = mode === "edit" ? "Save changes" : mode === "reply" ? "Post reply" : "Post discussion"

  return <form aria-label={mode === "create" ? "Start a discussion" : mode === "reply" ? "Write a reply" : "Edit post"} aria-busy={busy} className="space-y-4" onSubmit={async (event) => {
    event.preventDefault()
    if (lock.current) return
    if (needsTitle ? !title.trim() : !body.trim()) { setError(new Error(needsTitle ? "Give your discussion a title." : "Write a reply before posting.")); return }
    lock.current = true; setBusy(true); setError(null)
    try {
      const post = await onSubmit({ title: title.trim(), body: body.trim() })
      setTitle(""); setBody(""); onSaved(post)
    } catch (caught) { setError(caught instanceof Error ? caught : new Error("Your post couldn’t be saved. Please try again.")) }
    finally { lock.current = false; setBusy(false) }
  }}>
    {needsTitle && <div className="space-y-2">
      <label htmlFor={`${id}-title`} className="text-sm font-medium">Discussion title <span className="text-muted-foreground">(required)</span></label>
      <Input id={`${id}-title`} value={title} onChange={(event) => setTitle(event.target.value)} placeholder="What stayed with you?" maxLength={300} required disabled={busy} autoFocus={mode === "edit"} className="rounded-lg bg-background text-base md:text-sm" aria-describedby={`${id}-title-hint`} />
      <p id={`${id}-title-hint`} className="text-right text-xs tabular-nums text-muted-foreground">{title.length}/300</p>
    </div>}
    <div className="space-y-2">
      <label htmlFor={`${id}-body`} className="text-sm font-medium">{needsTitle ? "Your thoughts" : "Your reply"} {needsTitle && <span className="text-muted-foreground">(optional)</span>}</label>
      <Textarea id={`${id}-body`} value={body} onChange={(event) => setBody(event.target.value)} placeholder={needsTitle ? "A favorite scene, a different take, or a question for other viewers…" : "Keep the conversation going…"} required={!needsTitle} disabled={busy} autoFocus={!needsTitle} rows={needsTitle ? 4 : 3} className="bg-background" />
    </div>
    {error && <div role="alert" className="text-sm text-destructive"><p>{error.message}</p>{error instanceof ProfileError && error.status === 401 && <Link href={loginHref} className="inline-flex min-h-11 items-center underline">Sign in again</Link>}</div>}
    <div className="flex flex-wrap items-center justify-between gap-3">
      <p className="text-xs text-muted-foreground">Be kind. Mark spoilers in your text.</p>
      <div className="flex gap-2">
        {onCancel && <Button type="button" variant="ghost" className="min-h-11" onClick={onCancel} disabled={busy}>Cancel</Button>}
        <Button type="submit" className="min-h-11 px-4" disabled={busy || (needsTitle ? !title.trim() : !body.trim())}>{busy ? <LoaderCircle className="motion-safe:animate-spin" /> : <ArrowUpRight />}{busy ? "Saving…" : label}</Button>
      </div>
    </div>
  </form>
}
