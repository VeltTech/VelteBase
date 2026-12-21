import type { NextConfig } from "next";

// The console is exported as static files and served by the Python process
// (velte/web.py), so there is no Node server at runtime. Cache Components and
// Partial Prefetching need a server and stay off.
const nextConfig: NextConfig = {
  output: "export",
  reactCompiler: true,
  images: { unoptimized: true },
  turbopack: {
    root: process.cwd(),
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
