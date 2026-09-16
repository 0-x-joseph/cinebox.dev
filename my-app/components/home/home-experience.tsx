"use client"

import { LoaderCircle, LogOut, RefreshCw, Search, UserRound } from "lucide-react"
import Image from "next/image"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { useEffect, useRef, useState } from "react"

import { DriftWall } from "@/components/landing/drift-wall"
import { MovieTypeWheel } from "@/components/landing/movie-type-wheel"
import { SpecularButton } from "@/components/landing/specular-button"
import { StrokeText } from "@/components/landing/stroke-text"
import { Button } from "@/components/ui/button"
import { authApi } from "@/lib/auth-api"
import { mediaApi, type MediaItem } from "@/lib/media-api"
import { movieWallItems } from "@/lib/movie-wall-data"

import { ScrollExpand } from "./scroll-expand"

type AuthState = "checking" | "guest" | "authenticated"
type HomeVariant = "landing" | "home"

function hasSession() {
  return Boolean(localStorage.getItem("access_token") && localStorage.getItem("refresh_token"))
}

function ProfileMenu({ onLoggedOut }: { onLoggedOut: () => void }) {
  const router = useRouter()
  const menuRef = useRef<HTMLDivElement>(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const [loggingOut, setLoggingOut] = useState(false)

  useEffect(() => {
    if (!profileOpen) return
    const closeMenu = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setProfileOpen(false)
    }
    window.addEventListener("pointerdown", closeMenu)
    return () => window.removeEventListener("pointerdown", closeMenu)
  }, [profileOpen])

  const logout = async () => {
    const refresh = localStorage.getItem("refresh_token")
    const access = localStorage.getItem("access_token") ?? undefined
    setLoggingOut(true)
    try {
      if (refresh) await authApi.logout(refresh, access)
    } catch {
      // A local logout should still complete when the token is already expired.
    } finally {
      localStorage.removeItem("access_token")
      localStorage.removeItem("refresh_token")
      setProfileOpen(false)
      setLoggingOut(false)
      onLoggedOut()
      router.replace("/")
    }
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
    const syncSession = () => setAuthState(hasSession() ? "authenticated" : "guest")
    syncSession()
    window.addEventListener("storage", syncSession)
    return () => window.removeEventListener("storage", syncSession)
  }, [])

  useEffect(() => {
    if (variant === "home" && authState === "guest") router.replace("/login")
  }, [authState, router, variant])

  useEffect(() => {
    if (variant !== "home" || authState !== "authenticated") return

    let cancelled = false
    setHomeMoviesLoading(true)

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
    return <main className="min-h-screen bg-[#0507Loading CineBox0b]" aria-label="Loading CineBox" />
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

  const backdropSrc = trendingMovie?.backdrop_path || trendingMovie?.poster_path || ""

  return (
    <main className="min-h-screen bg-black text-white">
      <header className="fixed left-0 right-0 top-0 z-40 border-b border-white/10 bg-black/55 backdrop-blur-xl">
        <div className="mx-auto flex h-20 w-full max-w-[1280px] items-center justify-between px-5 md:px-8">
          <Link href="/" className="text-2xl font-black text-[#45f0d0] md:text-3xl">CineBox</Link>
          <nav className="flex items-center gap-2 md:gap-4">
            <Link href="/watchlists" className="text-sm text-white/70">Watchlists</Link>
            <Link href="/discover" className="hidden text-sm text-white/70 transition hover:text-white sm:block">Discover</Link>
            <button type="button" title="Search movies" aria-label="Search movies" className="grid h-10 w-10 place-items-center border border-white/15 bg-black/30 text-white/75 transition hover:border-[#45f0d0]/60 hover:text-[#45f0d0]">
              <Search className="h-4 w-4" />
            </button>
            <ProfileMenu onLoggedOut={() => setAuthState("guest")} />
          </nav>
        </div>
      </header>

      <ScrollExpand
        src={backdropSrc}
        alt={trendingMovie?.title ? `${trendingMovie.title} backdrop` : "Featured movie backdrop"}
        title="Welcome back. Your next story starts here."
        scrollHint="Scroll to enter"
        startWidth={52}
        startHeight={60}
        mediaZoom={1.2}
        overlayScrim={0.68}
      >
        <p className="text-xs font-semibold uppercase tracking-[0.28em] text-[#45f0d0]">
          Trending tonight
        </p>
        {trendingMovie ? (
          <>
            <h1 className="mt-3 text-4xl font-black md:text-6xl">{trendingMovie.title}</h1>
            {trendingMovie.overview && (
              <p className="mt-3 max-w-xl text-sm leading-6 text-white/70 line-clamp-3 md:text-base">
                {trendingMovie.overview}
              </p>
            )}
            <div className="mt-5">
              <Link
                href={`/media/${trendingMovie.media_type || "movie"}/${trendingMovie.tmdb_id}`}
                className="inline-flex items-center gap-2 rounded-full border border-[#45f0d0] bg-[#45f0d0]/10 px-5 py-2.5 text-sm font-semibold text-[#45f0d0] transition hover:bg-[#45f0d0] hover:text-black"
              >
                View details
              </Link>
            </div>
          </>
        ) : (
          <div className="mt-3 space-y-3">
            <div className="h-10 w-72 animate-pulse rounded bg-white/10" />
            <div className="h-16 w-full max-w-xl animate-pulse rounded bg-white/5" />
          </div>
        )}
      </ScrollExpand>

      <section id="movies" className="scroll-mt-20 bg-black px-5 py-20 md:px-8 md:py-28">
        <div className="mx-auto max-w-[1280px]">
          <p className="text-xs font-semibold uppercase tracking-[0.26em] text-[#45f0d0]">Made for your next watch</p>
          <div className="mt-3 flex items-end justify-between gap-6">
            <h2 className="text-3xl font-black md:text-5xl">Explore the collection</h2>
            {!homeMoviesLoading && !homeMoviesError && (
              <span className="hidden text-sm text-white/40 sm:block">{homeMovies.length} movies</span>
            )}
          </div>
          {homeMoviesLoading && (
            <div className="grid min-h-72 place-items-center" role="status" aria-label="Loading movies">
              <LoaderCircle className="h-7 w-7 animate-spin text-[#45f0d0]" />
            </div>
          )}
          {!homeMoviesLoading && homeMoviesError && (
            <div className="mt-10 flex min-h-64 flex-col items-center justify-center border-y border-white/10 px-5 text-center">
              <p className="max-w-md text-sm leading-6 text-white/55">{homeMoviesError}</p>
              <button type="button" onClick={retryHomeMovies} className="mt-5 inline-flex items-center gap-2 border border-[#45f0d0]/50 px-4 py-2.5 text-sm font-semibold text-[#45f0d0] transition hover:bg-[#45f0d0] hover:text-black">
                <RefreshCw className="h-4 w-4" />
                Try again
              </button>
            </div>
          )}
          {!homeMoviesLoading && !homeMoviesError && homeMovies.length === 0 && (
            <div className="mt-10 grid min-h-64 place-items-center border-y border-white/10 text-sm text-white/45">No movies are available yet.</div>
          )}
          {!homeMoviesLoading && !homeMoviesError && homeMovies.length > 0 && (
            <div className="mt-10 grid grid-cols-2 gap-x-4 gap-y-8 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
              {homeMovies.map((movie) => (
                <div key={movie.tmdb_id} className="min-w-0"><Link
                  href={`/media/${movie.media_type || "movie"}/${movie.tmdb_id}`}
                  className="group min-w-0 transition focus:outline-none focus-visible:ring-2 focus-visible:ring-[#45f0d0]"
                >
                  <article>
                    <div className="relative aspect-[2/3] overflow-hidden rounded-md bg-white/5">
                      <Image
                        src={movie.poster_path!}
                        alt={`${movie.title} poster`}
                        fill
                        sizes="(max-width: 640px) 50vw, (max-width: 1024px) 33vw, 17vw"
                        className="object-cover transition duration-500 group-hover:scale-105"
                      />
                      <div className="absolute inset-0 bg-black/0 transition group-hover:bg-black/15" />
                    </div>
                    <h3 className="mt-3 truncate text-sm font-semibold text-white/85 group-hover:text-[#45f0d0]">
                      {movie.title}
                    </h3>
                  </article>
                </Link></div>
              ))}
            </div>
          )}
        </div>
      </section>
    </main>
  )
}
