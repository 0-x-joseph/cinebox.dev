import { Search } from "lucide-react";
import Link from "next/link";

import { DriftWall } from "@/components/landing/drift-wall";
import { MovieTypeWheel } from "@/components/landing/movie-type-wheel";
import { SpecularButton } from "@/components/landing/specular-button";
import { StrokeText } from "@/components/landing/stroke-text";
import { Button } from "@/components/ui/button";
import { movieWallItems } from "@/lib/movie-wall-data";

export default function Home() {
  return (
    <main className="h-screen overflow-hidden bg-[#05070b] text-white">
      <section
        className="relative flex h-screen items-center justify-center overflow-hidden bg-[#05070b]"
      >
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
          dim={0.80}
          fade={0.80}
          parallax={0.65}
          overlayColor="#131822"
          className="absolute inset-0 z-0"
        />
        <div className="pointer-events-none absolute inset-0 z-[1] bg-[radial-gradient(circle_at_center,_rgba(5,7,11,0.04)_0%,rgba(5,7,11,0.18)_36%,rgba(5,7,11,0.46)_84%)]" />
        <div className="pointer-events-none absolute inset-0 z-[2] bg-[linear-gradient(180deg,rgba(5,7,11,0.1),rgba(5,7,11,0.32)_58%,rgba(5,7,11,0.62))]" />
        <div className="pointer-events-none absolute inset-0 z-[3] bg-[radial-gradient(circle_at_center,_transparent_0%,transparent_46%,rgba(0,0,0,0.28)_100%)]" />
        <MovieTypeWheel />

        <header className="absolute left-0 right-0 top-0 z-20 mx-auto flex w-full max-w-[1280px] items-center justify-between px-6 pt-6 md:px-8">
          <div className="text-3xl font-black tracking-tight text-[#45f0d0]">CineBox</div>

          <nav className="hidden items-center gap-6 text-sm text-white/80 md:flex">
            <Link href="/discover" className="transition hover:text-white">
              Discover
            </Link>
            <Link href="/login" className="transition hover:text-white">
              Log in
            </Link>
            <Button className="rounded-full bg-[#1de8c4] px-5 text-[#031018] hover:bg-[#45f0d0]">
              Join for free
            </Button>
            <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-2 text-white/70">
              <Search className="h-4 w-4" />
              <span>Search</span>
            </div>
          </nav>
        </header>

        <div className="pointer-events-none relative z-10 flex flex-col items-center justify-center px-6 text-center">
          <p className="mb-4 text-sm font-semibold uppercase tracking-[0.28em] text-[#45f0d0]">
            Action · Drama · Sci-Fi · Horror · Comedy
          </p>
          <h1 className="w-full max-w-4xl text-4xl font-black tracking-tight text-white md:text-6xl">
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
          >
            Get Started
          </SpecularButton>
        </div>
      </section>
    </main>
  );
}
