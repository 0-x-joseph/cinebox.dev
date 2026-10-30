const TMDB_IMAGE_ORIGIN = "https://image.tmdb.org/t/p";
const ALLOWED_SIZES = new Set(["w300", "w500", "w780", "w1280", "original"]);

type ImageRouteContext = { params: Promise<{ path: string[] }> };

export async function GET(_request: Request, { params }: ImageRouteContext) {
  const { path } = await params;
  const [size, ...fileParts] = path;
  const filePath = fileParts.join("/");

  if (!ALLOWED_SIZES.has(size) || !/^[a-zA-Z0-9/_-]+\.(?:jpg|jpeg|png|webp)$/.test(filePath)) {
    return new Response("Invalid image path.", { status: 400 });
  }

  const upstream = await fetch(TMDB_IMAGE_ORIGIN + "/" + size + "/" + filePath, {
    cache: "force-cache",
  });

  if (!upstream.ok || !upstream.body) {
    return new Response("Image unavailable.", { status: upstream.status || 502 });
  }

  return new Response(upstream.body, {
    status: 200,
    headers: {
      "Content-Type": upstream.headers.get("content-type") || "image/jpeg",
      "Cache-Control": "public, max-age=604800, stale-while-revalidate=86400",
    },
  });
}
