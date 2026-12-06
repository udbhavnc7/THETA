/** @type {import('next').NextConfig} */
const isExport = process.env.NEXT_EXPORT === "1"

const nextConfig = {
  reactStrictMode: true,
  // Two deployment modes:
  //  * default        → normal Next.js server build (`next start`), used by
  //                     the theta-web Render service.
  //  * NEXT_EXPORT=1  → static export copied to backend/static and served by
  //                     FastAPI on theta-api.
  ...(isExport ? { output: "export", trailingSlash: true } : {}),
  images: {
    unoptimized: true,
    domains: ["www.sec.gov"],
  },
}

export default nextConfig
