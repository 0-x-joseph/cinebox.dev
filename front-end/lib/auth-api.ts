// Keep browser requests same-origin so Next can proxy them to Django without CORS.
const API_BASE = "/backend/api/v1"

type ApiError = { detail?: string; errors?: unknown; [key: string]: unknown }
type ApiEnvelope<T> = { data?: T; detail?: string; errors?: unknown; [key: string]: unknown }

function errorText(value: unknown): string {
  if (typeof value === "string") return value
  if (Array.isArray(value)) return value.map(errorText).filter(Boolean).join(" ")
  if (value && typeof value === "object") return Object.values(value).map(errorText).filter(Boolean).join(" ")
  return ""
}

export class AuthApiError extends Error {
  readonly status: number
  readonly fieldErrors: Record<string, string>

  constructor(data: ApiError, status = 400) {
    super(errorText(data.errors) || errorText(data.detail) || errorText(data.message) || "Authentication request failed. Please try again.")
    this.name = "AuthApiError"
    this.status = status
    const errors = data.errors ?? Object.fromEntries(Object.entries(data).filter(([key]) => !["success", "status_code", "message", "data", "meta", "code"].includes(key)))
    this.fieldErrors = errors && typeof errors === "object" && !Array.isArray(errors)
      ? Object.fromEntries(Object.entries(errors).map(([key, value]) => [key, errorText(value)]))
      : {}
  }
}

async function request<T>(path: string, body: Record<string, string>, accessToken?: string): Promise<T> {
  const response = await fetch(`${API_BASE}${path}`, { method: "POST", headers: { accept: "application/json", "Content-Type": "application/json", ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}) }, body: JSON.stringify(body) })
  const raw: unknown = await response.json().catch(() => null)
  if (!raw || typeof raw !== "object" || Array.isArray(raw)) throw new AuthApiError({ detail: "We could not complete your request. Please try again." }, response.ok ? 502 : response.status)
  const data = raw as ApiEnvelope<T> & ApiError
  if (!response.ok) throw new AuthApiError(data, response.status)
  return (data.data ?? data) as T
}

export const authApi = {
  login: async (username: string, password: string) => {
    const tokens = await request<{ access: string; refresh: string }>("/auth/token/", { username, password })
    if (!tokens.access || typeof tokens.access !== "string" || !tokens.refresh || typeof tokens.refresh !== "string") {
      throw new Error("Sign-in returned an invalid response. Please try again.")
    }
    return tokens
  },
  register: (username: string, email: string, password1: string, password2: string) => request<void>("/auth/register/", { username, email, password1, password2 }),
  resendEmail: (email: string) => request<{ detail?: string }>("/auth/register/resend-email/", { email }),
  verifyEmail: (key: string) => request<{ detail?: string }>("/auth/register/verify-email/", { key }),
  forgotPassword: (email: string) => request<{ detail?: string }>("/auth/password/reset/", { email }),
  resetPassword: (uid: string, token: string, new_password1: string, new_password2: string) => request<void>("/auth/password/reset/confirm/", { uid, token, new_password1, new_password2 }),
  logout: (refresh: string, accessToken?: string) => request<void>("/auth/logout/", { refresh }, accessToken),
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
