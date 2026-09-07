const BACKEND_ORIGIN = "http://localhost:8000"

type RouteContext = { params: Promise<{ path: string[] }> }

async function proxy(request: Request, { params }: RouteContext) {
  const { path } = await params
  const query = new URL(request.url).search
  const backendPath = `/${path.join("/").replace(/^\/+|\/+$/g, "")}/`
  const headers = new Headers(request.headers)
  headers.delete("host")
  headers.delete("content-length")

  const response = await fetch(`${BACKEND_ORIGIN}${backendPath}${query}`, {
    method: request.method,
    headers,
    body: request.method === "GET" || request.method === "HEAD" ? undefined : await request.arrayBuffer(),
    cache: "no-store",
  })

  return new Response(response.body, {
    status: response.status,
    headers: response.headers,
  })
}

export function GET(request: Request, context: RouteContext) {
  return proxy(request, context)
}

export function POST(request: Request, context: RouteContext) {
  return proxy(request, context)
}
