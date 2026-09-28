// Keep browser requests same-origin so Next can proxy them to Django without CORS.
const API_BASE = "/backend/api/v1"

type ApiError = { detail?: string; errors?: unknown; [key: string]: unknown }
type ApiEnvelope<T> = { data?: T; detail?: string; errors?: unknown; [key: string]: unknown }

function formatError(data: ApiError) {
  if (data.detail) return data.detail
  if (data.errors) return typeof data.errors === "string" ? data.errors : JSON.stringify(data.errors)
  return Object.values(data).filter((value) => value !== undefined && value !== null).flat().join(" ") || "Authentication request failed"
}

async function request<T>(path: string, body: Record<string, string>, accessToken?: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { method: "POST", headers: { accept: "application/json", "Content-Type": "application/json", ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) }, body: JSON.stringify(body) })
  const data = (await response.json().catch(() => ({}))) as ApiEnvelope<T> & ApiError
  if (!response.ok) throw new Error(formatError(data))
  return (data.data ?? data) as T
}

export const authApi = {
  login: (username: string, password: string) => request<{ access: string; refresh: string }>("/auth/token", { username, password }),
  register: (username: string, email: string, password: string) => request<void>("/auth/register", { username, email, password }),
  forgotPassword: (email: string) => request<{ reset_token?: string; detail?: string }>("/auth/forgot-password", { email }),
  resetPassword: (reset_token: string, password: string, confirm_password: string) => request<void>("/auth/reset-password", { reset_token, password, confirm_password }),
  logout: (refresh: string, accessToken?: string) => request<void>("/auth/logout", { refresh }, accessToken),
}

export type SocialProvider = "google" | "42"

export function socialLoginUrl(provider: SocialProvider) {
  return `${API_BASE}/auth/social/${provider}/login/`
}

export async function exchangeSocialSession() {
  const csrf = await fetch(`${API_BASE}/auth/social/csrf/`, { credentials: "same-origin", cache: "no-store" })
  if (!csrf.ok) throw new Error("Could not prepare secure sign-in. Please try again.")
  const cookie = document.cookie.split("; ").find((item) => item.startsWith("csrftoken="))
  const csrfToken = cookie?.slice("csrftoken=".length)
  if (!csrfToken) throw new Error("Please allow cookies to finish signing in.")
  const response = await fetch(`${API_BASE}/auth/social/token/`, {
    method: "POST",
    credentials: "same-origin",
    headers: { accept: "application/json", "Content-Type": "application/json", "X-CSRFToken": decodeURIComponent(csrfToken) },
    body: "{}",
    cache: "no-store",
  })
  const result = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error("Your social sign-in session could not be completed. Please try again.")
  const tokens = result.data ?? result
  if (typeof tokens.access !== "string" || !tokens.access || typeof tokens.refresh !== "string" || !tokens.refresh) {
    throw new Error("Sign-in returned an invalid response. Please try again.")
  }
  return tokens as { access: string; refresh: string }
}
