"use client"

import { BlockControl } from "./block-controls"
import type { BlockStatus } from "@/lib/community-api"
import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { ArrowLeft, ArrowUpRight, CalendarDays, Check, Globe2, LoaderCircle, Settings2, Share2, UserPlus, Users, X } from "lucide-react"
import Link from "next/link"
import { useEffect, useRef, useState } from "react"
import { ProfileError, usersApi, type PublicProfile, type UserProfile } from "@/lib/users-api"
import { socialApi } from "@/lib/social-api"
import styles from "./social-profile.module.css"
import { ProfileAvatar as Avatar, PublicCollections, ProfileComments, FollowerPreview } from "./public-profile-content"

function Connections({ username, kind, onClose }: { username: string; kind: "followers"; onClose: () => void }) {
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

  const title = "Followers"
  return <dialog ref={dialog} className={styles.dialog} aria-labelledby="connections-title" onCancel={onClose} onClick={(event) => { if (event.target === event.currentTarget) onClose() }}>
    <div className={styles.dialogHeader}><div><p className={styles.eyebrow}>@{username}</p><h2 id="connections-title">{title} {count !== undefined && <span>{count.toLocaleString()}</span>}</h2></div><button className={styles.iconButton} aria-label="Close connections" onClick={onClose}><X size={20} /></button></div>
    <div className={styles.dialogBody}>
      <ul className={styles.memberList}>{users.map((user) => <li key={user.username}><Link href={`/users/${encodeURIComponent(user.username)}`} onClick={onClose}><Avatar user={user} small /><span><strong>{user.display_name || user.username}</strong><span>@{user.username}</span></span><ArrowUpRight size={17} /></Link></li>)}</ul>
      {!loading && !error && users.length === 0 && <div className={styles.empty}><Users size={30} /><h3>A new circle starts here.</h3><p>When people follow this profile, they’ll appear here.</p></div>}
      {loading && <p role="status" className={styles.loading}><LoaderCircle className={styles.spin} size={20} /> Loading connections…</p>}
      {error && <FeedbackAlert tone="error" >{error}</FeedbackAlert>}
      {!loading && next !== null && <button className={styles.secondaryButton} onClick={() => { setLoading(true); setError(""); setPage(next); setAttempt((value) => value + 1) }}>{error ? "Try again" : "Load more"}</button>}
    </div>
  </dialog>
}

