// Allow self-signed certificates in local development
    if (process.env.NODE_ENV !== "production") {
      process.env.NODE_TLS_REJECT_UNAUTHORIZED = "0"
    }

    const BACKEND_ORIGIN = process.env.BACKEND_ORIGIN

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
          responseHeaders.append("set-cookie", cookie)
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
        if (responseHeaders.get("content-type")?.includes("text/event-stream")) {
          responseHeaders.set("cache-control", "no-cache, no-transform")
          responseHeaders.set("x-accel-buffering", "no")
        }

        return new Response(response.body, {
          status: response.status,
          headers: responseHeaders,
        })
      } catch (error: unknown) {
        console.error("Proxy Error:", error)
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