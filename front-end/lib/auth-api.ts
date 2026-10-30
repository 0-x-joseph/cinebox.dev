import { cookieFetch, type SessionUser } from "@/lib/auth-session";

// Keep browser requests same-origin so Next can proxy them to Django without CORS.
const API_BASE = "/backend/api/v1";

type ApiError = { detail?: string; errors?: unknown; [key: string]: unknown };
type ApiEnvelope<T> = { data?: T; detail?: string; errors?: unknown; [key: string]: unknown };

function errorText(value: unknown): string {
  if (typeof value === "string") return value;
  if (Array.isArray(value)) return value.map(errorText).filter(Boolean).join(" ");
  if (value && typeof value === "object")
    return Object.values(value).map(errorText).filter(Boolean).join(" ");
  return "";
}

export class AuthApiError extends Error {
  readonly status: number;
  readonly fieldErrors: Record<string, string>;

  constructor(data: ApiError, status = 400) {
    super(
      errorText(data.errors) ||
        errorText(data.detail) ||
        errorText(data.message) ||
        "Authentication request failed. Please try again.",
    );
    this.name = "AuthApiError";
    this.status = status;
    const errors =
      data.errors ??
      Object.fromEntries(
        Object.entries(data).filter(
          ([key]) => !["success", "status_code", "message", "data", "meta", "code"].includes(key),
        ),
      );
    this.fieldErrors =
      errors && typeof errors === "object" && !Array.isArray(errors)
        ? Object.fromEntries(Object.entries(errors).map(([key, value]) => [key, errorText(value)]))
        : {};
  }
}

async function request<T>(path: string, body: Record<string, unknown>, retry = false): Promise<T> {
  const response = await cookieFetch(
    path,
    {
      method: "POST",
      headers: { accept: "application/json", "Content-Type": "application/json" },
      body: JSON.stringify(body),
    },
    retry,
  );
  const raw: unknown = await response.json().catch(() => null);
  if (!raw || typeof raw !== "object" || Array.isArray(raw))
    throw new AuthApiError(
      { detail: "We could not complete your request. Please try again." },
      response.ok ? 502 : response.status,
    );
  const data = raw as ApiEnvelope<T> & ApiError;
  if (!response.ok) throw new AuthApiError(data, response.status);
  return (data.data ?? data) as T;
}

export const authApi = {
  changePassword: (old_password: string, new_password1: string, new_password2: string) =>
    request<void>("auth/password/change/", { old_password, new_password1, new_password2 }, true),
  login: (username: string, password: string) =>
    request<LoginResult>("/auth/token/", { username, password }),
  beginPasskey: (username: string) =>
    request<PublicKeyCredentialRequestOptionsJSON & { session_id: string }>(
      "/auth/passkeys/login/begin/",
      { username },
    ),
  completePasskey: (session_id: string, credential: PublicKeyCredentialJSON) =>
    request<LoginResult>("/auth/passkeys/login/complete/", { session_id, credential }),
  verifyMfa: (ephemeral_token: string, code: string) =>
    request<LoginResult>("/auth/mfa/verify/", { ephemeral_token, code }),
  register: (username: string, email: string, password1: string, password2: string) =>
    request<void>("/auth/register/", { username, email, password1, password2 }),
  resendEmail: (email: string) =>
    request<{ detail?: string }>("/auth/register/resend-email/", { email }),
  verifyEmail: (key: string) =>
    request<{ detail?: string }>("/auth/register/verify-email/", { key }),
  forgotPassword: (email: string) =>
    request<{ detail?: string }>("/auth/password/reset/", { email }),
  resetPassword: (uid: string, token: string, new_password1: string, new_password2: string) =>
    request<void>("/auth/password/reset/confirm/", { uid, token, new_password1, new_password2 }),
  logout: () => request<void>("/auth/logout/", {}, true),
};

export type SocialProvider = "google" | "42";

export function socialLoginUrl(provider: SocialProvider) {
  return `${API_BASE}/auth/social/${provider}/login/`;
}

export type LoginResult = {
  user?: Partial<SessionUser> & { pk?: string | number };
  mfa_required?: boolean;
  ephemeral_token?: string;
};

export async function exchangeSocialSession() {
  return request<LoginResult>("/auth/session/", {});
}
