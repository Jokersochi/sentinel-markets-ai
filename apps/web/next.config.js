/** @type {import('next').NextConfig} */
const nextConfig = {
  output: 'standalone',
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
