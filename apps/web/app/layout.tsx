import type { Metadata } from 'next'
import Link from 'next/link'
import SiteNav from '../components/site-nav'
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
      <body>
        <a href="#main-content" className="skip-link">
          Перейти к содержимому
        </a>
        <header className="site-header">
          <Link href="/" className="site-brand">
            Sentinel Markets AI
          </Link>
          <SiteNav />
        </header>
        <main id="main-content" tabIndex={-1}>
          {children}
        </main>
      </body>
    </html>
  )
}
