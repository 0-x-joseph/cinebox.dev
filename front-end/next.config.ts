import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // Preserve Django API paths, including POST streams, without a 308 hop.
  skipTrailingSlashRedirect: true,
  async rewrites() {
    const origin = (process.env.BACKEND_WS_ORIGIN || process.env.BACKEND_ORIGIN)?.replace(
      /\/$/,
      "",
    );
    const assets = process.env.BACKEND_ORIGIN?.replace(/\/$/, "");
    return [
      ...(origin ? [{ source: "/ws/:path*", destination: `${origin}/ws/:path*/` }] : []),
      ...(assets
        ? ["avatars", "static"].map((prefix) => ({
            source: `/${prefix}/:path*`,
            destination: `${assets}/${prefix}/:path*`,
          }))
        : []),
    ];
  },
  images: {
    remotePatterns: [
      {
        protocol: "https",
        hostname: "image.tmdb.org",
        pathname: "/t/p/**",
      },
      {
        protocol: "https",
        hostname: "cdn.slate.fr",
        pathname: "/uploads/store/**",
      },
    ],
  },
};

export default nextConfig;
