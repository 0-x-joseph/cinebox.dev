"use client"

import { FeedbackAlert } from "@/components/ui/feedback-alert"

import { LogOut, UserRound } from "lucide-react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"

import { DriftWall } from "@/components/landing/drift-wall"
import { MovieTypeWheel } from "@/components/landing/movie-type-wheel"
import { SpecularButton } from "@/components/landing/specular-button"
import { StrokeText } from "@/components/landing/stroke-text"
import { Button } from "@/components/ui/button"
import { getSession, sessionChanged } from "@/lib/auth-session"
import { authApi } from "@/lib/auth-api"
import { mediaApi, type MediaItem } from "@/lib/media-api"
import { movieWallItems } from "@/lib/movie-wall-data"

import { HomeDashboard } from "./home-dashboard"

type AuthState = "checking" | "guest" | "authenticated"
type HomeVariant = "landing" | "home"

function ProfileMenu({ onLoggedOut }: { onLoggedOut: () => void }) {
  const router = useRouter()
  const menuRef = useRef<HTMLDivElement>(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const [loggingOut, setLoggingOut] = useState(false)
  const [logoutError, setLogoutError] = useState("")

  useEffect(() => {
    if (!profileOpen) return
    const closeMenu = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setProfileOpen(false)
    }
    window.addEventListener("pointerdown", closeMenu)
    return () => window.removeEventListener("pointerdown", closeMenu)
  }, [profileOpen])

  const logout = async () => {
    setLoggingOut(true)
    setLogoutError("")
    try {
      await authApi.logout()
      sessionChanged()
      setProfileOpen(false)
      setLoggingOut(false)
      onLoggedOut()
      router.replace("/")
    } catch {
      setLogoutError("Could not sign out. Check your connection and try again.")
    } finally { setLoggingOut(false) }
  }

  return (
    <div ref={menuRef} className="relative">
      <button
        type="button"
        title="Open profile menu"
        aria-label="Open profile menu"
        aria-expanded={profileOpen}
        onClick={() => setProfileOpen((open) => !open)}
        className="grid h-10 w-10 place-items-center border border-[#45f0d0]/50 bg-[#45f0d0]/10 text-[#45f0d0] transition hover:bg-[#45f0d0]/20"
      >
        <UserRound className="h-5 w-5" />
      </button>
      {profileOpen && (
        <div className="absolute right-0 mt-2 w-48 border border-white/15 bg-[#0b0d10] p-2 shadow-2xl">
          {logoutError && <FeedbackAlert tone="error" >{logoutError}</FeedbackAlert>}
          <p className="px-3 py-2 text-xs uppercase tracking-[0.18em] text-white/40">Your profile</p>
          <Link href="/watchlists" className="flex min-h-11 items-center px-3 text-sm text-white/75">My watchlists</Link>
          <Link href="/profile" className="flex items-center gap-3 px-3 py-2.5 text-sm text-white/75 hover:bg-white/5 hover:text-white"><UserRound className="h-4 w-4" /> Manage profile</Link>
          <button type="button" disabled={loggingOut} onClick={() => void logout()} className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm text-white/75 transition hover:bg-white/5 hover:text-white disabled:opacity-50">
            <LogOut className="h-4 w-4" />
            {loggingOut ? "Signing out..." : "Sign out"}
          </button>
        </div>
      )}
    </div>
  )
}

