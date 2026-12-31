'use client'

import Link from 'next/link'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  describeFreshness,
  fetchLivePrice,
  fetchMarketBrief,
  isPriceObservationStale,
  LIVE_PRICE_SYMBOLS,
  type LivePriceObservation,
  type LivePriceSymbol,
  type MarketBrief,
} from '../lib/market-api'
import styles from './terminal.module.css'

const formatUtc = (value: string | null): string => {
  if (!value) return 'не указано'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleString('ru-RU', { timeZone: 'UTC' }) + ' UTC'
}

const badgeClass = (tone: 'warning' | 'positive' | 'danger' | 'neutral'): string => {
  if (tone === 'positive') return `${styles.badge} ${styles.badgePositive}`
  if (tone === 'warning') return `${styles.badge} ${styles.badgeWarning}`
  if (tone === 'danger') return `${styles.badge} ${styles.badgeDanger}`
  return `${styles.badge} ${styles.badgeNeutral}`
}

export default function Home() {
  const [symbol, setSymbol] = useState<LivePriceSymbol>('BTC')
  const [price, setPrice] = useState<LivePriceObservation | null>(null)
  const [priceLoading, setPriceLoading] = useState(true)
  const [priceError, setPriceError] = useState<string | null>(null)
  const priceAbortRef = useRef<AbortController | null>(null)

  const [brief, setBrief] = useState<MarketBrief | null>(null)
  const [briefLoading, setBriefLoading] = useState(true)
  const [briefError, setBriefError] = useState<string | null>(null)
  const briefAbortRef = useRef<AbortController | null>(null)

  const loadQuote = useCallback(async (target: LivePriceSymbol) => {
    priceAbortRef.current?.abort()
    const controller = new AbortController()
    priceAbortRef.current = controller
    setPriceLoading(true)
    setPriceError(null)
    try {
      const data = await fetchLivePrice(target, controller.signal)
      if (priceAbortRef.current !== controller) return
      setPrice(data)
    } catch (err) {
      if (controller.signal.aborted || priceAbortRef.current !== controller) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      setPrice(null)
      setPriceError(err instanceof Error ? err.message : 'Не удалось загрузить котировку.')
    } finally {
      if (priceAbortRef.current === controller) {
        setPriceLoading(false)
        priceAbortRef.current = null
      }
    }
  }, [])

  const loadBrief = useCallback(async () => {
    briefAbortRef.current?.abort()
    const controller = new AbortController()
    briefAbortRef.current = controller
    setBriefLoading(true)
    setBriefError(null)
    try {
      const data = await fetchMarketBrief(controller.signal)
      if (briefAbortRef.current !== controller) return
      setBrief(data)
    } catch (err) {
      if (controller.signal.aborted || briefAbortRef.current !== controller) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      setBrief(null)
      setBriefError(err instanceof Error ? err.message : 'Не удалось загрузить рыночный бриф.')
    } finally {
      if (briefAbortRef.current === controller) {
        setBriefLoading(false)
        briefAbortRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    void loadQuote(symbol)
    return () => {
      const active = priceAbortRef.current
      priceAbortRef.current = null
      active?.abort()
    }
  }, [loadQuote, symbol])

  useEffect(() => {
    void loadBrief()
    return () => {
      const active = briefAbortRef.current
      briefAbortRef.current = null
      active?.abort()
    }
  }, [loadBrief])

  const change = price?.changePercent24h
  const stale = price ? isPriceObservationStale(price.staleAfter) : true
  const briefFreshness = brief ? describeFreshness(brief.freshness) : null

  return (
    <div className={`${styles.container} ${styles.narrow}`}>
      <header className={styles.hero}>
        <div className={styles.badgeRow}>
          <span className={badgeClass('positive')}>PAPER ONLY</span>
          <span className={badgeClass('neutral')}>Реальные заявки отключены</span>
        </div>
        <h1>Sentinel Markets AI</h1>
        <p className={styles.subtitle}>
          Наблюдаемые крипто-котировки, рыночный бриф с явным происхождением данных и переход к
          аналитике активов.
        </p>
        <div className={styles.cardFooter}>
          <Link href="/dashboard" className={styles.linkButton}>
            Перейти к полному анализу и списку наблюдения
          </Link>
          <Link href="/portfolio" className={`${styles.linkButton} ${styles.secondaryLink}`}>
            Открыть PAPER-портфель
          </Link>
        </div>
      </header>

      <section className={styles.section} aria-labelledby="home-quote-heading">
        <div className={styles.sectionHeader}>
          <h2 id="home-quote-heading">Наблюдаемая котировка</h2>
          <div role="group" aria-label="Выбор актива" className={styles.chipGroup}>
            {LIVE_PRICE_SYMBOLS.map((sym) => (
              <button
                key={sym}
                type="button"
                className={styles.chipButton}
                aria-pressed={symbol === sym}
                onClick={() => setSymbol(sym)}
              >
                {sym}
              </button>
            ))}
          </div>
        </div>

        {priceLoading ? (
          <p role="status" className={styles.muted}>
            Загрузка котировки {symbol}…
          </p>
        ) : priceError ? (
          <div role="alert" className={styles.alert}>
            <span>
              Не удалось получить цену {symbol}: {priceError}
            </span>
            <button type="button" className={styles.secondaryButton} onClick={() => void loadQuote(symbol)}>
              Повторить
            </button>
          </div>
        ) : price ? (
          <article className={styles.card}>
            <div className={styles.sectionHeader}>
              <h3>{price.symbol}</h3>
              <span className={badgeClass(stale ? 'danger' : 'positive')}>
                {stale ? 'Устарело' : 'Актуально'}
              </span>
            </div>
            <p className={styles.priceValue}>
              ${Number.isFinite(price.price) ? price.price.toFixed(2) : '—'}
            </p>
            <p
              className={
                change === null || change === undefined
                  ? styles.muted
                  : change >= 0
                    ? styles.positive
                    : styles.negative
              }
            >
              Изменение за 24ч:{' '}
              {change === null || change === undefined || !Number.isFinite(change)
                ? 'Нет данных'
                : `${change >= 0 ? '+' : ''}${change.toFixed(2)}%`}
            </p>
            <p className={styles.meta}>
              Источник: {price.source} · Наблюдение: {formatUtc(price.observedAt)}
            </p>
          </article>
        ) : null}
      </section>

      <section className={styles.section} aria-labelledby="home-brief-heading">
        <div className={styles.sectionHeader}>
          <h2 id="home-brief-heading">Дневной рыночный бриф</h2>
          {briefFreshness && (
            <span className={badgeClass(briefFreshness.tone)}>{briefFreshness.label}</span>
          )}
        </div>

        {briefLoading ? (
          <p role="status" className={styles.muted}>
            Загрузка рыночного брифа…
          </p>
        ) : briefError ? (
          <div role="alert" className={styles.alert}>
            <span>{briefError}</span>
            <button type="button" className={styles.secondaryButton} onClick={() => void loadBrief()}>
              Повторить
            </button>
          </div>
        ) : brief ? (
          <article className={styles.card}>
            <p>{brief.summary}</p>
            <div className={styles.compactGrid}>
              <div className={styles.macroCard}>
                <span className={styles.muted}>DXY</span>
                <strong className={styles.macroValue}>{brief.macro.dxy.toFixed(2)}</strong>
              </div>
              <div className={styles.macroCard}>
                <span className={styles.muted}>US 10Y</span>
                <strong className={styles.macroValue}>{brief.macro.us10y.toFixed(2)}%</strong>
              </div>
              <div className={styles.macroCard}>
                <span className={styles.muted}>VIX</span>
                <strong className={styles.macroValue}>{brief.macro.vix.toFixed(2)}</strong>
              </div>
            </div>
            <div>
              <h3>Ключевые заголовки</h3>
              <ul className={styles.list}>
                {brief.headlines.map((item, idx) => (
                  <li key={`${item.title}-${idx}`}>
                    {item.title} <span className={styles.muted}>({item.source})</span>
                  </li>
                ))}
              </ul>
            </div>
            {brief.disclaimer && <p className={styles.disclaimer}>{brief.disclaimer}</p>}
          </article>
        ) : null}
      </section>
    </div>
  )
}
