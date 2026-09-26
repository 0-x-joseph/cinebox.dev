export interface PublicProfile {
  id: number
  username: string
  display_name: string
  avatar: string | null
  bio: string
  timezone: string
  followers_count: number
  following_count: number
}

export interface UserProfile extends PublicProfile {
  id: number
  email: string
  first_name: string
  last_name: string
  is_private: boolean
  is_verified: boolean
  language: string
  created_at: string
}

export class ProfileError extends Error {
  constructor(public status: number, message: string, public fields: Record<string, string> = {}) {
    super(message)
  }
}

let refreshing: Promise<string> | null = null

async function refreshAccess() {
  const refresh = localStorage.getItem("refresh_token")
  if (!refresh) throw new ProfileError(401, "Please sign in to continue.")
  const response = await fetch("/backend/api/v1/auth/token/refresh", {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ refresh }),
  })
  const payload = await response.json().catch(() => null)
  const tokens = payload?.data ?? payload
  if (localStorage.getItem("refresh_token") !== refresh) throw new ProfileError(401, "Your session changed. Please sign in again.")
  if (!response.ok || typeof tokens?.access !== "string") {
    if (response.status === 401 || response.status === 400) {
      localStorage.removeItem("access_token")
      localStorage.removeItem("refresh_token")
      throw new ProfileError(401, "Your session expired. Please sign in again.")
    }
    throw new ProfileError(response.status, "We couldn’t reconnect. Please try again.")
  }
  localStorage.setItem("access_token", tokens.access)
  if (typeof tokens.refresh === "string") localStorage.setItem("refresh_token", tokens.refresh)
  return tokens.access as string
}

export async function authenticatedRequest<T>(path: string, options: { method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE"; body?: FormData; json?: Record<string, unknown>; optionalAuth?: boolean } = {}): Promise<T | null> {
  let access = localStorage.getItem("access_token")
  if (!access && !localStorage.getItem("refresh_token") && !options.optionalAuth) throw new ProfileError(401, "Please sign in to continue.")
  const send = () => fetch(`/backend/api/v1/${path}`, {
    method: options.method ?? "GET", body: options.json ? JSON.stringify(options.json) : options.body, cache: "no-store",
    headers: { Accept: "application/json", ...(access ? { Authorization: `Bearer ${access}` } : {}), ...(options.json ? { "Content-Type": "application/json" } : {}) },
  })
  let response = await send()
  if (response.status === 401) {
    refreshing ??= refreshAccess().finally(() => { refreshing = null })
    access = await refreshing
    response = await send()
  }
  if (response.status === 204) return null
  const payload = await response.json().catch(() => null)
  if (!response.ok || payload?.success === false) {
    const errors = payload?.errors ?? payload?.data ?? payload
    const fields: Record<string, string> = {}
    if (typeof errors?.error === "string") fields.form = errors.error
    if (errors && typeof errors === "object") {
      for (const [key, value] of Object.entries(errors)) {
        if (Array.isArray(value)) fields[key] = value.join(" ")
      }
    }
    throw new ProfileError(response.status, response.status === 404 ? "This profile couldn’t be found." : response.status === 401 ? "Your session expired. Please sign in again." : Object.keys(fields).length ? "Please check the highlighted fields." : "We couldn’t load or save this profile. Please try again.", fields)
  }
  // Django's renderer moves list pagination into meta and leaves data as an array.
  if (Array.isArray(payload?.data) && payload?.meta?.pagination) {
    return { ...payload.meta.pagination, results: payload.data } as T
  }
  return (payload?.data ?? payload) as T
}

export function avatarUrl(value: string | null) {
  if (!value) return undefined
  try {
    const url = new URL(value, "http://localhost:8000")
    if (!["http:", "https:"].includes(url.protocol)) return undefined
    if (["localhost", "127.0.0.1"].includes(url.hostname)) return `/backend${url.pathname}`
    return url.href
  } catch { return undefined }
}

export const usersApi = {
  me: () => authenticatedRequest<UserProfile>("users/me"),
  public: (username: string) => authenticatedRequest<PublicProfile>(`users/${encodeURIComponent(username)}`),
  update: (body: FormData) => authenticatedRequest<{ message: string }>("users/me", { method: "PATCH", body }),
}

// Streaming callers need the raw body rather than JSON parsing.
export async function authenticatedStream(path: string, json: Record<string, unknown>, signal: AbortSignal) {
  let access = localStorage.getItem("access_token")
  if (!access && !localStorage.getItem("refresh_token")) throw new ProfileError(401, "Sign in to chat with CineBox AI.")
  // DRF negotiates its JSON renderer before the view returns the SSE stream.
  const send = () => fetch(`/backend/api/v1/${path}`, {
    method: "POST", signal, cache: "no-store", body: JSON.stringify(json),
    headers: { "Content-Type": "application/json", Accept: "text/event-stream, application/json", ...(access ? { Authorization: `Bearer ${access}` } : {}) },
  })
  let response = await send()
  if (response.status === 401) {
    await response.body?.cancel()
    refreshing ??= refreshAccess().finally(() => { refreshing = null })
    access = await refreshing
    signal.throwIfAborted()
    response = await send()
  }
  return response
}
