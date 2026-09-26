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
    const fetchQuotes = async () => {
      const results: Record<string, PriceQuote | null> = {}
      for (const sym of SYMBOLS) {
        try {
          const res = await axios.get<PriceQuote>(`/api/v1/price/${sym}`)
          results[sym] = res.data
        } catch {
          results[sym] = null
        }
      }
      setQuotes(results)
      setLoading(false)
    }
    fetchQuotes()
    const interval = setInterval(fetchQuotes, 30000)
    return () => clearInterval(interval)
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
        <p>Loading market data...</p>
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
                    ${quotes[sym].price?.toFixed(2)}
                  </p>
                  <p style={{
                    color: (quotes[sym].change_24h ?? 0) >= 0 ? '#22c55e' : '#ef4444',
                    margin: 0
                  }}>
                    {(quotes[sym].change_24h ?? 0) >= 0 ? '+' : ''}{quotes[sym].change_24h?.toFixed(2)}%
                  </p>
                </>
              ) : (
                <p style={{ color: '#64748b' }}>Unavailable</p>
              )}
            </div>
          ))}
        </div>
      )}
    </main>
  )
}
