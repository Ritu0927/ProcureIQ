import type { NextConfig } from "next";
const config: NextConfig = {
  devIndicators: false,
  // Local intent (25 s) and synopsis (45 s) may run sequentially before fallback.
  experimental: {proxyTimeout: 90_000},
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.PROCUREIQ_API_URL ?? "http://127.0.0.1:8000"}/api/:path*` }];
  },
};
export default config;
