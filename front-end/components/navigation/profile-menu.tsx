"use client";
import { useEffect, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "@/components/ui/app-link";
import { LogOut, UserRound } from "lucide-react";
import { FeedbackAlert } from "@/components/ui/feedback-alert";
import { authApi } from "@/lib/auth-api";
import { sessionChanged } from "@/lib/auth-session";

export function ProfileMenu({ onLoggedOut }: { onLoggedOut: () => void }) {
  const router = useRouter();
  const menuRef = useRef<HTMLDivElement>(null);
  const [profileOpen, setProfileOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");

  useEffect(() => {
    if (!profileOpen) return;
    const closeMenu = (event: PointerEvent) => {
      if (!menuRef.current?.contains(event.target as Node)) setProfileOpen(false);
    };
    window.addEventListener("pointerdown", closeMenu);
    return () => window.removeEventListener("pointerdown", closeMenu);
  }, [profileOpen]);

  const logout = async () => {
    setLoggingOut(true);
    setLogoutError("");
    try {
      await authApi.logout();
      sessionChanged();
      setProfileOpen(false);
      setLoggingOut(false);
      onLoggedOut();
      router.replace("/");
    } catch {
      setLogoutError("Could not sign out. Check your connection and try again.");
    } finally {
      setLoggingOut(false);
    }
  };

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
          {logoutError && <FeedbackAlert tone="error">{logoutError}</FeedbackAlert>}
          <p className="px-3 py-2 text-xs uppercase tracking-[0.18em] text-white/40">
            Your profile
          </p>
          <Link
            href="/watchlists"
            className="flex min-h-11 items-center px-3 text-sm text-white/75"
          >
            My watchlists
          </Link>
          <Link
            href="/profile"
            className="flex items-center gap-3 px-3 py-2.5 text-sm text-white/75 hover:bg-white/5 hover:text-white"
          >
            <UserRound className="h-4 w-4" /> Manage profile
          </Link>
          <button
            type="button"
            disabled={loggingOut}
            onClick={() => void logout()}
            className="flex w-full items-center gap-3 px-3 py-2.5 text-left text-sm text-white/75 transition hover:bg-white/5 hover:text-white disabled:opacity-50"
          >
            <LogOut className="h-4 w-4" />
            {loggingOut ? "Signing out..." : "Sign out"}
          </button>
        </div>
      )}
    </div>
  );
}