export function SocialProfile({ username }: { username: string }) {
  const [profile, setProfile] = useState<PublicProfile | null>(null)
  const [viewer, setViewer] = useState<UserProfile | null>(null)
  const [loading, setLoading] = useState(true)
  const [privateProfile, setPrivateProfile] = useState(false)
  const [error, setError] = useState<Error | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [counts, setCounts] = useState<{ followers: number } | null>(null)
  const [following, setFollowing] = useState<boolean | null>(null)
  const [relationshipError, setRelationshipError] = useState(false)
  const [pending, setPending] = useState(false)
  const lock = useRef(false)
  const mounted = useRef(true)
  const [notice, setNoticeValue] = useState("")
  const [noticeTone, setNoticeTone] = useState<"success" | "error" | "info">("info")
  function setNotice(value: string, tone: "success" | "error" | "info" = "success") { setNoticeValue(value); setNoticeTone(tone) }
  const [connections, setConnections] = useState<"followers" | null>(null)
  const [section, setSection] = useState<"overview" | "watchlists" | "comments">("overview")
  const [blockStatus, setBlockStatus] = useState<BlockStatus | null>(null)
  const own = viewer?.username === username

  useEffect(() => {
    let cancelled = false
    mounted.current = true
    async function load() {
      try {
        const me = await usersApi.me()
        if (!me) throw new ProfileError(401, "Please sign in to view this profile.")
        const user = me.username === username ? me : await usersApi.public(username)
        if (cancelled) return
        setViewer(me); setProfile(user); setPrivateProfile(!user); setLoading(false)
        if (!user) return
        const [totals, relation] = await Promise.allSettled([
          socialApi.followerCount(username).then(followers => ({ followers })),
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
      const [totals, relation] = await Promise.all([socialApi.followerCount(username).then(followers => ({ followers })), socialApi.isFollowing(viewer.username, username)])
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
      try { const totals = await socialApi.followerCount(username).then(followers => ({ followers })); if (mounted.current) setCounts(totals) }
      catch { if (mounted.current) setNotice("Your connection was updated. Counts will refresh when you reopen this profile.", "info") }
    } catch {
      // A toggle may have reached the server even if its response was lost. Recheck before another POST.
      if (mounted.current) { setFollowing(null); setRelationshipError(true); setNotice("We couldn’t confirm that change. Refresh the connection before trying again.", "error") }
    } finally { lock.current = false; if (mounted.current) setPending(false) }
  }

  async function share() {
    try { await navigator.clipboard.writeText(window.location.href); setNotice("Profile link copied.") }
    catch { setNotice("Copy the address from your browser to share this profile.", "info") }
  }

  return <main className={styles.page}>

    <div className={styles.container}>
      <div className={styles.topline}><Link href="/discover"><ArrowLeft size={15} /> Back to Discover</Link><span>THE CINEBOX COMMUNITY</span></div>
      {loading ? <div className={styles.pageState} role="status"><LoaderCircle className={styles.spin} /> Loading profile…</div> : error ? <FeedbackAlert tone="error" className="mx-auto my-8 max-w-xl"><h1>{error instanceof ProfileError && error.status === 401 ? "Join the conversation." : error instanceof ProfileError && error.status === 404 ? "Profile not found." : "We couldn’t open this profile."}</h1><p>{error.message}</p>{error instanceof ProfileError && error.status === 401 ? <Link className={styles.primaryButton} href={`/login?next=${encodeURIComponent(`/users/${username}`)}`}>Sign in to continue</Link> : <button className={styles.secondaryButton} onClick={() => { setLoading(true); setError(null); setAttempt((n) => n + 1) }}>Try again</button>}</FeedbackAlert> : privateProfile ? <div className={styles.pageState}><Users size={32} /><h1>This profile is private.</h1><p>This member is keeping their profile to themselves.</p><Link href="/discover" className={styles.secondaryButton}>Back to Discover</Link></div> : profile && <>
        <section className={styles.profile} aria-label="Member profile">
          <div className={styles.cover}><span className={styles.eyebrow}>A SHARED LOVE OF CINEMA</span><span className={styles.coverType} aria-hidden="true">Good films.<br /><i>Better company.</i></span><span className={styles.filmMark} aria-hidden="true">C.</span></div>
          <div className={styles.identity}>
            <div className={styles.identityTop}><Avatar user={profile} /><div className={styles.profileActions}><button className={styles.iconButton} aria-label="Copy profile link" onClick={() => void share()}><Share2 size={18} /></button>{own ? <Link className={styles.secondaryButton} href="/profile"><Settings2 size={16} /> Edit profile</Link> : relationshipError ? <button className={styles.secondaryButton} disabled={pending} onClick={() => void refreshSocial()}>{pending ? "Refreshing…" : "Refresh connection"}</button> : <button className={following ? styles.followingButton : styles.primaryButton} disabled={pending || following === null || !blockStatus || blockStatus.is_blocked} onClick={() => void toggle()} aria-label={following ? `Unfollow @${username}` : `Follow @${username}`} aria-pressed={following === true}>{pending || following === null ? <LoaderCircle className={styles.spin} size={16} /> : following ? <Check size={16} /> : <UserPlus size={16} />}{pending ? "Updating…" : following === null ? "Checking…" : following ? "Following" : "Follow"}</button>}</div></div>

            <h1>{profile.display_name || profile.username}</h1><p className={styles.handle}>@{profile.username}</p>
            {profile.bio && <p className={styles.bio}>{profile.bio}</p>}
            <div className={styles.meta}>{profile.created_at && <><CalendarDays size={14} /><span>Member since {new Date(profile.created_at).getFullYear()}</span></>}<Globe2 size={14} /><span>{own && viewer?.is_private ? "Private profile" : "Public profile"}</span></div>
            <div className={styles.stats} aria-label="Social connections"><button onClick={() => setConnections("followers")} disabled={!own && (!blockStatus || blockStatus.is_blocked)} aria-label="View followers"><strong>{counts ? counts.followers.toLocaleString() : "—"}</strong><span>Followers</span><ArrowUpRight size={14} /></button>{!counts && <button className={styles.countRetry} disabled={pending} onClick={() => void refreshSocial()}>Refresh counts</button>}</div>
            <FeedbackAlert tone={noticeTone}>{notice}</FeedbackAlert>
            <nav className={styles.profileTabs} aria-label="Public profile sections">{([["overview", "Overview"], ["watchlists", "Public watchlists"], ["comments", "Comments"]] as const).map(([key, label]) => <button key={key} aria-pressed={section === key} onClick={() => setSection(key)}>{label}</button>)}<button onClick={() => setConnections("followers")} disabled={!own && (!blockStatus || blockStatus.is_blocked)}>Followers</button></nav>
          </div>
        </section>
        {own || (blockStatus && !blockStatus.is_blocked) ? <div className={styles.below}>
          <div className={styles.mainContent}>
            {section !== "comments" && <PublicCollections username={username} preview={section === "overview"} viewAll={() => setSection("watchlists")} />}
            {section !== "watchlists" && <ProfileComments profile={profile} />}
          </div>
          <aside className={styles.profileSidebar}>
            <FollowerPreview username={username} count={counts?.followers} viewAll={() => setConnections("followers")} />
            <button className={styles.explorePanel} onClick={() => setSection("watchlists")}><strong>Explore their collection <ArrowUpRight size={18} /></strong><span>Only public watchlists appear here.</span></button>
          </aside>
        </div> : <p className={styles.panelEmpty} role="status">{blockStatus?.is_blocked ? "This member’s activity is unavailable while blocked." : "Checking access to this member’s activity…"}</p>}
        {!own && <details className={styles.safetyControls}><summary>Profile options</summary><BlockControl userId={profile.id} username={username} onStatus={setBlockStatus} /></details>}

      </>}
      <footer className={styles.footer}><span>CineBox / A life in films.</span><Link href="/discover">Find your next watch <ArrowUpRight size={14} /></Link></footer>
    </div>
    {connections && <Connections key={`${username}-${connections}`} username={username} kind={connections} onClose={() => setConnections(null)} />}
  </main>
}
