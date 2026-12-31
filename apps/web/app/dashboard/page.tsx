'use client'

import Link from 'next/link'
import { FormEvent, useCallback, useEffect, useRef, useState } from 'react'
import { ApiError } from '../../lib/api-client'
import { clearOwnerToken, readOwnerToken } from '../../lib/auth-session'
import {
  CANONICAL_SYMBOLS,
  type CanonicalSymbol,
  deleteWatchlistSymbol,
  describeAssetType,
  describeFreshness,
  describeStance,
  fetchLivePrice,
  fetchMarketBrief,
  fetchSymbolAnalysis,
  fetchWatchlist,
  isPriceObservationStale,
  LIVE_PRICE_SYMBOLS,
  type LivePriceObservation,
  type LivePriceSymbol,
  type MarketBrief,
  saveWatchlistSymbol,
  type ServerWatchlist,
  type SymbolAnalysis,
} from '../../lib/market-api'
import styles from '../terminal.module.css'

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

export default function Dashboard() {
  const [quotes, setQuotes] = useState<Partial<Record<LivePriceSymbol, LivePriceObservation | null>>>({})
  const [quotesLoading, setQuotesLoading] = useState(true)
  const [quotesError, setQuotesError] = useState<string | null>(null)
  const quotesInFlightRef = useRef(false)
  const quotesAbortRef = useRef<AbortController | null>(null)

  const [brief, setBrief] = useState<MarketBrief | null>(null)
  const [briefLoading, setBriefLoading] = useState(true)
  const [briefError, setBriefError] = useState<string | null>(null)
  const briefAbortRef = useRef<AbortController | null>(null)

  const [selectedSymbol, setSelectedSymbol] = useState<CanonicalSymbol>('BTC')
  const [analysis, setAnalysis] = useState<SymbolAnalysis | null>(null)
  const [analysisLoading, setAnalysisLoading] = useState(true)
  const [analysisError, setAnalysisError] = useState<string | null>(null)
  const analysisAbortRef = useRef<AbortController | null>(null)
  const analysisSectionRef = useRef<HTMLElement | null>(null)

  const [token, setToken] = useState('')
  const [authChecked, setAuthChecked] = useState(false)
  const [watchlist, setWatchlist] = useState<ServerWatchlist | null>(null)
  const [watchlistLoading, setWatchlistLoading] = useState(false)
  const [watchlistError, setWatchlistError] = useState<string | null>(null)
  const [watchlistStatus, setWatchlistStatus] = useState<string | null>(null)
  const [watchlistPending, setWatchlistPending] = useState(false)
  const [newWatchlistSymbol, setNewWatchlistSymbol] = useState<CanonicalSymbol>('NVDA')
  const watchlistAbortRef = useRef<AbortController | null>(null)

  const fetchQuotes = useCallback(async () => {
    if (quotesInFlightRef.current) return
    quotesInFlightRef.current = true
    const controller = new AbortController()
    quotesAbortRef.current = controller

    try {
      const settled = await Promise.allSettled(
        LIVE_PRICE_SYMBOLS.map((sym) => fetchLivePrice(sym, controller.signal)),
      )
      if (controller.signal.aborted || quotesAbortRef.current !== controller) return

      const next: Partial<Record<LivePriceSymbol, LivePriceObservation | null>> = {}
      let failedCount = 0
      LIVE_PRICE_SYMBOLS.forEach((sym, index) => {
        const result = settled[index]
        if (result && result.status === 'fulfilled') {
          next[sym] = result.value
        } else {
          next[sym] = null
          failedCount += 1
        }
      })

      setQuotes(next)
      if (failedCount === LIVE_PRICE_SYMBOLS.length) {
        setQuotesError('Не удалось получить рыночные котировки от сервера.')
      } else if (failedCount > 0) {
        setQuotesError(`Часть котировок временно недоступна (${failedCount} из ${LIVE_PRICE_SYMBOLS.length}).`)
      } else {
        setQuotesError(null)
      }
    } finally {
      if (!controller.signal.aborted && quotesAbortRef.current === controller) {
        setQuotesLoading(false)
      }
      if (quotesAbortRef.current === controller) {
        quotesInFlightRef.current = false
        quotesAbortRef.current = null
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

  const loadAnalysis = useCallback(async (target: CanonicalSymbol) => {
    analysisAbortRef.current?.abort()
    const controller = new AbortController()
    analysisAbortRef.current = controller
    setAnalysisLoading(true)
    setAnalysisError(null)
    try {
      const data = await fetchSymbolAnalysis(target, controller.signal)
      if (analysisAbortRef.current !== controller) return
      setAnalysis(data)
    } catch (err) {
      if (controller.signal.aborted || analysisAbortRef.current !== controller) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      setAnalysis(null)
      setAnalysisError(err instanceof Error ? err.message : `Не удалось загрузить анализ ${target}.`)
    } finally {
      if (analysisAbortRef.current === controller) {
        setAnalysisLoading(false)
        analysisAbortRef.current = null
      }
    }
  }, [])

  const loadWatchlist = useCallback(async (ownerToken: string) => {
    if (!ownerToken) {
      setWatchlist(null)
      setWatchlistError(null)
      return
    }
    watchlistAbortRef.current?.abort()
    const controller = new AbortController()
    watchlistAbortRef.current = controller
    setWatchlistLoading(true)
    setWatchlistError(null)
    try {
      const data = await fetchWatchlist(ownerToken, controller.signal)
      if (watchlistAbortRef.current !== controller) return
      setWatchlist(data)
    } catch (err) {
      if (controller.signal.aborted || watchlistAbortRef.current !== controller) return
      if (err instanceof DOMException && err.name === 'AbortError') return
      if (err instanceof ApiError && err.status === 401) {
        clearOwnerToken()
        setToken('')
        setWatchlist(null)
        setWatchlistError('Сессия владельца истекла или недействительна. Выполните вход в разделе «Портфель».')
        return
      }
      setWatchlistError(err instanceof Error ? err.message : 'Не удалось загрузить список наблюдения.')
    } finally {
      if (watchlistAbortRef.current === controller) {
        setWatchlistLoading(false)
        watchlistAbortRef.current = null
      }
    }
  }, [])

  useEffect(() => {
    void fetchQuotes()
    const interval = window.setInterval(() => void fetchQuotes(), 30_000)
    return () => {
      window.clearInterval(interval)
      const active = quotesAbortRef.current
      quotesAbortRef.current = null
      quotesInFlightRef.current = false
      active?.abort()
    }
  }, [fetchQuotes])

  useEffect(() => {
    void loadBrief()
    return () => {
      const active = briefAbortRef.current
      briefAbortRef.current = null
      active?.abort()
    }
  }, [loadBrief])

  useEffect(() => {
    void loadAnalysis(selectedSymbol)
    return () => {
      const active = analysisAbortRef.current
      analysisAbortRef.current = null
      active?.abort()
    }
  }, [loadAnalysis, selectedSymbol])

  useEffect(() => {
    const stored = readOwnerToken()
    setToken(stored)
    setAuthChecked(true)
    if (stored) {
      void loadWatchlist(stored)
    }
    return () => {
      const active = watchlistAbortRef.current
      watchlistAbortRef.current = null
      active?.abort()
    }
  }, [loadWatchlist])

  const selectForAnalysis = (symbol: string) => {
    const matched = CANONICAL_SYMBOLS.find((item) => item === symbol.toUpperCase())
    if (!matched) return
    setSelectedSymbol(matched)
    analysisSectionRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const handleAddWatchlist = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!token || watchlistPending) return
    setWatchlistPending(true)
    setWatchlistError(null)
    setWatchlistStatus(null)
    try {
      await saveWatchlistSymbol(token, newWatchlistSymbol)
      setWatchlistStatus(`Актив ${newWatchlistSymbol} сохранён в серверном списке наблюдения.`)
      await loadWatchlist(token)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearOwnerToken()
        setToken('')
        setWatchlist(null)
        setWatchlistError('Сессия владельца истекла. Выполните вход в разделе «Портфель».')
        return
      }
      setWatchlistError(err instanceof Error ? err.message : 'Не удалось сохранить актив.')
    } finally {
      setWatchlistPending(false)
    }
  }

  const handleRemoveWatchlist = async (symbol: string) => {
    if (!token || watchlistPending) return
    setWatchlistPending(true)
    setWatchlistError(null)
    setWatchlistStatus(null)
    try {
      await deleteWatchlistSymbol(token, symbol)
      setWatchlistStatus(`Актив ${symbol} удалён из серверного списка наблюдения.`)
      await loadWatchlist(token)
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        clearOwnerToken()
        setToken('')
        setWatchlist(null)
        setWatchlistError('Сессия владельца истекла. Выполните вход в разделе «Портфель».')
        return
      }
      setWatchlistError(err instanceof Error ? err.message : 'Не удалось удалить актив.')
    } finally {
      setWatchlistPending(false)
    }
  }

  const briefFreshness = brief ? describeFreshness(brief.freshness) : null
  const analysisFreshness = analysis ? describeFreshness(analysis.freshness) : null
  const stanceMeta = analysis ? describeStance(analysis.stance) : null
  const savedSet = new Set((watchlist?.items ?? []).map((item) => item.symbol))
  const allSymbolsSaved = savedSet.size >= CANONICAL_SYMBOLS.length

  return (
    <div className={styles.container}>
      <header className={styles.hero}>
        <div className={styles.badgeRow}>
          <span className={badgeClass('positive')}>PAPER ONLY</span>
          <span className={badgeClass('neutral')}>10 канонических активов</span>
        </div>
        <h1>Обзор рынка и аналитика</h1>
        <p className={styles.subtitle}>
          Наблюдаемые крипто-котировки (обновление каждые 30 секунд), дневной бриф, разбор активов
          и защищённый серверный список наблюдения.
        </p>
      </header>

      <section className={styles.section} aria-labelledby="quotes-heading">
        <div className={styles.sectionHeader}>
          <h2 id="quotes-heading">Наблюдаемые крипто-котировки</h2>
          <button type="button" className={styles.secondaryButton} onClick={() => void fetchQuotes()}>
            Обновить котировки
          </button>
        </div>

        {quotesError && (
          <div role="alert" className={styles.alert}>
            <span>{quotesError}</span>
            <button type="button" className={styles.secondaryButton} onClick={() => void fetchQuotes()}>
              Повторить
            </button>
          </div>
        )}

        {quotesLoading ? (
          <p role="status" className={styles.muted}>
            Загрузка рыночных данных…
          </p>
        ) : (
          <div className={styles.cardGrid}>
            {LIVE_PRICE_SYMBOLS.map((sym) => {
              const quote = quotes[sym]
              const change = quote?.changePercent24h
              const stale = quote ? isPriceObservationStale(quote.staleAfter) : true
              return (
                <article key={sym} className={styles.card}>
                  <div className={styles.sectionHeader}>
                    <h3>{sym}</h3>
                    {quote ? (
                      <span className={badgeClass(stale ? 'danger' : 'positive')}>
                        {stale ? 'Устарело' : 'Актуально'}
                      </span>
                    ) : (
                      <span className={badgeClass('warning')}>Недоступно</span>
                    )}
                  </div>
                  {quote ? (
                    <>
                      <p className={styles.priceValue}>
                        ${Number.isFinite(quote.price) ? quote.price.toFixed(2) : '—'}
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
                        {change === null || change === undefined || !Number.isFinite(change)
                          ? 'Нет данных за 24ч'
                          : `${change >= 0 ? '+' : ''}${change.toFixed(2)}% за 24ч`}
                      </p>
                      <p className={styles.meta}>
                        Источник: {quote.source} · {formatUtc(quote.observedAt)}
                      </p>
                    </>
                  ) : (
                    <p className={styles.muted}>Недоступно</p>
                  )}
                  <footer className={styles.cardFooter}>
                    <button
                      type="button"
                      className={styles.secondaryButton}
                      onClick={() => selectForAnalysis(sym)}
                    >
                      Анализировать {sym}
                    </button>
                  </footer>
                </article>
              )
            })}
          </div>
        )}
      </section>

      <section className={styles.section} aria-labelledby="brief-heading">
        <div className={styles.sectionHeader}>
          <h2 id="brief-heading">Дневной рыночный бриф</h2>
          <div className={styles.badgeRow}>
            {briefFreshness && (
              <span className={badgeClass(briefFreshness.tone)}>{briefFreshness.label}</span>
            )}
            <button type="button" className={styles.secondaryButton} onClick={() => void loadBrief()}>
              Обновить бриф
            </button>
          </div>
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
                <span className={styles.muted}>Источник: {brief.macro.source}</span>
              </div>
              <div className={styles.macroCard}>
                <span className={styles.muted}>US 10Y</span>
                <strong className={styles.macroValue}>{brief.macro.us10y.toFixed(2)}%</strong>
                <span className={styles.muted}>Источник: {brief.macro.source}</span>
              </div>
              <div className={styles.macroCard}>
                <span className={styles.muted}>VIX</span>
                <strong className={styles.macroValue}>{brief.macro.vix.toFixed(2)}</strong>
                <span className={styles.muted}>Источник: {brief.macro.source}</span>
              </div>
            </div>

            <div>
              <h3>Заголовки</h3>
              <ul className={styles.list}>
                {brief.headlines.map((item, idx) => (
                  <li key={`${item.title}-${idx}`}>
                    {item.title} <span className={styles.muted}>({item.source})</span>
                  </li>
                ))}
              </ul>
            </div>

            <div>
              <h3>Ориентиры брифа</h3>
              <div className={styles.compactGrid}>
                {brief.watchlist.map((ref) => (
                  <div key={ref.symbol} className={styles.macroCard}>
                    <div className={styles.sectionHeader}>
                      <strong>{ref.symbol}</strong>
                      <span className={ref.changePercent24h >= 0 ? styles.positive : styles.negative}>
                        {ref.changePercent24h >= 0 ? '+' : ''}
                        {ref.changePercent24h.toFixed(2)}%
                      </span>
                    </div>
                    <span className={styles.meta}>
                      ${ref.price.toFixed(2)} · {ref.source}
                    </span>
                    <button
                      type="button"
                      className={styles.secondaryButton}
                      onClick={() => selectForAnalysis(ref.symbol)}
                    >
                      Анализировать {ref.symbol}
                    </button>
                  </div>
                ))}
              </div>
            </div>

            {brief.disclaimer && <p className={styles.disclaimer}>{brief.disclaimer}</p>}
          </article>
        ) : null}
      </section>

      <section
        ref={analysisSectionRef}
        className={styles.section}
        aria-labelledby="analysis-heading"
      >
        <div className={styles.sectionHeader}>
          <h2 id="analysis-heading">Аналитика актива</h2>
          {analysisFreshness && (
            <span className={badgeClass(analysisFreshness.tone)}>{analysisFreshness.label}</span>
          )}
        </div>

        <div role="group" aria-label="Выбор актива для анализа" className={styles.chipGroup}>
          {CANONICAL_SYMBOLS.map((sym) => (
            <button
              key={sym}
              type="button"
              className={styles.chipButton}
              aria-pressed={selectedSymbol === sym}
              onClick={() => setSelectedSymbol(sym)}
            >
              {sym}
            </button>
          ))}
        </div>

        {analysisLoading ? (
          <p role="status" className={styles.muted}>
            Выполняется разбор {selectedSymbol}…
          </p>
        ) : analysisError ? (
          <div role="alert" className={styles.alert}>
            <span>{analysisError}</span>
            <button
              type="button"
              className={styles.secondaryButton}
              onClick={() => void loadAnalysis(selectedSymbol)}
            >
              Повторить
            </button>
          </div>
        ) : analysis ? (
          <article className={styles.card}>
            <div className={styles.sectionHeader}>
              <h3>{analysis.symbol}</h3>
              <div className={styles.badgeRow}>
                {stanceMeta && (
                  <span className={badgeClass(stanceMeta.tone)}>Позиция: {stanceMeta.label}</span>
                )}
                <span className={badgeClass('neutral')}>
                  Уверенность: {Math.round(analysis.confidence * 100)}%
                </span>
              </div>
            </div>

            <div className={styles.compactGrid}>
              <div className={styles.macroCard}>
                <span className={styles.muted}>
                  Котировка ({analysisFreshness?.isFixture ? 'демо-фикстура' : analysis.quote.source})
                </span>
                <strong className={styles.macroValue}>${analysis.quote.price.toFixed(2)}</strong>
                <span
                  className={
                    analysis.quote.changePercent24h >= 0 ? styles.positive : styles.negative
                  }
                >
                  {analysis.quote.changePercent24h >= 0 ? '+' : ''}
                  {analysis.quote.changePercent24h.toFixed(2)}% за 24ч
                </span>
              </div>
              <div className={styles.macroCard}>
                <label htmlFor="analysis-risk-progress" className={styles.muted}>
                  Оценка риска: {analysis.riskScore} / 100
                </label>
                <progress
                  id="analysis-risk-progress"
                  className={styles.progress}
                  max={100}
                  value={analysis.riskScore}
                >
                  {analysis.riskScore}%
                </progress>
                <span className={styles.meta}>Режим ответа: {analysis.mode}</span>
              </div>
            </div>

            {analysis.factors.length > 0 && (
              <div>
                <h3>Ключевые факторы</h3>
                <ul className={styles.list}>
                  {analysis.factors.map((factor, idx) => (
                    <li key={`${idx}-${factor.slice(0, 24)}`}>{factor}</li>
                  ))}
                </ul>
              </div>
            )}

            {analysis.disclaimer && <p className={styles.disclaimer}>{analysis.disclaimer}</p>}
          </article>
        ) : null}
      </section>

      <section className={styles.section} aria-labelledby="watchlist-heading">
        <div className={styles.sectionHeader}>
          <h2 id="watchlist-heading">Серверный список наблюдения</h2>
          {token && (
            <button
              type="button"
              className={styles.secondaryButton}
              onClick={() => void loadWatchlist(token)}
              disabled={watchlistLoading || watchlistPending}
            >
              Обновить список
            </button>
          )}
        </div>

        {!authChecked ? (
          <p role="status" className={styles.muted}>
            Проверка сессии…
          </p>
        ) : !token ? (
          <div role="status" className={styles.notice}>
            <p>
              <strong>Требуется вход владельца.</strong> Серверный список наблюдения хранится
              отдельно для каждого аутентифицированного субъекта (GET / PUT / DELETE
              /api/v1/watchlist). Локальные заглушки отключены.
            </p>
            <div>
              <Link href="/portfolio" className={styles.linkButton}>
                Войти через Портфель
              </Link>
            </div>
          </div>
        ) : (
          <article className={styles.card}>
            <form className={styles.inlineForm} onSubmit={(e) => void handleAddWatchlist(e)}>
              <div className={styles.field}>
                <label htmlFor="watchlist-add-symbol">Добавить актив</label>
                <select
                  id="watchlist-add-symbol"
                  name="symbol"
                  className={styles.select}
                  value={newWatchlistSymbol}
                  onChange={(e) => setNewWatchlistSymbol(e.target.value as CanonicalSymbol)}
                >
                  {CANONICAL_SYMBOLS.map((sym) => (
                    <option key={sym} value={sym}>
                      {sym}
                      {savedSet.has(sym) ? ' (уже в списке)' : ''}
                    </option>
                  ))}
                </select>
              </div>
              <button
                type="submit"
                disabled={watchlistPending || allSymbolsSaved || savedSet.has(newWatchlistSymbol)}
              >
                {watchlistPending ? 'Сохраняем…' : 'Сохранить в список'}
              </button>
            </form>

            {watchlistStatus && (
              <p role="status" className={styles.meta}>
                {watchlistStatus}
              </p>
            )}
            {watchlistError && (
              <div role="alert" className={styles.alert}>
                <span>{watchlistError}</span>
                <button
                  type="button"
                  className={styles.secondaryButton}
                  onClick={() => void loadWatchlist(token)}
                >
                  Повторить
                </button>
              </div>
            )}

            {watchlistLoading && !watchlist ? (
              <p role="status" className={styles.muted}>
                Загрузка списка наблюдения…
              </p>
            ) : watchlist && watchlist.items.length > 0 ? (
              <div className={styles.cardGrid}>
                {watchlist.items.map((item) => (
                  <article key={item.symbol} className={styles.macroCard}>
                    <div className={styles.sectionHeader}>
                      <h3>{item.symbol}</h3>
                      <span className={badgeClass('neutral')}>
                        {describeAssetType(item.assetType)}
                      </span>
                    </div>
                    <p className={styles.meta}>Добавлено: {formatUtc(item.addedAt)}</p>
                    <footer className={styles.cardFooter}>
                      <button
                        type="button"
                        className={styles.secondaryButton}
                        onClick={() => selectForAnalysis(item.symbol)}
                      >
                        Анализировать {item.symbol}
                      </button>
                      <button
                        type="button"
                        className={styles.dangerButton}
                        aria-label={`Удалить ${item.symbol} из списка наблюдения`}
                        disabled={watchlistPending}
                        onClick={() => void handleRemoveWatchlist(item.symbol)}
                      >
                        Удалить
                      </button>
                    </footer>
                  </article>
                ))}
              </div>
            ) : (
              <p className={styles.muted}>
                Список наблюдения пока пуст. Выберите тикер выше и сохраните его на сервере.
              </p>
            )}
          </article>
        )}
      </section>
    </div>
  )
}
