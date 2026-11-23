import type { NextConfig } from "next";

const API_ORIGIN = process.env.AURORA_API_ORIGIN ?? "http://127.0.0.1:8000";

const config: NextConfig = {
  reactStrictMode: true,
  // gzip makes the rewrite proxy buffer text/event-stream until the upstream ends; SSE must flow unbuffered.
  compress: false,
  // Same-origin proxy so the httpOnly auth cookie works without CORS in dev.
  async rewrites() {
    return [{ source: "/api/v1/:path*", destination: `${API_ORIGIN}/api/v1/:path*` }];
  },
};

export default config;
