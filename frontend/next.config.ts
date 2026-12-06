import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  turbopack: { root: __dirname },
  // A self-contained server for the Docker image (frontend/Dockerfile). Vercel ignores it.
  output: "standalone",
};

export default nextConfig;
