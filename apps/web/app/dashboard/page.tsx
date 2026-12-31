'use client'

import { useCallback, useEffect, useRef, useState } from 'react'
import { apiFetch } from '../../lib/api-client'

interface PriceQuote {
  symbol: string
  price: number
  change_percent_24h: number | null
  source?: string
}

const SYMBOLS = ['BTC', 'ETH', 'SOL'] as const
type SupportedSymbol = (typeof SYMBOLS)[number]

export default function Dashboard() {
  const [quotes, setQuotes] = useState<Partial<Record<SupportedSymbol, PriceQuote | null>>>({})
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const inFlightRef = useRef(false)
  const abortRef = useRef<AbortController | null>(null)

  const fetchQuotes = useCallback(async () => {
    if (inFlightRef.current) return
    inFlightRef.current = true
    const controller = new AbortController()
    abortRef.current = controller

    try {
      const settled = await Promise.allSettled(
        SYMBOLS.map((sym) => apiFetch<PriceQuote>(`/api/v1/price/${sym}`, { signal: controller.signal })),
      )
      if (controller.signal.aborted) return

      const next: Partial<Record<SupportedSymbol, PriceQuote | null>> = {}
      let failedCount = 0
      SYMBOLS.forEach((sym, index) => {
        const result = settled[index]
        if (result && result.status === 'fulfilled') {
          next[sym] = result.value
        } else {
          next[sym] = null
          failedCount += 1
        }
      })

      setQuotes(next)
      if (failedCount === SYMBOLS.length) {
        setError('Не удалось получить рыночные котировки от сервера.')
      } else if (failedCount > 0) {
        setError(`Часть котировок временно недоступна (${failedCount} из ${SYMBOLS.length}).`)
      } else {
        setError(null)
      }
    } finally {
      if (!controller.signal.aborted && abortRef.current === controller) {
        setLoading(false)
      }
      if (abortRef.current === controller) {
        inFlightRef.current = false
        abortRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    void fetchQuotes()
    const interval = window.setInterval(() => void fetchQuotes(), 30_000)
    return () => {
      window.clearInterval(interval)
      const active = abortRef.current
      abortRef.current = null
      inFlightRef.current = false
      active?.abort()
    }
  }, [fetchQuotes])

  return (
    <div style={{ padding: '2rem', maxWidth: '1200px', margin: '0 auto' }}>
      <h1 style={{ marginBottom: '0.5rem' }}>Обзор рынка</h1>
      <p style={{ color: '#94a3b8', marginBottom: '1.5rem' }}>
        Поддерживаемые активы (BTC, ETH, SOL). Автообновление каждые 30 секунд.
      </p>

      {error && (
        <div
          role="alert"
          style={{
            marginBottom: '1.5rem',
            padding: '1rem',
            borderRadius: '0.5rem',
            border: '1px solid #8a5b14',
            background: '#39280e',
            color: '#fde7b0',
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            gap: '1rem',
            flexWrap: 'wrap',
          }}
        >
          <span>{error}</span>
          <button type="button" onClick={() => void fetchQuotes()}>
            Повторить
          </button>
        </div>
      )}

      {loading ? (
        <p role="status" aria-live="polite">Загрузка рыночных данных…</p>
      ) : (
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fill, minmax(250px, 1fr))', gap: '1rem' }}>
          {SYMBOLS.map((sym) => {
            const quote = quotes[sym]
            const change = quote?.change_percent_24h
            return (
              <article
                key={sym}
                style={{
                  background: '#1e293b',
                  padding: '1.5rem',
                  borderRadius: '0.5rem',
                  border: '1px solid #334155',
                }}
              >
                <h2 style={{ fontSize: '1rem', marginBottom: '0.5rem', color: '#94a3b8' }}>{sym}</h2>
                {quote ? (
                  <>
                    <p style={{ fontSize: '1.5rem', fontWeight: 700, marginBottom: '0.25rem' }}>
                      ${Number.isFinite(quote.price) ? quote.price.toFixed(2) : '—'}
                    </p>
                    <p
                      style={{
                        color: change === null || change === undefined ? '#94a3b8' : change >= 0 ? '#4ade80' : '#f87171',
                      }}
                    >
                      {change === null || change === undefined || !Number.isFinite(change)
                        ? 'Нет данных за 24ч'
                        : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`}
                    </p>
                  </>
                ) : (
                  <p style={{ color: '#94a3b8' }}>Недоступно</p>
                )}
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
