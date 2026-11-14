import { watchlistsChanged } from "./watchlist-events";
import { cookieFetch, getSession } from "@/lib/auth-session";

export interface PublicProfile {
  created_at?: string;
  id: string | number;
  username: string;
  display_name: string;
  avatar: string | null;
  bio: string;
  timezone: string;
  followers_count: number;
  following_count: number;
}

export interface UserProfile extends PublicProfile {
  readonly has_password: boolean;
  email: string;
  first_name: string;
  last_name: string;
  is_private: boolean;
  is_verified: boolean;
  language: string;
  created_at: string;
}

export class ProfileError extends Error {
  constructor(
    public status: number,
    message: string,
    public fields: Record<string, string> = {},
  ) {
    super(message);
  }
}

export async function authenticatedRequest<T>(
  path: string,
  options: {
    method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
    body?: FormData;
    json?: Record<string, unknown>;
    optionalAuth?: boolean;
  } = {},
): Promise<T | null> {
  const response = await cookieFetch(path, {
    method: options.method ?? "GET",
    body: options.json ? JSON.stringify(options.json) : options.body,
    headers: {
      Accept: "application/json",
      ...(options.json ? { "Content-Type": "application/json" } : {}),
    },
  }).finally(() => {
    if (path.startsWith("social/") && options.method && options.method !== "GET")
      watchlistsChanged();
  });
  if (response.status === 204) return null;
  const payload = await response.json().catch(() => null);
  if (!response.ok || payload?.success === false) {
    const errors = payload?.errors ?? payload?.data ?? payload;
    const fields: Record<string, string> = {};
    if (typeof errors?.error === "string") fields.form = errors.error;
    if (errors && typeof errors === "object") {
      for (const [key, value] of Object.entries(errors)) {
        if (Array.isArray(value)) fields[key] = value.join(" ");
      }
    }
    throw new ProfileError(
      response.status,
      response.status === 404
        ? "This profile couldn’t be found."
        : response.status === 401
          ? "Please sign in to continue."
          : Object.keys(fields).length
            ? "Please check the highlighted fields."
            : "We couldn’t load or save this profile. Please try again.",
      fields,
    );
  }
  // Django's renderer moves list pagination into meta and leaves data as an array.
  if (Array.isArray(payload?.data) && payload?.meta?.pagination) {
    return { ...payload.meta.pagination, results: payload.data } as T;
  }
  return (payload?.data ?? payload) as T;
}

export function avatarUrl(value: string | null) {
  if (!value) return undefined;
  try {
    const url = new URL(value, "http://localhost:8000");
    if (!["http:", "https:"].includes(url.protocol)) return undefined;
    if (url.pathname.startsWith("/avatars/")) return `${url.pathname}${url.search}`;
    if (["localhost", "127.0.0.1"].includes(url.hostname)) return `/backend${url.pathname}`;
    return url.href;
  } catch {
    return undefined;
  }
}

export const usersApi = {
  uploadAvatar: (file: File) => {
    const body = new FormData();
    body.append("file", file);
    return authenticatedRequest<{ avatar: string }>("users/me/avatar/", { method: "POST", body });
  },
  removeAvatar: () => authenticatedRequest("users/me/avatar/", { method: "DELETE" }),
  me: async () => (await getSession()) as UserProfile | null,
  public: (username: string) =>
    authenticatedRequest<PublicProfile>(`users/${encodeURIComponent(username)}`),
  update: (body: FormData) =>
    authenticatedRequest<{ message: string }>("users/me", { method: "PATCH", body }),
};

// Streaming callers need the raw body rather than JSON parsing.
export async function authenticatedStream(
  path: string,
  json: Record<string, unknown>,
  signal: AbortSignal,
) {
  return cookieFetch(path, {
    method: "POST",
    signal,
    body: JSON.stringify(json),
    headers: { "Content-Type": "application/json", Accept: "text/event-stream, application/json" },
  });
}
