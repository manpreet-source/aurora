import path from "node:path";
import type { NextConfig } from "next";

const API_ORIGIN = process.env.AURORA_API_ORIGIN ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  reactStrictMode: true,
  // The shared API client lives in apps/web/lib/api (no React imports in the files we use), so widen the root.
  turbopack: { root: path.resolve(__dirname, "..") },
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API_ORIGIN}/api/v1/:path*` }];
  },
};

export default config;
