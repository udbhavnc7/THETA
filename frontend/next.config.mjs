/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Static export: the built site is served by the FastAPI backend
  // (backend/static) on Render, so the whole app lives on one URL.
  output: "export",
  trailingSlash: true,
  images: {
    unoptimized: true,
    domains: ["www.sec.gov"],
  },
}

export default nextConfig
