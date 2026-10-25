    const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN?.trim()

    type RouteContext = { params: Promise<{ path?: string[] }> }

    async function proxy(request: Request, { params }: RouteContext) {
      try {
        const { path = [] } = await params
        const query = new URL(request.url).search

        // Clean and normalize path segments
        const joinedPath = Array.isArray(path) ? path.join("/") : ""
        const cleanPath = joinedPath.replace(/^\/+|\/+$/g, "")

        let backendPath = "/"
        if (cleanPath) {
          backendPath = cleanPath.startsWith("api/")
            ? `/${cleanPath}/`
            : `/api/v1/${cleanPath}/`
        }

        const targetUrl = `${BACKEND_ORIGIN}${backendPath}${query}`

        // Copy and clean headers
        const headers = new Headers(request.headers)
        headers.delete("host")
        headers.delete("content-length")
        headers.delete("x-cinebox-session-probe")

        const body =
          request.method === "GET" || request.method === "HEAD"
            ? undefined
            : await request.arrayBuffer()

        const response = await fetch(targetUrl, {
          method: request.method,
          headers,
          body,
          cache: "no-store",
          redirect: cleanPath.startsWith("api/v1/auth/social/") ? "manual" : "follow",
          signal: request.signal,
        })

        const responseHeaders = new Headers(response.headers)

        if (cleanPath.startsWith("api/v1/auth/")) responseHeaders.set("cache-control", "no-store")
        // Preserve separate session/CSRF cookies across the OAuth browser redirects.
        responseHeaders.delete("set-cookie")
        for (const cookie of response.headers.getSetCookie()) {
          // Scope backend cookies to this same-origin proxy, including refresh/logout.
          const proxiedCookie = cookie.replace(/;\s*Path=([^;]*)/i, (_match, path: string) => `; Path=${path === "/" ? "/" : `/backend${path}`}`)
          responseHeaders.append("set-cookie", proxiedCookie)
          // Old releases set sessionid at /. Browsers send both paths, and
          // Django selects the last duplicate (the stale root cookie), losing
          // the OAuth state. Retire legacy paths when starting a fresh flow.
          const startsSocialLogin = /^api\/v1\/auth\/social\/(google|42)\/login$/.test(cleanPath)
          if (startsSocialLogin && /^sessionid=/i.test(cookie) && /;\s*Path=\/api\/v1\/auth\/?(?:;|$)/i.test(cookie)) {
            for (const legacyPath of ["/", "/api/v1/auth/"]) {
              responseHeaders.append("set-cookie", `sessionid=; Path=${legacyPath}; Max-Age=0; HttpOnly; SameSite=Lax`)
            }
          }
        }
        const socialNavigation = /^api\/v1\/auth\/social\/(google|42)\/login(?:\/callback)?$/.test(cleanPath)
        const callback = socialNavigation && cleanPath.endsWith("/callback")
        const location = response.headers.get("location")
        if (socialNavigation && !response.ok && !location) {
          responseHeaders.delete("content-length")
          responseHeaders.delete("content-encoding")
          responseHeaders.delete("transfer-encoding")
          responseHeaders.set("location", "/login?social=error")
          responseHeaders.set("cache-control", "no-store")
          return new Response(null, { status: 303, headers: responseHeaders })
        }
        if (callback && location) {
          // A successful provider callback has established the session. Exchange it
          // on our login page, regardless of the backend's default landing page.
          const destination = new URL(location, targetUrl)
          const incomplete = /\/(signup|email-verification-sent)\/?$/.test(destination.pathname)
          responseHeaders.set("location", incomplete ? "/login?social=incomplete" : "/login?social=callback")
        }
        responseHeaders.delete("content-length")
        responseHeaders.delete("content-encoding")
        responseHeaders.delete("transfer-encoding")
        responseHeaders.delete("connection")
        // Only optional identity/renewal probes may represent signed-out as no content.
        // Protected resources, login failures, permission errors and outages retain their status.
        const optionalSession = request.headers.get("x-cinebox-session-probe") === "1" && (
          (request.method === "GET" && backendPath === "/api/v1/users/me/") ||
          (request.method === "POST" && backendPath === "/api/v1/auth/token/refresh/")
        )
        if (optionalSession && response.status === 401) {
          await response.arrayBuffer()
          responseHeaders.delete("content-type")
          responseHeaders.set("cache-control", "no-store")
          responseHeaders.set("x-cinebox-session-state", "guest")
          return new Response(null, { status: 204, headers: responseHeaders })
        }
        // A missing personal rating is an empty optional value, not a failed page.
        // Keep all other 404s, write failures and authentication errors unchanged.
        if (request.method === "GET" && response.status === 404 &&
          /^\/api\/v1\/preferences\/media\/[^/]+\/my-rate\/$/.test(backendPath)) {
          await response.arrayBuffer()
          responseHeaders.delete("content-type")
          responseHeaders.set("cache-control", "no-store")
          return new Response(null, { status: 204, headers: responseHeaders })
        }
        if (responseHeaders.get("content-type")?.includes("text/event-stream")) {
          responseHeaders.set("cache-control", "no-cache, no-transform")
          responseHeaders.set("x-accel-buffering", "no")
        }

        return new Response(response.body, {
          status: response.status,
          headers: responseHeaders,
        })
      } catch (error: unknown) {
        if (request.signal.aborted) return new Response(null, { status: 499 })
        console.error("Backend proxy request failed:", error instanceof Error ? error.message : "Unknown error")
        return Response.json(
          { error: "Proxy connection failed", details: error instanceof Error ? error.message : "Unknown proxy error" },
          { status: 502 }
        )
      }
    }

    export function GET(request: Request, context: RouteContext) {
      return proxy(request, context)
    }

    export function POST(request: Request, context: RouteContext) {
      return proxy(request, context)
    }

    export function PUT(request: Request, context: RouteContext) {
      return proxy(request, context)
    }

    export function PATCH(request: Request, context: RouteContext) {
      return proxy(request, context)
    }

    export function DELETE(request: Request, context: RouteContext) {
      return proxy(request, context)
    }