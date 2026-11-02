'use client'

import { useEffect, useState } from 'react'
import axios from 'axios'
import Link from 'next/link'

interface PriceQuote {
  price: number
  change_24h: number
}

const SYMBOLS = ['BTC', 'ETH', 'SOL', 'AAPL', 'GOOGL'] as const

export default function Dashboard() {
  const [quotes, setQuotes] = useState<Record<string, PriceQuote | null>>({})
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true

    const fetchQuotes = async () => {
      const results: Record<string, PriceQuote | null> = {}
      await Promise.all(SYMBOLS.map(async sym => {
        try {
          const res = await axios.get<PriceQuote>(`/api/v1/price/${sym}`, { timeout: 8000 })
          const quote = res.data
          results[sym] = Number.isFinite(quote.price) && quote.price > 0 &&
            Number.isFinite(quote.change_24h) ? quote : null
        } catch {
          results[sym] = null
        }
      }))
      if (!active) return
      setQuotes(results)
      setLoading(false)
    }

    fetchQuotes()
    const interval = setInterval(fetchQuotes, 30000)
    return () => {
      active = false
      clearInterval(interval)
    }
  }, [])

  return (
    <main style={{ padding: '2rem', fontFamily: 'sans-serif', maxWidth: '1200px', margin: '0 auto' }}>
      <h1>Dashboard</h1>
      <nav style={{ marginBottom: '2rem', display: 'flex', gap: '1rem' }}>
        <Link href="/dashboard" style={{ color: '#3b82f6' }}>Dashboard</Link>
        <Link href="/portfolio" style={{ color: '#3b82f6' }}>Portfolio</Link>
        <Link href="/alerts" style={{ color: '#3b82f6' }}>Alerts</Link>
        <Link href="/subscription" style={{ color: '#3b82f6' }}>Subscription</Link>
      </nav>

      <h2>Market Overview</h2>
      {loading ? (
        <p role="status">Loading market data...</p>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '1rem' }}>
          {SYMBOLS.map(sym => (
            <div key={sym} style={{
              background: '#1e293b',
              padding: '1.5rem',
              borderRadius: '0.5rem',
              border: '1px solid #334155'
            }}>
              <h3 style={{ margin: 0, color: '#94a3b8' }}>{sym}</h3>
              {quotes[sym] ? (
                <>
                  <p style={{ fontSize: '1.5rem', margin: '0.5rem 0' }}>
                    ${quotes[sym]!.price.toFixed(2)}
                  </p>
                  <p style={{
                    color: quotes[sym]!.change_24h >= 0 ? '#22c55e' : '#ef4444',
                    margin: 0
                  }}>
                    {quotes[sym]!.change_24h >= 0 ? '+' : ''}{quotes[sym]!.change_24h.toFixed(2)}%
                  </p>
                </>
              ) : (
                <p role="status" style={{ color: '#fbbf24' }}>Verified data unavailable</p>
              )}
            </div>
          ))}
        </div>
      )}
    </main>
  )
}
