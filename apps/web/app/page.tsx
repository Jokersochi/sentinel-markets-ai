'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch } from '../lib/api-client'

interface PriceQuote {
  symbol: string
  price: number
  change_percent_24h: number | null
  source?: string
}

const SYMBOLS = ['BTC', 'ETH', 'SOL'] as const
type SupportedSymbol = (typeof SYMBOLS)[number]

export default function Home() {
  const [symbol, setSymbol] = useState<SupportedSymbol>('BTC')
  const [price, setPrice] = useState<PriceQuote | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const abortRef = useRef<AbortController | null>(null)

  const loadQuote = useCallback(async (target: SupportedSymbol) => {
    abortRef.current?.abort()
    const controller = new AbortController()
    abortRef.current = controller
    setLoading(true)
    setError(null)
    try {
      const data = await apiFetch<PriceQuote>(`/api/v1/price/${target}`, { signal: controller.signal })
      if (abortRef.current !== controller) return
      setPrice(data)
    } catch (err) {
      if (controller.signal.aborted || abortRef.current !== controller) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      setPrice(null)
      setError(err instanceof Error ? err.message : 'Не удалось загрузить котировку.')
    } finally {
      if (abortRef.current === controller) {
        setLoading(false)
        abortRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    void loadQuote(symbol)
    return () => {
      const active = abortRef.current
      abortRef.current = null
      active?.abort()
    }
  }, [loadQuote, symbol])

  const change = price?.change_percent_24h

  return (
    <div style={{ padding: '2rem', maxWidth: '720px', margin: '0 auto' }}>
      <h1 style={{ marginBottom: '0.5rem' }}>Sentinel Markets AI</h1>
      <p style={{ color: '#94a3b8', marginBottom: '1.5rem' }}>
        Режим PAPER ONLY: реальные заявки отключены. Наблюдаемые котировки криптоактивов.
      </p>

      <div role="group" aria-label="Выбор актива" style={{ display: 'flex', gap: '0.5rem', marginBottom: '1.5rem' }}>
        {SYMBOLS.map((sym) => (
          <button
            key={sym}
            type="button"
            aria-pressed={symbol === sym}
            onClick={() => setSymbol(sym)}
            style={{
              background: symbol === sym ? '#2563eb' : '#1e293b',
              border: '1px solid #334155',
            }}
          >
            {sym}
          </button>
        ))}
      </div>

      {loading ? (
        <p role="status" aria-live="polite" style={{ color: '#cbd5e1' }}>
          Загрузка котировки {symbol}…
        </p>
      ) : error ? (
        <div
          role="alert"
          style={{
            padding: '1rem',
            borderRadius: '0.5rem',
            border: '1px solid #991b1b',
            background: '#451a1a',
            color: '#fecaca',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '1rem',
            flexWrap: 'wrap',
          }}
        >
          <span>Не удалось получить цену {symbol}: {error}</span>
          <button type="button" onClick={() => void loadQuote(symbol)}>
            Повторить
          </button>
        </div>
      ) : price ? (
        <section
          aria-label={`Котировка ${price.symbol}`}
          style={{
            background: '#1e293b',
            padding: '1.5rem',
            borderRadius: '0.5rem',
            border: '1px solid #334155',
          }}
        >
          <h2 style={{ marginBottom: '0.5rem' }}>{price.symbol}</h2>
          <p style={{ fontSize: '2rem', fontWeight: 700, marginBottom: '0.5rem' }}>
            ${Number.isFinite(price.price) ? price.price.toFixed(2) : '—'}
          </p>
          <p style={{ color: change === null || change === undefined ? '#94a3b8' : change >= 0 ? '#4ade80' : '#f87171' }}>
            Изменение за 24ч:{' '}
            {change === null || change === undefined || !Number.isFinite(change)
              ? 'Нет данных'
              : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`}
          </p>
          {price.source && (
            <p style={{ color: '#94a3b8', fontSize: '0.875rem', marginTop: '0.5rem' }}>
              Источник: {price.source}
            </p>
          )}
        </section>
      ) : null}
    </div>
  )
}
