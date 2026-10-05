"use client"

import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { ArrowLeft, ArrowUpRight, ChartNoAxesCombined, Compass, Globe2, ShieldCheck, UserRound } from "lucide-react"
import Link from "next/link"
import { useEffect, useRef, useState } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent } from "@/components/ui/card"
import { ProfileError, usersApi, type UserProfile } from "@/lib/users-api"
import { AccountSecurity } from "./account-security"
import { ProfileEditor } from "./profile-editor"
import styles from "./profile.module.css"
import { SocialProfile } from "./social-profile"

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
  return username ? <SocialProfile key={username} username={username} /> : <AccountProfile />
}

function AccountProfile() {
  const [profile, setProfile] = useState<UserProfile | null>(null)
  const [state, setState] = useState<"loading" | "ready" | "error">("loading")
  const [error, setError] = useState<ProfileError | null>(null)
  const [attempt, setAttempt] = useState(0)
  const [section, setSection] = useState<"personal" | "security">("personal")
  useEffect(() => {
    let cancelled = false
    const load = usersApi.me()
    load.then((data) => { if (!data) throw new ProfileError(401, "Please sign in to continue."); if (!cancelled) { setProfile(data); setState("ready") } }).catch((caught) => {
      if (!cancelled) { setError(caught instanceof ProfileError ? caught : new ProfileError(0, "We couldn’t reach CineBox. Please try again.")); setState("error") }
    })
    return () => { cancelled = true }
  }, [attempt])

  const publicPath = `/users/${encodeURIComponent(profile?.username ?? "")}`

  return <main className={styles.page}>
    <header className={styles.header}><Link href="/home" className={styles.brand}>CineBox<span>.</span></Link><nav aria-label="Main navigation"><Link href="/discover"><Compass size={17} /> Discover</Link><ProfileToggle publicPath={profile ? publicPath : undefined} /></nav></header>
    <div className={styles.breadcrumb}><Link href="/home"><ArrowLeft size={15} /> Back to your cinema</Link><span>ACCOUNT / SETTINGS</span></div>
    <Card className={styles.shell}><CardContent className={styles.shellContent}>
      <aside className={styles.sidebar}><p className={styles.eyebrow}>YOUR CINEBOX</p><h2>User profile<br /> management</h2><nav aria-label="Profile navigation">
        <button type="button" aria-pressed={section === "personal"} aria-controls="personal-panel" className={section === "personal" ? styles.active : undefined} onClick={() => setSection("personal")}><UserRound size={18} /> Personal information</button>
        <button type="button" aria-pressed={section === "security"} aria-controls="security-panel" className={section === "security" ? styles.active : undefined} onClick={() => setSection("security")}><ShieldCheck size={18} /> Account security</button>
        <button type="button" onClick={() => { setSection("personal"); requestAnimationFrame(() => document.getElementById("privacy")?.scrollIntoView({ block: "center" })) }}><ShieldCheck size={18} /> Privacy & preferences</button>
        {profile && <Link href={publicPath}><Globe2 size={18} /> Public profile <ArrowUpRight size={14} /></Link>}
        <Link href="/profile/analytics"><ChartNoAxesCombined size={18} /> Analytics</Link>
        <Link href="/watchlists"><Globe2 size={18} /> My watchlists</Link>
        <Link href="/discover"><Compass size={18} /> Explore CineBox</Link>
      </nav><div className={styles.sidebarNote}><span className={styles.noteIcon}>C.</span><p>Good films.<br />Better connections.</p><span>Make this little corner of cinema yours.</span></div></aside>
      <div className={styles.main}>
        {state === "loading" && <div role="status" className={styles.loading}><div /><div /><div /><span className="sr-only">Loading profile…</span></div>}
        {state === "error" && <FeedbackAlert tone="error" className="mx-auto my-8 max-w-xl"><h1>{error?.status === 401 ? "Your cinema is waiting." : "We couldn’t open this profile."}</h1><p>{error?.message}</p>{error?.status === 401 ? <Link href="/login?next=%2Fprofile" className={styles.primaryLink}>Sign in to continue</Link> : <Button onClick={() => { setState("loading"); setAttempt((value) => value + 1) }}>Try again</Button>}</FeedbackAlert>}
        {state === "ready" && profile && <><div id="personal-panel" hidden={section !== "personal"}><ProfileEditor profile={profile} onSaved={setProfile} /></div><div id="security-panel" hidden={section !== "security"}>{section === "security" && <AccountSecurity />}</div></>}
      </div>
    </CardContent></Card>
    <footer className={styles.footer}><span>© {new Date().getFullYear()} CineBox</span><span>A little more you. A lot more cinema.</span></footer>
  </main>
}
