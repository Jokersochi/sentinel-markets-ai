import type { Metadata } from 'next'
import Link from 'next/link'
import './globals.css'

export const metadata: Metadata = {
  title: 'Sentinel Markets AI',
  description: 'Личный paper-only кабинет рыночной аналитики',
}

export default function RootLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    <html lang="ru">
      <body style={{
        margin: 0,
        background: '#0f172a',
        color: '#e2e8f0',
        minHeight: '100vh',
      }}>
        <header style={{
          padding: '1rem 2rem',
          borderBottom: '1px solid #334155',
          display: 'flex',
          justifyContent: 'space-between',
          alignItems: 'center',
        }}>
          <Link href="/" style={{ fontSize: '1.25rem', fontWeight: 'bold', color: '#e2e8f0', textDecoration: 'none' }}>
            Sentinel Markets AI
          </Link>
          <nav style={{ display: 'flex', gap: '1.5rem' }}>
            <Link href="/dashboard" style={{ color: '#94a3b8', textDecoration: 'none' }}>Dashboard</Link>
            <Link href="/portfolio" style={{ color: '#94a3b8', textDecoration: 'none' }}>Portfolio</Link>
            <Link href="/alerts" style={{ color: '#94a3b8', textDecoration: 'none' }}>Alerts</Link>
            <Link href="/subscription" style={{ color: '#94a3b8', textDecoration: 'none' }}>Subscription</Link>
          </nav>
        </header>
        {children}
      </body>
    </html>
  )
}
