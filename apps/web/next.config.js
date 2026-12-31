/** @type {import('next').NextConfig} */
const nextConfig = {
  // Keep standalone output for Docker; let Vercel use its native Next.js adapter.
  ...(process.env.VERCEL ? {} : { output: 'standalone' }),
  // No route uses next/image, so do not expose the Image Optimization API.
  images: {
    unoptimized: true,
  },
  turbopack: {
    root: __dirname,
  },
  async rewrites() {
    const apiOrigin = process.env.INTERNAL_API_URL
      || (process.env.NODE_ENV === 'production' ? 'http://nginx' : 'http://127.0.0.1:8000')
    return [
      {
        source: '/api/:path*',
        destination: `${apiOrigin}/api/:path*`,
      },
    ]
  },
}

module.exports = nextConfig
