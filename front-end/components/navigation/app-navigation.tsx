"use client";

import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type ReactNode,
  type SVGProps,
} from "react";
import { usePathname, useRouter } from "next/navigation";
import Link from "@/components/ui/app-link";
import { Bookmark, Compass, Home, Menu, MessagesSquare, Search, UserRound, X } from "lucide-react";

import { ChatAvatar } from "@/components/chat/chat-avatar";
import GooeyDock from "@/components/ui/gooey-dock";
import { getSession } from "@/lib/auth-session";
import { Notifications } from "./notifications";

function ForYouIcon({
  size = 24,
  strokeWidth = 1.7,
  ...props
}: SVGProps<SVGSVGElement> & {
  size?: number | string;
}) {
  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={strokeWidth}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      {...props}
    >
      <rect x="2" y="4" width="20" height="16" rx="3" />
      <path d="M6 4v16M18 4v16" />
      <path d="M4 8v2m0 4v2m16-8v2m0 4v2" />
      <path d="M12 16s-4-2.5-4-5a2.25 2.25 0 0 1 4-1.4A2.25 2.25 0 0 1 16 11c0 2.5-4 5-4 5Z" />
    </svg>
  );
}

const requiresLogin = (path: string) =>
  ["/foryou", "/home", "/profile", "/chat", "/chat-user"].some(
    (route) => path === route || path.startsWith(`${route}/`),
  );

const destinations = [
  { href: "/home", label: "Home", icon: Home },
  { href: "/foryou", label: "For You", icon: ForYouIcon },
  { href: "/discover", label: "Discover", icon: Compass },
  { href: "/watchlists", label: "Watchlists", icon: Bookmark },
  { href: "/chat-user", label: "Messages", icon: MessagesSquare },
  { href: "/chat", label: "AI Chat", icon: ChatAvatar },
  { href: "/profile", label: "Profile", icon: UserRound },
];

