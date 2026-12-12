/** @type {import('next').NextConfig} */
const API = process.env.CIT_API_URL || "http://127.0.0.1:8000";
// Read-only static snapshot for GitHub Pages: `npm run build:snapshot` (see scripts/export_snapshot.py).
const SNAPSHOT = process.env.NEXT_PUBLIC_CIT_SNAPSHOT === "1";
const BASE = process.env.NEXT_PUBLIC_CIT_BASE_PATH || "";

const nextConfig = SNAPSHOT
  ? { reactStrictMode: true, output: "export", distDir: ".next-snapshot", basePath: BASE, trailingSlash: true, images: { unoptimized: true } }
  : {
      reactStrictMode: true,
      async rewrites() {
        return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
      },
    };

export default nextConfig;
