import assert from 'node:assert/strict'
import { describe, it } from 'node:test'
import {
  deleteWatchlistSymbol,
  describeAssetType,
  describeFeature,
  describeFreshness,
  describeStance,
  fetchSymbolAnalysis,
  isPriceObservationStale,
  normalizeAnalysis,
  normalizeBrief,
  normalizeEntitlements,
  normalizeWatchlist,
  saveWatchlistSymbol,
} from '../../lib/market-api'

describe('market-api normalizers and helpers', () => {
  it('normalizeBrief maps freshness, macro, headlines, watchlist, and disclaimer', () => {
    const brief = normalizeBrief({
      mode: 'demo',
      freshness: {
        status: 'fixture',
        generated_at: '2026-12-31T12:00:00Z',
        observed_at: null,
        stale_after: null,
      },
      summary: 'Mixed risk appetite',
      macro: { dxy: 104.2, us10y: 4.38, vix: 16.4, source: 'fixture' },
      headlines: [{ title: 'Headline 1', source: 'feed', url: 'https://example.com' }],
      watchlist: [{ symbol: 'BTC', price: 100000, source: 'fixture', change_percent_24h: 1.8 }],
      disclaimer: 'Analytical only.',
    })
    assert.equal(brief.mode, 'demo')
    assert.equal(brief.freshness.status, 'fixture')
    assert.equal(brief.macro.vix, 16.4)
    assert.equal(brief.headlines.length, 1)
    assert.equal(brief.watchlist[0]?.symbol, 'BTC')
    assert.equal(brief.disclaimer, 'Analytical only.')
  })

  it('normalizeAnalysis clamps riskScore and confidence safely', () => {
    const analysis = normalizeAnalysis({
      mode: 'demo',
      freshness: { status: 'current', generated_at: '2026-12-31T12:00:00Z', observed_at: '2026-12-31T11:59:00Z', stale_after: '2026-12-31T12:01:00Z' },
      symbol: 'XAU/USD',
      quote: { symbol: 'XAU/USD', price: 2420, source: 'fixture', change_percent_24h: 0.4 },
      stance: 'cautious',
      risk_score: 145,
      confidence: 1.8,
      factors: ['Factor A', ''],
      disclaimer: 'Not advice.',
    })
    assert.equal(analysis.riskScore, 100)
    assert.equal(analysis.confidence, 1)
    assert.deepEqual(analysis.factors, ['Factor A'])
  })

  it('normalizeWatchlist and normalizeEntitlements map snake_case fields', () => {
    const wl = normalizeWatchlist({
      items: [{ symbol: 'NVDA', asset_type: 'equity', added_at: '2026-12-31T12:00:00Z' }],
      as_of: '2026-12-31T12:01:00Z',
    })
    assert.equal(wl.items[0]?.assetType, 'equity')
    assert.equal(wl.items[0]?.symbol, 'NVDA')

    const ent = normalizeEntitlements({
      plan: 'free',
      features: ['brief', 'analysis'],
      status: 'active',
      expires_at: null,
      as_of: '2026-12-31T12:01:00Z',
    })
    assert.equal(ent.plan, 'free')
    assert.deepEqual(ent.features, ['brief', 'analysis'])
    assert.equal(ent.expiresAt, null)
  })

  it('isPriceObservationStale fails closed for missing, invalid, or past timestamps', () => {
    const now = Date.parse('2026-12-31T12:00:00Z')
    assert.equal(isPriceObservationStale(null, now), true)
    assert.equal(isPriceObservationStale('not-a-date', now), true)
    assert.equal(isPriceObservationStale('2026-12-31T11:59:59Z', now), true)
    assert.equal(isPriceObservationStale('2026-12-31T12:00:00Z', now), true)
    assert.equal(isPriceObservationStale('2026-12-31T12:00:01Z', now), false)
  })

  it('describe helpers return Russian labels and provenance flags', () => {
    assert.equal(describeFreshness({ status: 'fixture', generatedAt: null, observedAt: null, staleAfter: null }).isFixture, true)
    assert.equal(describeFreshness({ status: 'current', generatedAt: null, observedAt: null, staleAfter: null }).tone, 'positive')
    assert.equal(describeFreshness({ status: 'stale', generatedAt: null, observedAt: null, staleAfter: null }).tone, 'danger')
    assert.equal(describeStance('constructive').label, 'Конструктивный')
    assert.equal(describeAssetType('commodity'), 'Сырьё')
    assert.equal(describeFeature('watchlist'), 'Серверный список наблюдения')
  })

  it('URL-encodes slash symbols for analyze and watchlist endpoints', async () => {
    const calls: Array<{ url: string; method: string; auth: string | null }> = []
    const originalFetch = globalThis.fetch
    globalThis.fetch = (async (input: string | URL | Request, init?: RequestInit) => {
      const url = typeof input === 'string' ? input : input.toString()
      const headers = new Headers(init?.headers)
      calls.push({ url, method: init?.method ?? 'GET', auth: headers.get('Authorization') })
      if (init?.method === 'DELETE') {
        return new Response(null, { status: 204 })
      }
      return new Response(
        JSON.stringify({
          symbol: 'XAU/USD',
          asset_type: 'commodity',
          added_at: '2026-12-31T12:00:00Z',
          freshness: { status: 'fixture', generated_at: '2026-12-31T12:00:00Z', observed_at: null, stale_after: null },
          quote: { symbol: 'XAU/USD', price: 2420, source: 'fixture', change_percent_24h: 0.4 },
          stance: 'neutral',
          risk_score: 40,
          confidence: 0.5,
          factors: [],
          disclaimer: 'Test',
        }),
        { status: 200, headers: { 'Content-Type': 'application/json' } },
      )
    }) as typeof fetch

    try {
      await fetchSymbolAnalysis('XAU/USD')
      await saveWatchlistSymbol('tok-123', 'XAU/USD')
      await deleteWatchlistSymbol('tok-123', 'XAU/USD')
    } finally {
      globalThis.fetch = originalFetch
    }

    assert.deepEqual(calls, [
      { url: '/api/v1/analyze/XAU%2FUSD', method: 'GET', auth: null },
      { url: '/api/v1/watchlist/XAU%2FUSD', method: 'PUT', auth: 'Bearer tok-123' },
      { url: '/api/v1/watchlist/XAU%2FUSD', method: 'DELETE', auth: 'Bearer tok-123' },
    ])
  })
})
