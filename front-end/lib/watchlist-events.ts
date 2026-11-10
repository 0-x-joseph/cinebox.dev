// Shared by API mutations and mounted watchlist views. Never persist private previews.
export const WATCHLIST_CHANGED = "watchlists-changed";
export const watchlistRefreshEvents = [
  WATCHLIST_CHANGED,
  "auth-session-changed",
  "storage",
  "focus",
] as const;
export function watchlistsChanged() {
  if (typeof window !== "undefined") window.dispatchEvent(new Event(WATCHLIST_CHANGED));
}
