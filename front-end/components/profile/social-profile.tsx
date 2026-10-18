"use client"

import { BlockControl } from "./block-controls"
import type { BlockStatus } from "@/lib/community-api"
import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { ArrowLeft, ArrowUpRight, Check, Globe2, LoaderCircle, Search, Settings2, Share2, UserPlus, Users, X } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState, type FormEvent } from "react"
import { avatarUrl, ProfileError, usersApi, type PublicProfile, type UserProfile } from "@/lib/users-api"
import { socialApi, type ConnectionKind } from "@/lib/social-api"
import styles from "./social-profile.module.css"

function Avatar({ user, small = false }: { user: PublicProfile; small?: boolean }) {
  const src = avatarUrl(user.avatar)
  return <span className={small ? styles.smallAvatar : styles.avatar}>
    {(user.display_name || user.username).slice(0, 2).toUpperCase()}
    {src && <Image key={src} src={src} alt="" fill unoptimized sizes={small ? "48px" : "112px"} onError={(event) => { event.currentTarget.style.opacity = "0" }} />}
  </span>
}

function Connections({ username, kind, onClose }: { username: string; kind: ConnectionKind; onClose: () => void }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const [users, setUsers] = useState<PublicProfile[]>([])
  const [next, setNext] = useState<number | null>(1)
  const [page, setPage] = useState(1)
  const [attempt, setAttempt] = useState(0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [count, setCount] = useState<number>()

  useEffect(() => {
    const element = dialog.current!
    const trigger = document.activeElement as HTMLElement | null
    element.showModal()
    const overflow = document.body.style.overflow
    document.body.style.overflow = "hidden"
    return () => { element.close(); document.body.style.overflow = overflow; trigger?.focus() }
  }, [])

  useEffect(() => {
    let cancelled = false
    socialApi.list(username, kind, page).then((result) => {
      if (cancelled) return
      setUsers((previous) => [...new Map([...previous, ...result.users].map((user) => [user.username, user])).values()])
      setNext(result.nextPage); setCount(result.count)
    }).catch(() => {
      if (!cancelled) setError("We couldn’t load these connections. Please try again.")
    }).finally(() => { if (!cancelled) setLoading(false) })
    return () => { cancelled = true }
  }, [username, kind, page, attempt])

  const title = kind === "followers" ? "Followers" : "Following"
  return <dialog ref={dialog} className={styles.dialog} aria-labelledby="connections-title" onCancel={onClose} onClick={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <div className={styles.dialogHeader}><div><p className={styles.eyebrow}>@{username}</p><h2 id="connections-title">{title} {count !== undefined && <span>{count.toLocaleString()}</span>}</h2></div><button className={styles.iconButton} aria-label="Close connections" onClick={onClose}><X size={20} /></button></div>
    <div className={styles.dialogBody}>
      <ul className={styles.memberList}>{users.map((user) => <li key={user.username}><Link href={`/users/${encodeURIComponent(user.username)}`} onClick={onClose}><Avatar user={user} small /><span><strong>{user.display_name || user.username}</strong><span>@{user.username}</span></span><ArrowUpRight size={17} /></Link></li>)}</ul>
      {!loading && !error && users.length === 0 && <div className={styles.empty}><Users size={30} /><h3>{kind === "followers" ? "A new circle starts here." : "There’s room for good company."}</h3><p>{kind === "followers" ? "When people follow this profile, they’ll appear here." : "The people this member follows will appear here."}</p></div>}
      {loading && <p role="status" className={styles.loading}><LoaderCircle className={styles.spin} size={20} /> Loading connections…</p>}
      {error && <FeedbackAlert tone="error" >{error}</FeedbackAlert>}
      {!loading && next !== null && <button className={styles.secondaryButton} onClick={() => { setLoading(true); setError(""); setPage(next); setAttempt((value) => value + 1) }}>{error ? "Try again" : "Load more"}</button>}
    </div>
  </dialog>
}

export function SocialProfile({ username }: { username: string }) {
  const router = useRouter()
  const [profile, setProfile] = useState<PublicProfile | null>(null)
  const [viewer, setViewer] = useState<UserProfile | null>(null)
  const [loading, setLoading] = useState(true)
  const [privateProfile, setPrivateProfile] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [counts, setCounts] = useState<{ followers: number; following: number } | null>(null)
  const [following, setFollowing] = useState<boolean | null>(null)
  const [relationshipError, setRelationshipError] = useState(false)
  const [pending, setPending] = useState(false)
  const lock = useRef(false)
  const mounted = useRef(true)
  const [notice, setNoticeValue] = useState("")
  const [noticeTone, setNoticeTone] = useState<"success" | "error" | "info">("info")
  function setNotice(value: string, tone: "success" | "error" | "info" = "success") { setNoticeValue(value); setNoticeTone(tone) }
  const [connections, setConnections] = useState<ConnectionKind | null>(null)
  const [lookup, setLookup] = useState("")
  const [blockStatus, setBlockStatus] = useState<BlockStatus | null>(null)
  const own = viewer?.username === username

  useEffect(() => {
    let cancelled = false
    mounted.current = true
    async function load() {
      try {
        const me = await usersApi.me()
        if (!me) throw new Error("Please sign in to view this profile.")
        const user = me.username === username ? me : await usersApi.public(username)
        if (cancelled) return
        setViewer(me); setProfile(user); setPrivateProfile(!user); setLoading(false)
        if (!user) return
        const [totals, relation] = await Promise.allSettled([
          socialApi.counts(username),
          me.username === username ? Promise.resolve(false) : socialApi.isFollowing(me.username, username),
        ])
        if (cancelled) return
        if (totals.status === "fulfilled") setCounts(totals.value)
        if (relation.status === "fulfilled") setFollowing(relation.value)
        else setRelationshipError(true)
      } catch (caught) {
        if (!cancelled) { setError(caught instanceof Error ? caught : new Error("We couldn’t open this profile.")); setLoading(false) }
      }
    }
    void load()
    return () => { cancelled = true; mounted.current = false }
  }, [username, attempt])

  async function refreshSocial() {
    if (!viewer || lock.current) return
    lock.current = true; setPending(true); setNotice("")
    try {
      const [totals, relation] = await Promise.all([socialApi.counts(username), socialApi.isFollowing(viewer.username, username)])
      if (mounted.current) { setCounts(totals); setFollowing(relation); setRelationshipError(false) }
    } catch { if (mounted.current) setNotice("We couldn’t refresh your connection. Please try again.", "error") }
    finally { lock.current = false; if (mounted.current) setPending(false) }
  }

  async function toggle() {
    if (!profile || own || following === null || lock.current) return
    lock.current = true; setPending(true); setNotice("")
    try {
      const result = await socialApi.toggle(profile.id)
      if (!mounted.current) return
      setFollowing(result)
      setCounts((current) => current ? { ...current, followers: Math.max(0, current.followers + (result === following ? 0 : result ? 1 : -1)) } : current)
      setNotice(result ? `You’re now following @${username}.` : `You unfollowed @${username}.`)
      try { const totals = await socialApi.counts(username); if (mounted.current) setCounts(totals) }
      catch { if (mounted.current) setNotice("Your connection was updated. Counts will refresh when you reopen this profile.", "info") }
    } catch {
      // A toggle may have reached the server even if its response was lost. Recheck before another POST.
      if (mounted.current) { setFollowing(null); setRelationshipError(true); setNotice("We couldn’t confirm that change. Refresh the connection before trying again.", "error") }
    } finally { lock.current = false; if (mounted.current) setPending(false) }
  }

  function findMember(event: FormEvent) {
    event.preventDefault()
    const name = lookup.trim().replace(/^@/, "")
    if (name) router.push(`/users/${encodeURIComponent(name)}`)
  }

  async function share() {
    try { await navigator.clipboard.writeText(window.location.href); setNotice("Profile link copied.") }
    catch { setNotice("Copy the address from your browser to share this profile.", "info") }
  }

  return <main className={styles.page}>

    <div className={styles.container}>
      <div className={styles.topline}><Link href="/discover"><ArrowLeft size={15} /> Back to Discover</Link><span>THE CINEBOX COMMUNITY</span></div>
      {loading ? <div className={styles.pageState} role="status"><LoaderCircle className={styles.spin} /> Loading profile…</div> : error ? <FeedbackAlert tone="error" className="mx-auto my-8 max-w-xl"><h1>{error instanceof ProfileError && error.status === 401 ? "Join the conversation." : "We couldn’t open this profile."}</h1><p>{error.message}</p>{error instanceof ProfileError && error.status === 401 ? <Link className={styles.primaryButton} href={`/login?next=${encodeURIComponent(`/users/${username}`)}`}>Sign in to continue</Link> : <button className={styles.secondaryButton} onClick={() => { setLoading(true); setError(null); setAttempt((n) => n + 1) }}>Try again</button>}</FeedbackAlert> : privateProfile ? <div className={styles.pageState}><Users size={32} /><h1>This profile is private.</h1><p>This member is keeping their profile to themselves.</p><Link href="/discover" className={styles.secondaryButton}>Back to Discover</Link></div> : profile && <>
        <section className={styles.profile} aria-label="Member profile">
          <div className={styles.cover}><span className={styles.eyebrow}>A SHARED LOVE OF CINEMA</span><span className={styles.coverType} aria-hidden="true">Good films.<br /><i>Better company.</i></span><span className={styles.filmMark} aria-hidden="true">C.</span></div>
          <div className={styles.identity}>
            <div className={styles.identityTop}><Avatar user={profile} /><div className={styles.profileActions}><button className={styles.iconButton} aria-label="Copy profile link" onClick={() => void share()}><Share2 size={18} /></button>{own ? <Link className={styles.secondaryButton} href="/profile"><Settings2 size={16} /> Edit profile</Link> : relationshipError ? <button className={styles.secondaryButton} disabled={pending} onClick={() => void refreshSocial()}>{pending ? "Refreshing…" : "Refresh connection"}</button> : <button className={following ? styles.followingButton : styles.primaryButton} disabled={pending || following === null || !blockStatus || blockStatus.is_blocked} onClick={() => void toggle()} aria-label={following ? `Unfollow @${username}` : `Follow @${username}`} aria-pressed={following === true}>{pending || following === null ? <LoaderCircle className={styles.spin} size={16} /> : following ? <Check size={16} /> : <UserPlus size={16} />}{pending ? "Updating…" : following === null ? "Checking…" : following ? "Following" : "Follow"}</button>}</div></div>
            {!own && <BlockControl userId={profile.id} username={username} onStatus={setBlockStatus} />}
            <p className={styles.memberLabel}>{own ? "YOUR CORNER OF CINEBOX" : "CINEBOX MEMBER"}</p><h1>{profile.display_name || profile.username}</h1><p className={styles.handle}>@{profile.username}</p>
            {profile.bio && <p className={styles.bio}>{profile.bio}</p>}
            <div className={styles.meta}><Globe2 size={14} /> {profile.timezone.replaceAll("_", " ")}{own && <><span>·</span><span>{viewer?.is_private ? "Private profile" : "Public profile"}</span></>}</div>
            <div className={styles.stats} aria-label="Social connections">{(["followers", "following"] as const).map((kind) => <button key={kind} onClick={() => setConnections(kind)} aria-label={`View ${kind}`}><strong>{counts ? counts[kind].toLocaleString() : "—"}</strong><span>{kind === "followers" ? "Followers" : "Following"}</span><ArrowUpRight size={14} /></button>)}{!counts && <button className={styles.countRetry} disabled={pending} onClick={() => void refreshSocial()}>Refresh counts</button>}</div>
            <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
          </div>
        </section>
        <div className={styles.below}>
          <section className={styles.community}>{!own && blockStatus && !blockStatus.is_blocked && <Link href={`/chat-user?to=${encodeURIComponent(username)}`} className={styles.primaryButton}>Send a message <ArrowUpRight size={16} /></Link>}<p className={styles.eyebrow}>PEOPLE MAKE IT BETTER</p><h2>A little more connected.</h2><p>Explore this member’s circle, or find someone whose next recommendation you don’t want to miss.</p><Link href={`/users/${encodeURIComponent(username)}/watchlists`} className={styles.secondaryButton}>Explore watchlists <ArrowUpRight size={16} /></Link><div className={styles.communityLinks}><button onClick={() => setConnections("followers")}><Users size={18} /><span>Meet the followers</span><ArrowUpRight size={16} /></button><button onClick={() => setConnections("following")}><UserPlus size={18} /><span>See who they follow</span><ArrowUpRight size={16} /></button></div></section>
          <aside className={styles.find}><p className={styles.eyebrow}>FIND YOUR PEOPLE</p><h2>Know their username?</h2><p>Open a member’s profile and make a connection.</p><form onSubmit={findMember}><label className="sr-only" htmlFor="member-username">Member username</label><div><Search size={17} /><input id="member-username" value={lookup} onChange={(event) => setLookup(event.target.value)} placeholder="@username" maxLength={150} required autoCapitalize="none" autoComplete="off" /><button aria-label="Find member" disabled={!lookup.trim().replace(/^@/, "")}><ArrowUpRight size={20} /></button></div></form></aside>
        </div>
      </>}
      <footer className={styles.footer}><span>CineBox / A life in films.</span><Link href="/discover">Find your next watch <ArrowUpRight size={14} /></Link></footer>
    </div>
    {connections && <Connections key={`${username}-${connections}`} username={username} kind={connections} onClose={() => setConnections(null)} />}
  </main>
}
