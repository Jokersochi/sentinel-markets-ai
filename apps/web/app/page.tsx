'use client'

import { useEffect, useState } from 'react'
import axios from 'axios'
import Link from 'next/link'

interface PriceQuote {
  symbol: string
  price: number
  change_24h: number
}

export default function Home() {
  const [price, setPrice] = useState<PriceQuote | null>(null)
  const [symbol, setSymbol] = useState('BTC')

  useEffect(() => {
    axios.get<PriceQuote>(`/api/v1/price/${symbol}`)
      .then(res => setPrice(res.data))
      .catch(() => setPrice(null))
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
      {price ? (
        <div>
          <h2>{price.symbol}</h2>
          <p>Price: ${price.price?.toFixed(2)}</p>
          <p>24h Change: {price.change_24h?.toFixed(2)}%</p>
        </div>
      ) : (
        <p>Loading...</p>
      )}
    </main>
  )
}
