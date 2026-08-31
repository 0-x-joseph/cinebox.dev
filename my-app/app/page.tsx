import { Search } from "lucide-react";

import { Button } from "@/components/ui/button";

export default function Home() {
  return (
    <main className="h-screen overflow-hidden bg-[#05070b] text-white">
      <section
        className="relative flex h-screen items-center justify-center overflow-hidden bg-[#05070b]"
        style={{
          backgroundImage:
            "linear-gradient(180deg, rgba(4,6,10,0.52), rgba(4,6,10,0.8)), url('/background.jpeg')",
          backgroundSize: "cover",
          backgroundPosition: "center",
        }}
      >
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,_rgba(15,23,42,0.15),_transparent_50%)]" />

        <header className="absolute left-0 right-0 top-0 z-20 mx-auto flex w-full max-w-[1280px] items-center justify-between px-6 pt-6 md:px-8">
          <div className="text-3xl font-black tracking-tight text-[#45f0d0]">serializd</div>

          <nav className="hidden items-center gap-6 text-sm text-white/80 md:flex">
            <a href="#" className="transition hover:text-white">
              Discover
            </a>
            <a href="#" className="transition hover:text-white">
              Log in
            </a>
            <Button className="rounded-full bg-[#1de8c4] px-5 text-[#031018] hover:bg-[#45f0d0]">
              Join for free
            </Button>
            <div className="flex items-center gap-2 rounded-full border border-white/10 bg-white/5 px-3 py-2 text-white/70">
              <Search className="h-4 w-4" />
              <span>Search</span>
            </div>
          </nav>
        </header>

        <div className="relative z-10 flex flex-col items-center justify-center text-center">
          <h1 className="max-w-4xl text-4xl font-black tracking-tight text-white md:text-6xl">
            For fans of TV... all of it.
          </h1>

          <Button className="mt-8 rounded-full bg-[#1de8c4] px-8 py-6 text-base font-semibold text-[#07141a] shadow-[0_0_30px_rgba(29,232,196,0.35)] transition hover:bg-[#45f0d0]">
            Get Started
          </Button>
        </div>
      </section>
    </main>
  );
}

