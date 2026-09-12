"use client"

import { ArrowLeft, ArrowUpRight, Compass, Globe2, LockKeyhole, ShieldCheck, UserRound } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { avatarUrl, ProfileError, usersApi, type PublicProfile, type UserProfile } from "@/lib/users-api"
import { ProfileEditor } from "./profile-editor"
import styles from "./profile.module.css"

function ProfileToggle({ publicPath }: { publicPath?: string }) {
  const [open, setOpen] = useState(false)
  const menu = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!open) return
    const close = (event: PointerEvent) => { if (!menu.current?.contains(event.target as Node)) setOpen(false) }
    const escape = (event: KeyboardEvent) => { if (event.key === "Escape") setOpen(false) }
    window.addEventListener("pointerdown", close)
    window.addEventListener("keydown", escape)
    return () => { window.removeEventListener("pointerdown", close); window.removeEventListener("keydown", escape) }
  }, [open])
  return <div ref={menu} className={styles.profileToggle}>
    <button type="button" aria-label="Toggle profile menu" aria-haspopup="menu" aria-expanded={open} aria-controls="profile-menu" className={styles.navAvatar} onClick={() => setOpen((value) => !value)}><UserRound size={19} /></button>
    {open && <div id="profile-menu" className={styles.profileMenu}>
      <p>Your profile</p>
      <Link href="/profile" onClick={() => setOpen(false)}><UserRound size={16} /> Manage profile</Link>
      {publicPath && <Link href={publicPath} onClick={() => setOpen(false)}><Globe2 size={16} /> View public profile</Link>}
      <Link href="/discover" onClick={() => setOpen(false)}><Compass size={16} /> Discover films</Link>
    </div>}
  </div>
}

export function ProfilePage({ username }: { username?: string }) {
  const [profile, setProfile] = useState<PublicProfile | UserProfile | null>(null)
  const [state, setState] = useState<"loading" | "ready" | "private" | "error">("loading")
  const [error, setError] = useState<ProfileError | null>(null)
  const [attempt, setAttempt] = useState(0)
  useEffect(() => {
    let cancelled = false
    const load = username ? usersApi.public(username) : usersApi.me()
    load.then((data) => { if (!cancelled) { setProfile(data); setState(data ? "ready" : "private") } }).catch((caught) => {
      if (!cancelled) { setError(caught instanceof ProfileError ? caught : new ProfileError(0, "We couldn’t reach CineBox. Please try again.")); setState("error") }
    })
    return () => { cancelled = true }
  }, [username, attempt])

  const name = profile?.display_name || profile?.username || "Your profile"
  const image = avatarUrl(profile?.avatar ?? null)
  const publicPath = `/users/${encodeURIComponent(profile?.username ?? "")}`

  return <main className={styles.page}>
    <header className={styles.header}><Link href="/home" className={styles.brand}>CineBox<span>.</span></Link><nav aria-label="Main navigation"><Link href="/discover"><Compass size={17} /> Discover</Link><ProfileToggle publicPath={profile ? publicPath : undefined} /></nav></header>
    <div className={styles.breadcrumb}><Link href="/home"><ArrowLeft size={15} /> Back to your cinema</Link><span>ACCOUNT / {username ? "PUBLIC PROFILE" : "SETTINGS"}</span></div>
    <Card className={styles.shell}><CardContent className={styles.shellContent}>
      <aside className={styles.sidebar}><p className={styles.eyebrow}>YOUR CINEBOX</p><h2>{username ? "A life in films." : <>User profile<br /> management</>}</h2><nav aria-label="Profile navigation">
        <Link href={username ? "/profile" : "#personal-info"} className={!username ? styles.active : undefined}><UserRound size={18} /> Personal information</Link>
        <Link href={username ? "/profile#privacy" : "#privacy"}><ShieldCheck size={18} /> Privacy & preferences</Link>
        {profile && <Link href={publicPath} className={username ? styles.active : undefined}><Globe2 size={18} /> Public profile <ArrowUpRight size={14} /></Link>}
        <Link href="/discover"><Compass size={18} /> Explore CineBox</Link>
      </nav><div className={styles.sidebarNote}><span className={styles.noteIcon}>C.</span><p>Good films.<br />Better connections.</p><span>Make this little corner of cinema yours.</span></div></aside>
      <div className={styles.main}>
        {state === "loading" && <div role="status" className={styles.loading}><div /><div /><div /><span className="sr-only">Loading profile…</span></div>}
        {state === "error" && <div className={styles.empty} role="alert"><UserRound size={32} /><h1>{error?.status === 401 ? "Your cinema is waiting." : "We couldn’t open this profile."}</h1><p>{error?.message}</p>{error?.status === 401 ? <Link href={`/login?next=${encodeURIComponent(username ? `/users/${username}` : "/profile")}`} className={styles.primaryLink}>Sign in to continue</Link> : <Button onClick={() => { setState("loading"); setAttempt((value) => value + 1) }}>Try again</Button>}</div>}
        {state === "private" && <div className={styles.empty}><LockKeyhole size={32} /><h1>This profile is private.</h1><p>This member is keeping their profile to themselves.</p><Link href="/discover" className={styles.primaryLink}>Back to Discover</Link></div>}
        {state === "ready" && profile && (username ? <article className={styles.publicProfile}>
          <div className={styles.publicCover}><span>CINEBOX COMMUNITY</span><span className={styles.coverWord}>A life in films.</span></div>
          <div className={styles.publicBody}><div className={styles.avatar}><span>{name.slice(0, 2).toUpperCase()}</span>{image && <Image src={image} alt={`${name}’s profile photo`} fill unoptimized sizes="112px" className="object-cover" onError={(event) => { event.currentTarget.style.opacity = "0" }} />}</div><h1>{name}</h1><p className={styles.handle}>@{profile.username}</p><div className={styles.counts}><span><strong>{profile.followers_count}</strong> followers</span><span><strong>{profile.following_count}</strong> following</span></div><section><h2>About</h2><p className={styles.bio}>{profile.bio || "This member hasn’t added a bio yet."}</p></section><p className={styles.timezone}><Globe2 size={16} />{profile.timezone.replaceAll("_", " ")}</p></div>
        </article> : <ProfileEditor profile={profile as UserProfile} onSaved={setProfile} />)}
      </div>
    </CardContent></Card>
    <footer className={styles.footer}><span>© {new Date().getFullYear()} CineBox</span><span>A little more you. A lot more cinema.</span></footer>
  </main>
}
