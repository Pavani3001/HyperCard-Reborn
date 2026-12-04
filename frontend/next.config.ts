import type { NextConfig } from "next";

// On Vercel the API is a service on the same domain (routed by the root vercel.json), so the browser calls
// same-origin `/api/...`. An explicit NEXT_PUBLIC_API_URL still wins. Outside Vercel nothing changes.
const onVercel = Boolean(process.env.VERCEL);

const nextConfig: NextConfig = {
  reactStrictMode: true,
  // `standalone` is for the Docker image; Vercel produces its own output.
  ...(onVercel ? {} : { output: "standalone" as const }),
  ...(onVercel && process.env.NEXT_PUBLIC_API_URL === undefined ? { env: { NEXT_PUBLIC_API_URL: "" } } : {}),
};

export default nextConfig;