export function HomeExperience({ variant }: { variant: HomeVariant }) {
  const router = useRouter()
  const [authState, setAuthState] = useState<AuthState>("checking")
  const [trendingMovie, setTrendingMovie] = useState<MediaItem | null>(null)
  const [homeMovies, setHomeMovies] = useState<MediaItem[]>([])
  const [homeMoviesLoading, setHomeMoviesLoading] = useState(variant === "home")
  const [homeMoviesError, setHomeMoviesError] = useState("")
  const [homeMoviesReload, setHomeMoviesReload] = useState(0)

  useEffect(() => {
    let active = true
    const syncSession = () => { void getSession().then(user => { if (active) setAuthState(user ? "authenticated" : "guest") }).catch(() => { if (active) setAuthState("guest") }) }
    syncSession()
    window.addEventListener("auth-session-changed", syncSession)
    window.addEventListener("storage", syncSession)
    return () => { active = false; window.removeEventListener("storage", syncSession); window.removeEventListener("auth-session-changed", syncSession) }
  }, [])

  useEffect(() => {
    if (variant === "home" && authState === "guest") router.replace("/login")
  }, [authState, router, variant])

  useEffect(() => {
    if (variant !== "home" || authState !== "authenticated") return

    let cancelled = false

    Promise.allSettled([
      mediaApi.trending(),
      mediaApi.discoverMovies(),
    ])
      .then(([trendingRes, discoverRes]) => {
        if (cancelled) return

        if (trendingRes.status === "fulfilled" && trendingRes.value.length > 0) {
          const trendingList = trendingRes.value
          const featured = trendingList.find((item) => Boolean(item.backdrop_path)) || trendingList[0]
          if (featured) setTrendingMovie(featured)
        }

        if (discoverRes.status === "fulfilled") {
          const uniqueMovies = Array.from(
            new Map(
              discoverRes.value.results
                .filter((movie) => movie.poster_path)
                .map((movie) => [movie.tmdb_id, movie]),
            ).values(),
          )
          setHomeMovies(uniqueMovies)
          setHomeMoviesError("")
        } else {
          setHomeMovies([])
          setHomeMoviesError(
            discoverRes.reason instanceof Error
              ? discoverRes.reason.message
              : "Movies could not be loaded right now.",
          )
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return
        setHomeMovies([])
        setHomeMoviesError(error instanceof Error ? error.message : "Movies could not be loaded right now.")
      })
      .finally(() => {
        if (!cancelled) setHomeMoviesLoading(false)
      })

    return () => {
      cancelled = true
    }
  }, [authState, homeMoviesReload, variant])

  const retryHomeMovies = () => {
    setHomeMoviesLoading(true)
    setHomeMoviesError("")
    setHomeMoviesReload((reload) => reload + 1)
  }

  if (authState === "checking") {
    return <main className="min-h-screen bg-[#05070b]" aria-label="Loading CineBox" />
  }

  if (variant === "landing") {
    const authenticated = authState === "authenticated"

    return (
      <main className="h-screen overflow-hidden bg-[#05070b] text-white">
        <section className="relative flex h-screen items-center justify-center overflow-hidden bg-[#05070b]">
          <DriftWall
            items={movieWallItems}
            columns={6}
            tileWidth={168}
            tileHeight={252}
            gap={18}
            tilt={15}
            turn={-16}
            roll={-2}
            speed={35}
            depth={130}
            dim={0.8}
            fade={0.8}
            parallax={0.65}
            overlayColor="#131822"
            className="absolute inset-0 z-0"
          />
          <div className="pointer-events-none absolute inset-0 z-[1] bg-[radial-gradient(circle_at_center,_rgba(5,7,11,0.04)_0%,rgba(5,7,11,0.18)_36%,rgba(5,7,11,0.46)_84%)]" />
          <div className="pointer-events-none absolute inset-0 z-[2] bg-[linear-gradient(180deg,rgba(5,7,11,0.1),rgba(5,7,11,0.32)_58%,rgba(5,7,11,0.62))]" />
          <div className="pointer-events-none absolute inset-0 z-[3] bg-[radial-gradient(circle_at_center,_transparent_0%,transparent_46%,rgba(0,0,0,0.28)_100%)]" />
          <MovieTypeWheel />

          <header className="absolute left-0 right-0 top-0 z-20 mx-auto flex w-full max-w-[1280px] items-center justify-between px-6 pt-6 md:px-8">
            <Link href="/" className="text-3xl font-black text-[#45f0d0]">CineBox</Link>
            <nav className="hidden items-center gap-6 text-sm text-white/80 md:flex">
              <Link href="/discover" className="transition hover:text-white">Discover</Link>
              {!authenticated && <Link href="/login" className="transition hover:text-white">Log in</Link>}
              {!authenticated && <Button onClick={() => router.push("/login")} className="rounded-full bg-[#1de8c4] px-5 text-[#031018] hover:bg-[#45f0d0]">Join for free</Button>}
              {authenticated && <ProfileMenu onLoggedOut={() => setAuthState("guest")} />}
            </nav>
          </header>

          <div className="pointer-events-none relative z-10 flex flex-col items-center justify-center px-6 text-center">
            <p className="mb-4 text-sm font-semibold uppercase tracking-[0.28em] text-[#45f0d0]">Action · Drama · Sci-Fi · Horror · Comedy</p>
            <h1 className="w-full max-w-4xl text-4xl font-black text-white md:text-6xl">
              <StrokeText
                text="For fans of TV... all of it."
                strokeColor="#45f0d0"
                fillColor="#ffffff"
                strokeWidth={1.5}
                drawDuration={1.3}
                fillDelay={0.18}
                stagger={0.035}
                fontSize={92}
                fontWeight={800}
                letterSpacing={-3}
              />
            </h1>
            <SpecularButton
              className="pointer-events-auto mt-8"
              tint="#45f0d0"
              tintOpacity={0.92}
              lineColor="#f8fafc"
              baseColor="#259681"
              textColor="#031018"
              intensity={1.5}
              thickness={1.2}
              proximity={320}
              autoAnimate
              onClick={() => router.push(authenticated ? "/home" : "/login")}
            >
              {authenticated ? "Enter CineBox" : "Get Started"}
            </SpecularButton>
          </div>
        </section>
      </main>
    )
  }

  if (authState === "guest") {
    return <main className="min-h-screen bg-black" aria-label="Redirecting to login" />
  }

  return <HomeDashboard featured={trendingMovie} movies={homeMovies} loading={homeMoviesLoading} error={homeMoviesError} retry={retryHomeMovies} profile={<ProfileMenu onLoggedOut={() => setAuthState("guest")} />} />
}
