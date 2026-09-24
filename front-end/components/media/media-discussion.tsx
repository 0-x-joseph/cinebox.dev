"use client"

import Link from "next/link"
import { useCallback, useEffect, useRef, useState } from "react"
import { MessageSquare, ArrowUpRight } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader } from "@/components/ui/card"
import { usersApi } from "@/lib/users-api"
import { postsApi, type Post, type PostSort } from "@/lib/posts-api"
import type { MediaDetail } from "@/lib/media-api"
import { PostComposer } from "./post-composer"
import { PostThread } from "./post-thread"
import styles from "./media-discussion.module.css"

export function MediaDiscussion({ media }: { media: MediaDetail }) {
  const [viewer, setViewer] = useState<string | null>(null)
  const [sessionReady, setSessionReady] = useState(false)
  const [sessionVersion, setSessionVersion] = useState(0)
  const [sessionError, setSessionError] = useState("")
  const [sort, setSort] = useState<PostSort>("hot")
  const [posts, setPosts] = useState<Post[]>([])
  const [count, setCount] = useState<number | null>(null)
  const [hasMore, setHasMore] = useState(false)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const generation = useRef(0)
  const loadingRef = useRef(false)
  const offsetRef = useRef(0)
  const loginHref = `/login?next=${encodeURIComponent(`/media/${media.media_type}/${media.tmdb_id}`)}`

  const invalidate = useCallback(() => { generation.current++ }, [])

  useEffect(() => {
    let active = true
    let identityVersion = 0
    async function identify() {
      const version = ++identityVersion
      try {
        const signedIn = localStorage.getItem("access_token") || localStorage.getItem("refresh_token")
        const user = signedIn ? await usersApi.me() : null
        if (active && version === identityVersion) { setViewer(user?.username ?? null); setSessionError("") }
      } catch { if (active && version === identityVersion) { setViewer(null); setSessionError("We couldn’t verify your session. Sign in to join the conversation.") } }
      finally { if (active && version === identityVersion) setSessionReady(true) }
    }
    void identify()
    const changed = () => { setSessionVersion((value) => value + 1); setViewer(null); setSessionReady(false); void identify() }
    window.addEventListener("storage", changed)
    return () => { active = false; window.removeEventListener("storage", changed) }
  }, [])

  const load = useCallback(async (reset: boolean) => {
    if (!reset && loadingRef.current) return
    const version = ++generation.current
    loadingRef.current = true; setLoading(true); setError("")
    if (reset) { offsetRef.current = 0; setPosts([]); setCount(null); setHasMore(false) }
    const offset = reset ? 0 : offsetRef.current
    try {
      const result = await postsApi.feed(media.id, sort, offset)
      if (version !== generation.current) return
      setPosts((current) => reset ? result.posts : [...current, ...result.posts.filter((post) => !current.some((item) => item.id === post.id))])
      offsetRef.current = offset + result.posts.length
      setCount(result.count); setHasMore(result.hasMore)
    } catch (caught) { if (version === generation.current) setError(caught instanceof Error ? caught.message : "The discussion couldn’t load.") }
    finally { if (version === generation.current) { loadingRef.current = false; setLoading(false) } }
  }, [media.id, sort])

  useEffect(() => {
    const frame = requestAnimationFrame(() => void load(true))
    return () => { cancelAnimationFrame(frame); invalidate() }
  }, [load, sessionVersion, invalidate])

  function created(post: Post) {
    generation.current++; loadingRef.current = false; setLoading(false); setError("")
    setPosts((current) => [post, ...current.filter((item) => item.id !== post.id)])
    setNotice("Your discussion is live.")
    // Re-read the newest feed so its ordering and pagination remain server-owned.
    if (sort === "new") void load(true)
    else setSort("new")
  }

  return <section id="discussion" aria-labelledby="discussion-heading" className={`${styles.discussion} mt-16 border-t border-border pt-10 text-foreground sm:mt-20 sm:pt-12`}>
    <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
      <div><p className="mb-3 text-xs font-semibold uppercase tracking-widest text-primary">After the credits</p><h2 id="discussion-heading" className="flex items-center gap-3 text-3xl font-semibold tracking-tight">The conversation{count !== null && <span className="rounded-full border border-border px-2.5 py-1 text-xs font-medium tabular-nums text-muted-foreground">{count}</span>}</h2><p className="mt-3 text-sm leading-6 text-muted-foreground">Great stories deserve a second take. What’s yours?</p></div>
      <span className="inline-flex items-center gap-2 text-xs text-muted-foreground"><MessageSquare className="size-4" />Spoilers may appear below</span>
    </div>
    <div className="grid items-start gap-8 lg:grid-cols-[minmax(0,1fr)_260px]">
      <div className="min-w-0">
        <Card className="mb-8 ring-border">
          <CardHeader><h3 className="text-base font-semibold">Start a discussion</h3><p className="text-sm text-muted-foreground">Your take on <span className="text-foreground">{media.title}</span>.</p></CardHeader>
          <CardContent>
            {!sessionReady ? <p role="status" className="py-4 text-sm text-muted-foreground">Getting the conversation ready…</p> : viewer ? <PostComposer key={viewer} loginHref={loginHref} onSubmit={(fields) => postsApi.create(media.id, fields)} onSaved={created} /> : <div className="flex flex-wrap items-center justify-between gap-4 rounded-lg border border-dashed border-border p-4"><p className="max-w-sm text-sm leading-6 text-muted-foreground">{sessionError || "Have a theory or a scene you can’t stop thinking about? Sign in to share it."}</p><Link href={loginHref} className="inline-flex min-h-11 items-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground hover:opacity-90">Join the conversation<ArrowUpRight className="size-4" /></Link></div>}
          </CardContent>
        </Card>
        <p role="status" className="mb-3 text-sm text-primary">{notice}</p>
        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-border pb-4"><h3 className="text-sm font-medium">Community discussions</h3><div role="group" aria-label="Sort discussions" className="flex gap-1 rounded-lg border border-border p-1">{([['hot', 'Trending'], ['top', 'Top'], ['new', 'Newest']] as const).map(([value, label]) => <Button key={value} variant="ghost" className="min-h-11 px-3 text-xs aria-pressed:bg-muted aria-pressed:text-primary" aria-pressed={sort === value} onClick={() => setSort(value)}>{label}</Button>)}</div></div>
        {loading && posts.length === 0 && <div role="status" aria-label="Loading discussions" className="space-y-6 py-6 motion-safe:animate-pulse">{[0, 1].map((i) => <div key={i} className="space-y-3"><div className="h-4 w-1/3 rounded bg-muted" /><div className="h-5 w-2/3 rounded bg-muted" /><div className="h-12 rounded bg-muted" /></div>)}<span className="sr-only">Loading discussions…</span></div>}
        {!loading && !error && posts.length === 0 && <div className="py-12 text-center"><MessageSquare className="mx-auto mb-4 size-8 text-primary/70" /><h3 className="font-medium">The first take is yours.</h3><p className="mx-auto mt-2 max-w-xs text-sm leading-6 text-muted-foreground">No discussions yet. Start with a question, a favorite moment, or an unpopular opinion.</p></div>}
        <div key={`${sort}:${sessionVersion}`}>{posts.map((post) => <PostThread key={post.id} post={post} viewer={viewer} loginHref={loginHref} onUpdate={(saved) => setPosts((current) => current.map((item) => item.id === saved.id ? saved : item))} />)}</div>
        {error && <div role="alert" className="my-5 rounded-lg border border-destructive/30 p-4 text-sm"><p>{error}</p><Button variant="outline" className="mt-3 min-h-11" onClick={() => void load(posts.length === 0)}>Try again</Button></div>}
        {hasMore && !error && <Button variant="outline" className="mt-6 min-h-11 w-full" disabled={loading} onClick={() => void load(false)}>{loading ? "Loading more…" : "Load more discussions"}</Button>}
      </div>
      <aside aria-label="Discussion guidelines" className="hidden border-l border-border pl-6 lg:block"><p className="text-xs font-semibold uppercase tracking-widest text-primary">Different takes. Shared love.</p><p className="mt-4 text-sm leading-7 text-muted-foreground">Talk about the story, the performances, or the detail everyone missed.</p><ul className="mt-5 space-y-4 text-sm leading-6 text-muted-foreground"><li>Keep it thoughtful. Disagree with ideas, not people.</li><li>Give fellow viewers a heads-up before sharing spoilers.</li><li>Upvote perspectives that add to the conversation.</li></ul><p className="mt-6 border-t border-border pt-5 text-xs leading-6 text-muted-foreground">Trending finds the active conversations. Top highlights community favorites. Newest brings you the latest takes.</p></aside>
    </div>
  </section>
}
