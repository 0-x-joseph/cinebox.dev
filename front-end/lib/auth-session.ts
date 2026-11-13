// JWTs remain in HttpOnly cookies. Only Django's CSRF cookie is read by JavaScript.
export type SessionUser = { id: string | number; username: string; [key: string]: unknown };
let refreshing: Promise<boolean> | null = null;
let csrfLoading: Promise<void> | null = null;
let sessionLoading: Promise<SessionUser | null> | null = null;
let sessionVersion = 0;

export function sessionChanged() {
  sessionVersion += 1;
  sessionLoading = null;
  try {
    localStorage.removeItem("access_token");
    localStorage.removeItem("refresh_token");
    localStorage.setItem("auth-session-event", String(Date.now()));
  } catch {
    /* Cookie authentication does not depend on browser storage access. */
  }
  window.dispatchEvent(new Event("auth-session-changed"));
}

export async function csrfHeaders(): Promise<Record<string, string>> {
  const read = () =>
    document.cookie
      .split("; ")
      .find((value) => value.startsWith("csrftoken="))
      ?.slice(10);
  if (!read()) {
    csrfLoading ??= fetch("/backend/api/v1/auth/account-confirm-email/", {
      credentials: "same-origin",
      cache: "no-store",
    })
      .then((response) => {
        if (!response.ok && !read())
          throw new Error("Could not prepare your request. Please try again.");
      })
      .finally(() => {
        csrfLoading = null;
      });
    await csrfLoading;
  }
  const token = read();
  if (!token) throw new Error("Please allow cookies to continue.");
  return { "X-CSRFToken": decodeURIComponent(token) };
}

export async function cookieFetch(
  path: string,
  init: RequestInit = {},
  retry = true,
  sessionProbe = false,
): Promise<Response> {
  const send = async () => {
    const headers = new Headers(init.headers);
    if (!["GET", "HEAD", "OPTIONS"].includes(init.method ?? "GET")) {
      for (const [name, value] of Object.entries(await csrfHeaders())) headers.set(name, value);
    }
    if (sessionProbe) headers.set("X-Cinebox-Session-Probe", "1");
    const response = await fetch(`/backend/api/v1/${path.replace(/^\//, "")}`, {
      ...init,
      headers,
      credentials: "same-origin",
      cache: "no-store",
    });
    // Optional probes have an empty successful transport response when signed out.
    // Preserve the internal unauthorized result so refresh/guest handling stays explicit.
    if (
      sessionProbe &&
      response.status === 204 &&
      response.headers.get("X-Cinebox-Session-State") === "guest"
    ) {
      return Response.json({ detail: "No active session." }, { status: 401 });
    }
    return response;
  };
  let response = await send();
  if (response.status === 401 && retry) {
    await response.arrayBuffer();
    refreshing ??= cookieFetch("auth/token/refresh/", { method: "POST" }, false, true)
      .then((response) => {
        if (!response.ok && response.status !== 400 && response.status !== 401)
          throw new Error("We could not reconnect. Please try again.");
        return response.ok;
      })
      .finally(() => {
        refreshing = null;
      });
    if (await refreshing) response = await send();
    else
      response = new Response(
        JSON.stringify({ detail: "Your session expired. Please sign in again." }),
        { status: 401, headers: { "Content-Type": "application/json" } },
      );
  }
  return response;
}

export function getSession(): Promise<SessionUser | null> {
  if (sessionLoading) return sessionLoading;
  const version = sessionVersion;
  const pending = cookieFetch("users/me/", {}, true, true)
    .then(async (response) => {
      if (response.status === 401) return null;
      if (!response.ok) throw new Error("We could not check your session. Please try again.");
      const payload = await response.json();
      const user = payload.data ?? payload;
      if (!user?.id) throw new Error("Invalid session response.");
      return user as SessionUser;
    })
    .then(
      (user) => (version === sessionVersion ? user : getSession()),
      (error) => {
        if (version !== sessionVersion) return getSession();
        throw error;
      },
    )
    .finally(() => {
      if (sessionLoading === pending) sessionLoading = null;
    });
  sessionLoading = pending;
  return sessionLoading;
}
