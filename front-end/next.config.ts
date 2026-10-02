import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "standalone",
  // Preserve Django API paths, including POST streams, without a 308 hop.
  skipTrailingSlashRedirect: true,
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
