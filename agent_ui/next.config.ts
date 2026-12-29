import type { NextConfig } from "next";

// The Python agent server. The browser only ever talks to this app, which forwards these paths.
const AGENT_SERVER = process.env.AGENT_SERVER_URL ?? "http://127.0.0.1:8001";

const nextConfig: NextConfig = {
  async rewrites() {
    return [
      { source: "/api/:path*", destination: `${AGENT_SERVER}/:path*` }, // browser calls /api/... ; Python sees it without /api
      // Leash redirects the browser here, so it keeps its own path (RETURN_URL and the P9 cookie use it).
      { source: "/callback", destination: `${AGENT_SERVER}/callback` },
    ];
  },
  cacheComponents: true,
  partialPrefetching: true,
  reactCompiler: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
