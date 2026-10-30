"use client";

import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { DriftWall } from "@/components/landing/drift-wall";
import { MovieTypeWheel } from "@/components/landing/movie-type-wheel";
import { SpecularButton } from "@/components/landing/specular-button";
import { StrokeText } from "@/components/landing/stroke-text";

import { getSession } from "@/lib/auth-session";

import { withHomeArtwork } from "@/lib/home-artwork";
import { mediaApi, type MediaItem } from "@/lib/media-api";
import { movieWallItems } from "@/lib/movie-wall-data";

import { HomeDashboard } from "./home-dashboard";

type AuthState = "checking" | "guest" | "authenticated";
type HomeVariant = "landing" | "home";

export function HomeExperience({ variant }: { variant: HomeVariant }) {
  const router = useRouter();
  const [authState, setAuthState] = useState<AuthState>("checking");
  const [trendingMovie, setTrendingMovie] = useState<MediaItem | null>(null);
  const [homeMovies, setHomeMovies] = useState<MediaItem[]>([]);
  const [homeMoviesLoading, setHomeMoviesLoading] = useState(variant === "home");
  const [homeMoviesError, setHomeMoviesError] = useState("");
  const [homeMoviesReload, setHomeMoviesReload] = useState(0);

  useEffect(() => {
    let active = true;
    const syncSession = () => {
      void getSession()
        .then((user) => {
          if (active) setAuthState(user ? "authenticated" : "guest");
        })
        .catch(() => {
          if (active) setAuthState("guest");
        });
    };
    syncSession();
    window.addEventListener("auth-session-changed", syncSession);
    window.addEventListener("storage", syncSession);
    return () => {
      active = false;
      window.removeEventListener("storage", syncSession);
      window.removeEventListener("auth-session-changed", syncSession);
    };
  }, []);

  useEffect(() => {
    if (variant === "home" && authState === "guest") router.replace("/login");
  }, [authState, router, variant]);

  useEffect(() => {
    if (variant !== "home" || authState !== "authenticated") return;

    let cancelled = false;

    Promise.allSettled([
      mediaApi.trending().then(withHomeArtwork),
      mediaApi
        .discoverMovies()
        .then(async (page) => ({ ...page, results: await withHomeArtwork(page.results) })),
    ])
      .then(([trendingRes, discoverRes]) => {
        if (cancelled) return;

        if (trendingRes.status === "fulfilled" && trendingRes.value.length > 0) {
          const trendingList = trendingRes.value;
          const featured =
            trendingList.find((item) => Boolean(item.backdrop_path)) || trendingList[0];
          if (featured) setTrendingMovie(featured);
        }

        if (discoverRes.status === "fulfilled") {
          const uniqueMovies = Array.from(
            new Map(
              discoverRes.value.results
                .filter((movie) => movie.poster_path)
                .map((movie) => [movie.tmdb_id, movie]),
            ).values(),
          );
          setHomeMovies(uniqueMovies);
          setHomeMoviesError("");
        } else {
          setHomeMovies([]);
          setHomeMoviesError(
            discoverRes.reason instanceof Error
              ? discoverRes.reason.message
              : "Movies could not be loaded right now.",
          );
        }
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setHomeMovies([]);
        setHomeMoviesError(
          error instanceof Error ? error.message : "Movies could not be loaded right now.",
        );
      })
      .finally(() => {
        if (!cancelled) setHomeMoviesLoading(false);
      });

    return () => {
      cancelled = true;
    };
  }, [authState, homeMoviesReload, variant]);

  const retryHomeMovies = () => {
    setHomeMoviesLoading(true);
    setHomeMoviesError("");
    setHomeMoviesReload((reload) => reload + 1);
  };

  if (authState === "checking") {
    return <main className="min-h-screen bg-[#05070b]" aria-label="Loading CineBox" />;
  }

  if (variant === "landing") {
    const authenticated = authState === "authenticated";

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

          <div className="pointer-events-none relative z-10 flex flex-col items-center justify-center px-6 text-center">
            <p className="mb-4 text-sm font-semibold uppercase tracking-[0.28em] text-[#45f0d0]">
              Action · Drama · Sci-Fi · Horror · Comedy
            </p>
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
    );
  }

  if (authState === "guest") {
    return <main className="min-h-screen bg-black" aria-label="Redirecting to login" />;
  }

  return (
    <HomeDashboard
      featured={trendingMovie}
      movies={homeMovies}
      loading={homeMoviesLoading}
      error={homeMoviesError}
      retry={retryHomeMovies}
    />
  );
}
