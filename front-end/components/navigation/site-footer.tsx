import Link from "@/components/ui/app-link";

export function SiteFooter() {
  return (
    <footer className="border-t border-white/10 bg-[#080c0d] px-6 py-6 text-sm text-white/65">
      <div className="mx-auto flex max-w-[1600px] flex-col items-center justify-between gap-3 sm:flex-row">
        <Link
          href="/"
          prefetch={false}
          className="font-semibold text-[#45f0d0] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#45f0d0]"
        >
          CineBox<span className="text-white">.</span>
        </Link>
        <nav
          aria-label="Legal"
          className="flex flex-wrap items-center justify-center gap-x-6 gap-y-1"
        >
          <Link
            href="/terms"
            className="inline-flex min-h-11 items-center hover:text-[#45f0d0] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#45f0d0]"
          >
            Terms of Service
          </Link>
          <Link
            href="/privacy"
            className="inline-flex min-h-11 items-center hover:text-[#45f0d0] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#45f0d0]"
          >
            Privacy Policy
          </Link>
        </nav>
      </div>
    </footer>
  );
}
