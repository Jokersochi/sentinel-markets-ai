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
      <body>
        <a href="#main-content" className="skip-link">
          Перейти к содержимому
        </a>
        <header className="site-header">
          <Link href="/" className="site-brand">
            Sentinel Markets AI
          </Link>
          <nav aria-label="Основная навигация" className="site-nav">
            <Link href="/dashboard">Обзор</Link>
            <Link href="/portfolio">Портфель</Link>
            <Link href="/alerts">Алерты</Link>
            <Link href="/subscription">Подписка</Link>
          </nav>
        </header>
        <main id="main-content" tabIndex={-1}>
          {children}
        </main>
      </body>
    </html>
  )
}
