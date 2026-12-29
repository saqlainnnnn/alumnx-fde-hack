import type { NextConfig } from "next";

const LOCAL_BACKEND = "http://127.0.0.1:8100";

if (process.env.VERCEL && !process.env.BACKEND_URL) {
  throw new Error("Set BACKEND_URL in the Vercel project settings.");
}

const backendUrl = process.env.BACKEND_URL ?? LOCAL_BACKEND;

const nextConfig: NextConfig = {
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
  // The browser only talks to this site, so the sign-in cookie stays first-party.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backendUrl}/api/:path*` }];
  },
};

export default nextConfig;