export function AppNavigation({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();

  const [session, setSession] = useState<{
    path: string;
    signedIn: boolean;
    userId?: string | number;
  } | null>(null);

  const protectedPage = requiresLogin(pathname);

  useEffect(() => {
    let active = true;
    let request = 0;

    const sync = () => {
      const current = ++request;

      void getSession()
        .catch(() => null)
        .then((user) => {
          const signedIn = !!user;

          if (!active || current !== request) return;

          setSession({
            path: pathname,
            signedIn,
            userId: user?.id,
          });

          if (!signedIn && requiresLogin(pathname)) {
            router.replace(`/login?next=${encodeURIComponent(pathname + window.location.search)}`);
          }
        });
    };

    sync();

    window.addEventListener("auth-session-changed", sync);
    window.addEventListener("storage", sync);

    return () => {
      active = false;
      window.removeEventListener("auth-session-changed", sync);
      window.removeEventListener("storage", sync);
    };
  }, [pathname, router]);

  const [query, setQuery] = useState("");
  const [searchOpen, setSearchOpen] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const mobileMenu = useRef<HTMLDialogElement>(null);
  const menuToggle = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    mobileMenu.current?.close();
  }, [pathname]);

  useEffect(() => {
    const desktop = window.matchMedia("(min-width: 1024px)");
    const closeOnDesktop = () => {
      if (desktop.matches) mobileMenu.current?.close();
    };
    desktop.addEventListener("change", closeOnDesktop);
    return () => desktop.removeEventListener("change", closeOnDesktop);
  }, []);

  useEffect(() => {
    if (!menuOpen) return;
    const previous = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previous;
    };
  }, [menuOpen]);

  const searchToggle = useRef<HTMLButtonElement>(null);
  const shell = useRef<HTMLDivElement>(null);
  const header = useRef<HTMLElement>(null);

  function closeSearch() {
    setSearchOpen(false);
    searchToggle.current?.focus();
  }

  const visible =
    pathname === "/" ||
    destinations.some(({ href }) => pathname === href || pathname.startsWith(`${href}/`)) ||
    pathname.startsWith("/media/") ||
    pathname.startsWith("/users/");

  useLayoutEffect(() => {
    const container = shell.current;
    const navigation = header.current;

    if (!visible || !container || !navigation) return;

    const updateHeight = () => {
      container.style.setProperty(
        "--app-nav-height",
        `${navigation.getBoundingClientRect().height}px`,
      );
    };

    updateHeight();

    const observer = new ResizeObserver(updateHeight);
    observer.observe(navigation);

    return () => {
      observer.disconnect();
      container.style.removeProperty("--app-nav-height");
    };
  }, [visible]);

  return (
    <div
      ref={shell}
      className={visible ? "app-navigation-shell" : undefined}
      style={
        {
          "--app-nav-height": visible ? undefined : "0px",
          paddingTop: "var(--app-nav-height, 0px)",
        } as CSSProperties
      }
    >
      {visible && (
        <header
          ref={header}
          className="fixed inset-x-0 top-0 z-40 border-b border-white/10 bg-[#080c0d]/95 pt-[env(safe-area-inset-top)]"
        >
          <div className="mx-auto grid max-w-[1600px] grid-cols-[1fr_auto] items-center gap-x-3 px-3 py-4 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)] lg:px-6">
            <div className="col-start-1 row-start-1 flex items-center justify-start gap-3">
              <Link
                href="/"
                prefetch={false}
                aria-label="CineBox home"
                className="text-xl font-black tracking-tight text-[#45f0d0] sm:text-2xl"
              >
                CineBox<span className="text-white">.</span>
              </Link>
            </div>

            <GooeyDock
              className="!hidden lg:!flex lg:col-start-2 lg:row-start-1"
              items={destinations.map((item) => ({
                ...item,
                href:
                  session && !session.signedIn && requiresLogin(item.href)
                    ? `/login?next=${encodeURIComponent(item.href)}`
                    : item.href,
                active:
                  pathname === item.href ||
                  pathname.startsWith(`${item.href}/`) ||
                  (item.href === "/home" && pathname === "/"),
              }))}
            />

            <div className="relative col-start-2 row-start-1 flex min-w-0 items-center justify-self-end gap-2 lg:col-start-3">
              {session?.signedIn && <Notifications key={session.userId} />}

              <button
                ref={searchToggle}
                type="button"
                aria-label={searchOpen ? "Close search" : "Open search"}
                aria-expanded={searchOpen}
                aria-controls="app-search"
                onClick={() => setSearchOpen((open) => !open)}
                className="grid size-12 sm:size-14 place-items-center rounded-full border border-white/15 bg-white/5 text-[#45f0d0] transition-colors hover:bg-white/10 focus-visible:outline-2 focus-visible:outline-[#45f0d0]"
              >
                {searchOpen ? <X className="size-6" /> : <Search className="size-6" />}
              </button>

              <button
                ref={menuToggle}
                type="button"
                aria-label="Open navigation"
                aria-expanded={menuOpen}
                aria-controls="mobile-navigation"
                onClick={() => {
                  setSearchOpen(false);
                  mobileMenu.current?.showModal();
                  setMenuOpen(true);
                }}
                className="grid size-12 place-items-center rounded-full border border-white/15 bg-white/5 text-[#45f0d0] focus-visible:outline-2 focus-visible:outline-[#45f0d0] lg:hidden"
              >
                <Menu className="size-6" />
              </button>

              {searchOpen && (
                <form
                  id="app-search"
                  role="search"
                  onKeyDown={(event) => {
                    if (event.key === "Escape") {
                      event.preventDefault();
                      closeSearch();
                    }
                  }}
                  onSubmit={(event) => {
                    event.preventDefault();

                    router.push(
                      query.trim()
                        ? `/discover?q=${encodeURIComponent(query.trim())}`
                        : "/discover",
                    );

                    closeSearch();
                  }}
                  className="absolute top-full right-0 z-50 mt-3 flex w-[min(24rem,calc(100vw-1.5rem))] items-center rounded-full border border-white/20 bg-[#102022] shadow-xl motion-safe:animate-in motion-safe:fade-in motion-safe:slide-in-from-top-2 motion-safe:duration-200"
                >
                  <input
                    autoFocus
                    aria-label="Search movies and TV"
                    placeholder="Search movies and TV…"
                    value={query}
                    onChange={(event) => setQuery(event.target.value)}
                    className="h-11 w-full min-w-0 rounded-l-full bg-transparent pl-4 text-sm text-white outline-none focus-visible:ring-2 focus-visible:ring-[#45f0d0]"
                  />

                  <button
                    type="submit"
                    aria-label="Search"
                    className="grid size-11 shrink-0 place-items-center rounded-full text-[#45f0d0] focus-visible:outline-2"
                  >
                    <Search className="size-6" />
                  </button>
                </form>
              )}
            </div>
          </div>
        </header>
      )}

      {visible && (
        <dialog
          ref={mobileMenu}
          id="mobile-navigation"
          aria-labelledby="mobile-navigation-title"
          onClose={() => {
            setMenuOpen(false);
            if (menuToggle.current?.getClientRects().length) menuToggle.current.focus();
          }}
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              const bounds = event.currentTarget.getBoundingClientRect();
              if (
                event.clientX < bounds.left ||
                event.clientX > bounds.right ||
                event.clientY < bounds.top ||
                event.clientY > bounds.bottom
              )
                event.currentTarget.close();
            }
          }}
          className="fixed inset-y-0 left-auto right-0 m-0 h-dvh max-h-none w-[min(20rem,calc(100vw-2rem))] max-w-none border-l border-white/10 bg-[#080c0d] p-5 text-white shadow-2xl backdrop:bg-black/60"
        >
          <div className="flex items-center justify-between pt-[env(safe-area-inset-top)]">
            <h2 id="mobile-navigation-title" className="text-lg font-semibold text-[#45f0d0]">
              Explore CineBox
            </h2>
            <button
              type="button"
              aria-label="Close navigation"
              onClick={() => mobileMenu.current?.close()}
              className="grid size-11 place-items-center rounded-full border border-white/15 focus-visible:outline-2 focus-visible:outline-[#45f0d0]"
            >
              <X className="size-5" />
            </button>
          </div>
          <nav
            aria-label="Mobile navigation"
            className="mt-6 flex flex-col gap-2 pb-[env(safe-area-inset-bottom)]"
          >
            {destinations.map(({ href, label, icon: Icon }) => {
              const active =
                pathname === href ||
                pathname.startsWith(`${href}/`) ||
                (href === "/home" && pathname === "/");
              return (
                <Link
                  key={href}
                  prefetch={false}
                  href={
                    session && !session.signedIn && requiresLogin(href)
                      ? `/login?next=${encodeURIComponent(href)}`
                      : href
                  }
                  aria-current={active ? "page" : undefined}
                  onClick={() => mobileMenu.current?.close()}
                  className={`flex min-h-12 items-center gap-4 rounded-xl px-4 py-3 focus-visible:outline-2 focus-visible:outline-[#45f0d0] ${active ? "bg-[#45f0d0]/10 text-[#45f0d0]" : "text-white/75 hover:bg-white/5"}`}
                >
                  <Icon className="size-6 shrink-0" />
                  <span>{label}</span>
                </Link>
              );
            })}
          </nav>
        </dialog>
      )}

      {protectedPage && (session?.path !== pathname || !session.signedIn) ? (
        <main
          className="min-h-[calc(100dvh-var(--app-nav-height,0px))] bg-[#080c0d]"
          aria-busy="true"
        >
          <p role="status" className="sr-only">
            Checking your session…
          </p>
        </main>
      ) : (
        children
      )}
    </div>
  );
}
