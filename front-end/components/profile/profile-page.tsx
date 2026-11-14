"use client";

import { FeedbackAlert } from "@/components/ui/feedback-alert";

import {
  ArrowLeft,
  ArrowUpRight,
  ChartNoAxesCombined,
  Compass,
  Globe2,
  LogOut,
  ShieldCheck,
  UserRound,
} from "lucide-react";
import Link from "@/components/ui/app-link";
import { useRouter } from "next/navigation";
import { authApi } from "@/lib/auth-api";
import { sessionChanged } from "@/lib/auth-session";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import { ProfileError, usersApi, type UserProfile } from "@/lib/users-api";
import { MyRatings } from "./my-ratings";
import { MyPosts } from "./my-posts";
import { BlockedUsers } from "./block-controls";
import { DataExports } from "./data-exports";
import { AccountSecurity } from "./account-security";
import { ProfileEditor } from "./profile-editor";
import styles from "./profile.module.css";
import { SocialProfile } from "./social-profile";

export function ProfilePage({ username }: { username?: string }) {
  return username ? <SocialProfile key={username} username={username} /> : <AccountProfile />;
}

function AccountProfile() {
  const router = useRouter();
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutError, setLogoutError] = useState("");

  async function signOut() {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutError("");
    try {
      await authApi.logout();
      sessionChanged();
      router.replace("/");
    } catch {
      setLogoutError("Could not sign out. Check your connection and try again.");
      setLoggingOut(false);
    }
  }

  const [profile, setProfile] = useState<UserProfile | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "error">("loading");
  const [error, setError] = useState<ProfileError | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [section, setSection] = useState<
    "personal" | "security" | "exports" | "ratings" | "posts" | "blocked"
  >("personal");
  useEffect(() => {
    let cancelled = false;
    const load = usersApi.me();
    load
      .then((data) => {
        if (!data) throw new ProfileError(401, "Please sign in to continue.");
        if (!cancelled) {
          setProfile(data);
          setState("ready");
        }
      })
      .catch((caught) => {
        if (!cancelled) {
          setError(
            caught instanceof ProfileError
              ? caught
              : new ProfileError(0, "We couldn’t reach CineBox. Please try again."),
          );
          setState("error");
        }
      });
    return () => {
      cancelled = true;
    };
  }, [attempt]);

  const publicPath = `/users/${encodeURIComponent(profile?.username ?? "")}`;

  return (
    <main className={styles.page}>
      <div className={styles.breadcrumb}>
        <Link href="/home" prefetch={false}>
          <ArrowLeft size={15} /> Back to your cinema
        </Link>
        <button
          type="button"
          disabled={loggingOut}
          onClick={() => void signOut()}
          className={styles.signOut}
        >
          <LogOut size={18} />
          {loggingOut ? "Signing out…" : "Sign out"}
        </button>
      </div>
      {logoutError && (
        <FeedbackAlert tone="error" className="mx-6 mb-4">
          {logoutError}
        </FeedbackAlert>
      )}
      <div className={styles.shell}>
        <div className={styles.shellContent}>
          <aside className={styles.sidebar}>
            <p className={styles.eyebrow}>YOUR CINEBOX</p>
            <h2>
              User profile
              <br /> management
            </h2>
            <nav aria-label="Profile navigation">
              <button
                type="button"
                aria-pressed={section === "personal"}
                aria-controls="personal-panel"
                className={section === "personal" ? styles.active : undefined}
                onClick={() => setSection("personal")}
              >
                <UserRound size={18} /> Personal information
              </button>
              <button
                type="button"
                aria-pressed={section === "security"}
                aria-controls="security-panel"
                className={section === "security" ? styles.active : undefined}
                onClick={() => setSection("security")}
              >
                <ShieldCheck size={18} /> Account security
              </button>
              <button
                type="button"
                onClick={() => {
                  setSection("personal");
                  requestAnimationFrame(() =>
                    document.getElementById("privacy")?.scrollIntoView({ block: "center" }),
                  );
                }}
              >
                <ShieldCheck size={18} /> Privacy & preferences
              </button>
              <button
                type="button"
                aria-pressed={section === "exports"}
                aria-controls="exports-panel"
                className={section === "exports" ? styles.active : undefined}
                onClick={() => setSection("exports")}
              >
                <ShieldCheck size={18} /> Personal data export
              </button>
              {(
                [
                  ["ratings", "My ratings"],
                  ["posts", "My posts"],
                  ["blocked", "Blocked users"],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  aria-pressed={section === key}
                  aria-controls={`${key}-panel`}
                  className={section === key ? styles.active : undefined}
                  onClick={() => setSection(key)}
                >
                  <UserRound size={18} />
                  {label}
                </button>
              ))}
              {profile && (
                <Link href={publicPath}>
                  <Globe2 size={18} /> Public profile <ArrowUpRight size={14} />
                </Link>
              )}
              <Link href="/profile/analytics" prefetch={false}>
                <ChartNoAxesCombined size={18} /> Analytics
              </Link>
              <Link href="/watchlists">
                <Globe2 size={18} /> My watchlists
              </Link>
              <Link href="/discover">
                <Compass size={18} /> Explore CineBox
              </Link>
            </nav>
            <div className={styles.sidebarNote}>
              <span className={styles.noteIcon}>C.</span>
              <p>
                Good films.
                <br />
                Better connections.
              </p>
              <span>Make this little corner of cinema yours.</span>
            </div>
          </aside>
          <div className={styles.main}>
            {state === "loading" && (
              <div role="status" className={styles.loading}>
                <div />
                <div />
                <div />
                <span className="sr-only">Loading profile…</span>
              </div>
            )}
            {state === "error" && (
              <FeedbackAlert tone="error" className="mx-auto my-8 max-w-xl">
                <h1>
                  {error?.status === 401
                    ? "Your cinema is waiting."
                    : "We couldn’t open this profile."}
                </h1>
                <p>{error?.message}</p>
                {error?.status === 401 ? (
                  <Link href="/login?next=%2Fprofile" className={styles.primaryLink}>
                    Sign in to continue
                  </Link>
                ) : (
                  <Button
                    onClick={() => {
                      setState("loading");
                      setAttempt((value) => value + 1);
                    }}
                  >
                    Try again
                  </Button>
                )}
              </FeedbackAlert>
            )}
            {state === "ready" && profile && (
              <>
                <div id="ratings-panel">
                  {section === "ratings" && <MyRatings key={String(profile.id)} />}
                </div>
                <div id="posts-panel">
                  {section === "posts" && <MyPosts key={String(profile.id)} />}
                </div>
                <div id="blocked-panel">
                  {section === "blocked" && <BlockedUsers key={String(profile.id)} />}
                </div>
                <div id="personal-panel" hidden={section !== "personal"}>
                  <ProfileEditor profile={profile} onSaved={setProfile} />
                </div>
                <div id="security-panel" hidden={section !== "security"}>
                  {section === "security" && <AccountSecurity hasPassword={profile.has_password} />}
                </div>
                <div id="exports-panel" hidden={section !== "exports"}>
                  {section === "exports" && <DataExports />}
                </div>
              </>
            )}
          </div>
        </div>
      </div>
      <footer className={styles.footer}>
        <span>© {new Date().getFullYear()} CineBox</span>
        <span>A little more you. A lot more cinema.</span>
      </footer>
    </main>
  );
}
