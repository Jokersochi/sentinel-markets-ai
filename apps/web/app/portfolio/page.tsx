'use client'

import { useState } from 'react'
import Link from 'next/link'

export default function Portfolio() {
  const [holdings, setHoldings] = useState([
    { symbol: 'BTC', amount: 0.5, avgPrice: 42000 },
    { symbol: 'ETH', amount: 5, avgPrice: 2200 },
    { symbol: 'SOL', amount: 50, avgPrice: 95 },
  ])

  return (
    <main style={{ padding: '2rem', fontFamily: 'sans-serif', maxWidth: '1200px', margin: '0 auto' }}>
      <h1>Portfolio</h1>
      <nav style={{ marginBottom: '2rem', display: 'flex', gap: '1rem' }}>
        <Link href="/dashboard" style={{ color: '#3b82f6' }}>Dashboard</Link>
        <Link href="/portfolio" style={{ color: '#3b82f6' }}>Portfolio</Link>
        <Link href="/alerts" style={{ color: '#3b82f6' }}>Alerts</Link>
        <Link href="/subscription" style={{ color: '#3b82f6' }}>Subscription</Link>
      </nav>

      <div style={{
        background: '#1e293b',
        borderRadius: '0.5rem',
        border: '1px solid #334155',
        overflow: 'hidden'
      }}>
        <table style={{ width: '100%', borderCollapse: 'collapse' }}>
          <thead>
            <tr style={{ background: '#0f172a', textAlign: 'left' }}>
              <th style={{ padding: '1rem', color: '#94a3b8' }}>Symbol</th>
              <th style={{ padding: '1rem', color: '#94a3b8' }}>Amount</th>
              <th style={{ padding: '1rem', color: '#94a3b8' }}>Avg Price</th>
              <th style={{ padding: '1rem', color: '#94a3b8' }}>Value</th>
              <th style={{ padding: '1rem', color: '#94a3b8' }}>P&L</th>
            </tr>
          </thead>
          <tbody>
            {holdings.map(h => {
              const currentPrice = h.avgPrice * 1.15
              const value = h.amount * currentPrice
              const cost = h.amount * h.avgPrice
              const pnl = value - cost
              const pnlPercent = (pnl / cost) * 100
              return (
                <tr key={h.symbol} style={{ borderTop: '1px solid #334155' }}>
                  <td style={{ padding: '1rem', fontWeight: 'bold' }}>{h.symbol}</td>
                  <td style={{ padding: '1rem' }}>{h.amount}</td>
                  <td style={{ padding: '1rem' }}>${h.avgPrice.toLocaleString()}</td>
                  <td style={{ padding: '1rem' }}>${value.toLocaleString()}</td>
                  <td style={{ padding: '1rem', color: pnl >= 0 ? '#22c55e' : '#ef4444' }}>
                    {pnl >= 0 ? '+' : ''}${pnl.toLocaleString()} ({pnlPercent.toFixed(1)}%)
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>

      <div style={{ marginTop: '2rem', padding: '1.5rem', background: '#1e293b', borderRadius: '0.5rem', border: '1px solid #334155' }}>
        <h2>Add Holding</h2>
        <div style={{ display: 'flex', gap: '1rem', marginTop: '1rem' }}>
          <input placeholder="Symbol" style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }} />
          <input type="number" placeholder="Amount" style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }} />
          <input type="number" placeholder="Avg Price" style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }} />
          <button style={{ padding: '0.5rem 1rem', background: '#3b82f6', color: 'white', border: 'none', borderRadius: '0.25rem', cursor: 'pointer' }}>
            Add
          </button>
        </div>
      </div>
    </main>
  )
}
