'use client'

import { useEffect, useState } from 'react'
import axios from 'axios'
import Link from 'next/link'

interface PriceQuote {
  symbol: string
  price: number
  change_24h: number
}

type QuoteStatus = 'loading' | 'ready' | 'unavailable'

export default function Home() {
  const [price, setPrice] = useState<PriceQuote | null>(null)
  const [status, setStatus] = useState<QuoteStatus>('loading')
  const [symbol, setSymbol] = useState('BTC')

  useEffect(() => {
    let active = true
    setPrice(null)
    setStatus('loading')

    axios.get<PriceQuote>(`/api/v1/price/${symbol}`, { timeout: 8000 })
      .then(({ data }) => {
        if (!active) return

        if (data.symbol === symbol && Number.isFinite(data.price) &&
            data.price > 0 && Number.isFinite(data.change_24h)) {
          setPrice(data)
          setStatus('ready')
        } else {
          setPrice(null)
          setStatus('unavailable')
        }
      })
      .catch(() => {
        if (!active) return
        setPrice(null)
        setStatus('unavailable')
      })

    return () => {
      active = false
    }
  }, [symbol])

  return (
    <main style={{ padding: '2rem', fontFamily: 'sans-serif' }}>
      <h1>Sentinel Markets AI</h1>
      <nav style={{ marginBottom: '2rem' }}>
        <Link href="/subscription" style={{ marginRight: '1rem', color: '#3b82f6' }}>
          Subscription
        </Link>
      </nav>
      <div style={{ marginBottom: '1rem' }}>
        <button onClick={() => setSymbol('BTC')}>BTC</button>
        <button onClick={() => setSymbol('ETH')}>ETH</button>
        <button onClick={() => setSymbol('SOL')}>SOL</button>
      </div>
      {status === 'loading' ? (
        <p role="status">Loading market data...</p>
      ) : status === 'unavailable' ? (
        <div role="alert" style={{ color: '#fbbf24' }}>
          <p>Verified price data for {symbol} is currently unavailable.</p>
          <p>No price is displayed until the API returns a valid quote.</p>
        </div>
      ) : price ? (
        <div>
          <h2>{price.symbol}</h2>
          <p>Price: ${price.price.toFixed(2)}</p>
          <p>24h Change: {price.change_24h.toFixed(2)}%</p>
        </div>
      ) : null}
    </main>
  )
}
