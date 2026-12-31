'use client'

import Link from 'next/link'
import { usePathname } from 'next/navigation'

const NAV_ITEMS = [
  { href: '/dashboard', label: 'Обзор' },
  { href: '/portfolio', label: 'Портфель' },
  { href: '/alerts', label: 'Алерты' },
  { href: '/subscription', label: 'Подписка' },
] as const

export default function SiteNav() {
  const pathname = usePathname()

  return (
    <nav aria-label="Основная навигация" className="site-nav">
      {NAV_ITEMS.map(({ href, label }) => {
        const isActive = pathname === href
        return (
          <Link key={href} href={href} aria-current={isActive ? 'page' : undefined}>
            {label}
          </Link>
        )
      })}
    </nav>
  )
}
