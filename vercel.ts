// The pages, on Vercel. API_URL is the Railway server, set in this project's environment. Voices are only kept there.
const API = (process.env.API_URL ?? '').replace(/\/+$/, '')
if (!/^https:\/\/[\w.-]+$/.test(API)) throw new Error('Set API_URL to the server\'s address, such as https://example.up.railway.app')

const noindex = { key: 'X-Robots-Tag', value: 'noindex' }
const safe = [
  { key: 'Referrer-Policy', value: 'no-referrer' },
  { key: 'X-Content-Type-Options', value: 'nosniff' },
  { key: 'Permissions-Policy', value: 'microphone=(self)' },
]

export const config = {
  framework: null,
  installCommand: 'npm ci --prefix web',
  buildCommand: 'npm run build --prefix web',
  outputDirectory: 'web/dist',
  cleanUrls: true,
  trailingSlash: false,
  rewrites: [
    { source: '/api/:path*', destination: `${API}/api/:path*` },
    { source: '/app/:path*', destination: '/app' },
    { source: '/test/p/:token', destination: '/test' },
    { source: '/test/api/:path*', destination: `${API}/test/api/:path*` },
    { source: '/test/op/:path*', destination: `${API}/test/op/:path*` },
  ],
  headers: [
    { source: '/((?!test(?:/|$)).*)', headers: [...safe,
      { key: 'Content-Security-Policy', value: "default-src 'self'; img-src 'self' data:; media-src blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'" }] },
    { source: '/test/p/:token', headers: [...safe, noindex,
      { key: 'Content-Security-Policy', value: "default-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; media-src 'self' blob:; frame-ancestors 'none'" }] },
    { source: '/app', headers: [noindex] },
    { source: '/app/:path*', headers: [noindex] },
    { source: '/assets/:path*', headers: [{ key: 'Cache-Control', value: 'public, max-age=31536000, immutable' }] },
  ],
}
