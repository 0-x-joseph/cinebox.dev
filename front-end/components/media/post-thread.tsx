"use client"

import Link from "next/link"
import { useRef, useState } from "react"
import { ArrowDown, ArrowUp, ChevronDown, ChevronUp, MessageCircle, Pencil, Trash2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { postsApi, type Post } from "@/lib/posts-api"
import { PostComposer } from "./post-composer"

function PostItem({ post, viewer, loginHref, onUpdate, onReply, disabled = false, parentName }: {
  post: Post; viewer: string | null; loginHref: string; onUpdate: (post: Post) => void; onReply: (post: Post) => void; disabled?: boolean; parentName?: string | null
}) {
  const [mode, setMode] = useState<"reply" | "edit" | "delete" | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const lock = useRef(false)
  const article = useRef<HTMLElement>(null)
  const owner = viewer !== null && viewer === post.author_username
  function closeEditor() {
    setMode(null)
    requestAnimationFrame(() => article.current?.focus({ preventScroll: true }))
  }
  async function mutate(action: () => Promise<Post>) {
    if (lock.current) return
    lock.current = true; setBusy(true); setError("")
    try { onUpdate(await action()); if (mode) closeEditor() }
    catch (caught) { setError(caught instanceof Error ? caught.message : "We couldn’t save this change. Please try again.") }
    finally { lock.current = false; setBusy(false) }
  }
  const locked = disabled || busy || mode !== null
  return <article ref={article} tabIndex={-1} id={`post-${post.id}`} aria-label={post.is_deleted ? "Deleted post" : post.title || `Reply by ${post.author_username ?? "a viewer"}`} className="min-w-0 py-5 focus-visible:outline-primary">
    <div className="flex items-start gap-3">
      <span aria-hidden="true" className="grid size-9 shrink-0 place-items-center rounded-full border border-border bg-muted text-xs font-semibold text-primary">{post.is_deleted ? "–" : (post.author_username ?? "?").slice(0, 2).toUpperCase()}</span>
      <div className="min-w-0 flex-1">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-muted-foreground">
          {!post.is_deleted && post.author_username ? <Link href={`/users/${encodeURIComponent(post.author_username)}`} className="break-all font-medium text-foreground hover:text-primary">@{post.author_username}</Link> : <span>{post.is_deleted ? "Deleted post" : "A viewer"}</span>}
          {owner && !post.is_deleted && <span className="rounded bg-primary/10 px-1.5 py-0.5 text-primary">You</span>}
          <span aria-hidden="true">·</span><time dateTime={post.created_at} title={new Date(post.created_at).toLocaleString()}>{new Date(post.created_at).toLocaleDateString("en", { month: "short", day: "numeric", year: "numeric" })}</time>
          {!post.is_deleted && post.updated_at !== post.created_at && <span>(edited)</span>}
        </div>
        {parentName && <p className="mt-1 break-all text-xs text-muted-foreground">Replying to @{parentName}</p>}
        {post.is_deleted ? <p className="mt-3 text-sm italic text-muted-foreground">This post was deleted. The conversation is still here.</p> : <>
          {post.title && <h3 className="mt-3 break-words text-lg font-semibold leading-snug">{post.title}</h3>}
          {post.body && <p className="mt-2 whitespace-pre-wrap break-words text-sm leading-7 text-foreground/85 [overflow-wrap:anywhere]">{post.body}</p>}
        </>}
        <div className="mt-3 flex flex-wrap items-center gap-1">
          {!post.is_deleted && <>
            <div role="group" aria-label="Post votes" className="mr-2 flex items-center rounded-lg border border-border">
              <Button variant="ghost" size="icon" className="size-11 aria-pressed:bg-primary/10 aria-pressed:text-primary" aria-label="Upvote" aria-pressed={post.my_vote === 1} disabled={locked || !viewer} title={!viewer ? "Sign in to vote" : "Upvote"} onClick={() => void mutate(() => postsApi.vote(post, 1))}><ArrowUp /></Button>
              <span aria-live="polite" aria-label={`Score: ${post.score}`} className="min-w-6 text-center text-xs font-semibold tabular-nums">{post.score}</span>
              <Button variant="ghost" size="icon" className="size-11 aria-pressed:bg-primary/10 aria-pressed:text-primary" aria-label="Downvote" aria-pressed={post.my_vote === -1} disabled={locked || !viewer} title={!viewer ? "Sign in to vote" : "Downvote"} onClick={() => void mutate(() => postsApi.vote(post, -1))}><ArrowDown /></Button>
            </div>
            {post.depth < 10 && (viewer ? <Button variant="ghost" className="min-h-11 text-muted-foreground" disabled={locked} onClick={() => setMode("reply")}><MessageCircle />Reply</Button> : <Link href={loginHref} className="inline-flex min-h-11 items-center text-xs text-primary hover:underline">Sign in to reply</Link>)}
            {owner && <>
              <Button variant="ghost" size="icon" className="size-11 text-muted-foreground" aria-label="Edit post" disabled={locked} onClick={() => setMode("edit")}><Pencil /></Button>
              <Button variant="ghost" size="icon" className="size-11 text-muted-foreground" aria-label="Delete post" disabled={locked} onClick={() => setMode("delete")}><Trash2 /></Button>
            </>}
          </>}
        </div>
        {error && <p role="alert" className="mt-3 text-sm text-destructive">{error} <Link href={loginHref} className="underline">Sign in</Link></p>}
      </div>
    </div>
    {(mode === "reply" || mode === "edit") && <div className="mt-4 rounded-lg border border-border bg-background p-4">
      <PostComposer mode={mode} initial={mode === "edit" ? post : undefined} loginHref={loginHref} onCancel={closeEditor} onSubmit={(fields) => mode === "edit" ? postsApi.edit(post.id, fields) : postsApi.reply(post.id, fields)} onSaved={(saved) => { if (mode === "reply") onReply(saved); else onUpdate(saved); closeEditor() }} />
    </div>}
    {mode === "delete" && <div role="group" aria-label="Confirm deletion" className="mt-4 space-y-3 rounded-lg border border-destructive/30 bg-destructive/5 p-4">
      <p className="text-sm">Delete this post? Its text will be removed, but replies will stay. This can’t be undone.</p>
      <div className="flex gap-2"><Button variant="destructive" className="min-h-11" disabled={busy} onClick={() => void mutate(() => postsApi.remove(post.id))}>{busy ? "Deleting…" : "Delete permanently"}</Button><Button variant="ghost" className="min-h-11" disabled={busy} onClick={() => { closeEditor(); setError("") }}>Keep post</Button></div>
    </div>}
  </article>
}

export function PostThread({ post, viewer, loginHref, onUpdate }: { post: Post; viewer: string | null; loginHref: string; onUpdate: (post: Post) => void }) {
  const [replies, setReplies] = useState<Post[]>([])
  const [open, setOpen] = useState(false)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const lock = useRef(false)
  async function load() {
    if (lock.current) return
    lock.current = true; setOpen(true); setLoading(true); setError("")
    try {
      const thread = await postsApi.thread(post.id)
      const root = thread.find((item) => item.id === post.id)
      if (root) onUpdate(root)
      setReplies(thread.filter((item) => item.id !== post.id))
    } catch (caught) { setError(caught instanceof Error ? caught.message : "Replies couldn’t load. Please try again.") }
    finally { lock.current = false; setLoading(false) }
  }
  function updated(saved: Post) {
    if (saved.id === post.id) onUpdate(saved)
    else setReplies((current) => current.map((item) => item.id === saved.id ? saved : item))
    setNotice(saved.is_deleted ? "Post deleted." : "Changes saved.")
  }
  function replied() { setNotice("Reply posted."); void load() }
  const authors = new Map([post, ...replies].map((item) => [item.id, item.is_deleted ? null : item.author_username]))
  return <div className="min-w-0 border-b border-border last:border-b-0">
    <PostItem post={post} viewer={viewer} loginHref={loginHref} onUpdate={updated} onReply={replied} disabled={loading} />
    <p role="status" className="sr-only">{notice}</p>
    {(post.replies_count > 0 || open) && <Button variant="ghost" className="mb-4 min-h-11 text-primary" aria-expanded={open} aria-controls={`thread-${post.id}`} disabled={loading} onClick={() => { if (open) setOpen(false); else void load() }}>{open ? <ChevronUp /> : <ChevronDown />}{loading ? "Loading replies…" : open ? "Hide replies" : `View ${post.replies_count} ${post.replies_count === 1 ? "reply" : "replies"}`}</Button>}
    {open && <div id={`thread-${post.id}`} className="mb-5 border-l-2 border-primary/25 pl-3 sm:pl-5" aria-label="Replies" aria-busy={loading}>
      {loading && <p role="status" className="py-4 text-sm text-muted-foreground">Loading conversation…</p>}
      {error && <div role="alert" className="py-3 text-sm text-destructive">{error}<Button variant="ghost" className="ml-2 min-h-11" onClick={() => void load()}>Retry replies</Button></div>}
      {!loading && replies.map((reply) => <div key={reply.id} style={{ marginInlineStart: `${Math.min(Math.max(reply.depth - 1, 0), 2) * 12}px` }} className="border-b border-border last:border-0"><PostItem post={reply} viewer={viewer} loginHref={loginHref} onUpdate={updated} onReply={replied} parentName={reply.parent === null ? null : authors.get(reply.parent)} /></div>)}
      {!loading && !error && replies.length === 0 && <p className="py-4 text-sm text-muted-foreground">No replies yet. Add your perspective.</p>}
    </div>}
  </div>
}
