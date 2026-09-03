const BACKEND_ORIGIN = "http://localhost:8000"

export async function POST(request: Request, { params }: { params: Promise<{ path: string[] }> }) {
  const { path } = await params
  const query = new URL(request.url).search
  const backendPath = `/${path.join("/").replace(/^\/+|\/+$/g, "")}/`
  const headers = new Headers(request.headers)
  headers.delete("host")
  headers.delete("content-length")

  const response = await fetch(`${BACKEND_ORIGIN}${backendPath}${query}`, {
    method: "POST",
    headers,
    body: await request.arrayBuffer(),
    cache: "no-store",
  })

  return new Response(response.body, {
    status: response.status,
    headers: response.headers,
  })
}
