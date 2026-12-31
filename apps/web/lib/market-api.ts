import { apiFetch } from './api-client'

export const LIVE_PRICE_SYMBOLS = ['BTC', 'ETH', 'SOL'] as const
export type LivePriceSymbol = (typeof LIVE_PRICE_SYMBOLS)[number]

export const CANONICAL_SYMBOLS = [
  'BTC',
  'ETH',
  'SOL',
  'SPY',
  'QQQ',
  'NVDA',
  'AAPL',
  'XAU/USD',
  'WTI',
  'EUR/USD',
] as const
export type CanonicalSymbol = (typeof CANONICAL_SYMBOLS)[number]

export type FreshnessStatus = 'fixture' | 'current' | 'stale'
export type StatusTone = 'warning' | 'positive' | 'danger' | 'neutral'

export interface DataFreshness {
  status: FreshnessStatus
  generatedAt: string | null
  observedAt: string | null
  staleAfter: string | null
}

export interface LivePriceObservation {
  symbol: string
  price: number
  changePercent24h: number | null
  source: string
  observedAt: string | null
  staleAfter: string | null
}

export interface ReferenceQuote {
  symbol: string
  price: number
  source: string
  changePercent24h: number
}

export interface MacroSnapshot {
  dxy: number
  us10y: number
  vix: number
  source: string
}

export interface HeadlineItem {
  title: string
  source: string
  url: string | null
}

export interface MarketBrief {
  mode: string
  freshness: DataFreshness
  summary: string
  macro: MacroSnapshot
  headlines: HeadlineItem[]
  watchlist: ReferenceQuote[]
  disclaimer: string
}

export interface SymbolAnalysis {
  mode: string
  freshness: DataFreshness
  symbol: string
  quote: ReferenceQuote
  stance: string
  riskScore: number
  confidence: number
  factors: string[]
  disclaimer: string
}

export interface WatchlistEntry {
  symbol: string
  assetType: string
  addedAt: string
}

export interface ServerWatchlist {
  items: WatchlistEntry[]
  asOf: string | null
}

export interface EntitlementsSnapshot {
  plan: string
  features: string[]
  status: string
  expiresAt: string | null
  asOf: string | null
}

type JsonObject = Record<string, unknown>

const isObject = (value: unknown): value is JsonObject =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const asString = (value: unknown, fallback = ''): string =>
  typeof value === 'string' ? value : fallback

const asNullableString = (value: unknown): string | null =>
  typeof value === 'string' && value.trim() ? value : null

const asFiniteNumber = (value: unknown, fallback = 0): number =>
  typeof value === 'number' && Number.isFinite(value) ? value : fallback

const asNullableNumber = (value: unknown): number | null =>
  typeof value === 'number' && Number.isFinite(value) ? value : null

export function normalizeFreshness(raw: unknown): DataFreshness {
  const obj = isObject(raw) ? raw : {}
  const statusRaw = asString(obj.status, 'fixture').toLowerCase()
  const status: FreshnessStatus =
    statusRaw === 'current' || statusRaw === 'stale' ? statusRaw : 'fixture'
  return {
    status,
    generatedAt: asNullableString(obj.generated_at),
    observedAt: asNullableString(obj.observed_at),
    staleAfter: asNullableString(obj.stale_after),
  }
}

export function describeFreshness(freshness: DataFreshness): {
  label: string
  tone: StatusTone
  isFixture: boolean
} {
  if (freshness.status === 'current') {
    return { label: 'Актуально', tone: 'positive', isFixture: false }
  }
  if (freshness.status === 'stale') {
    return { label: 'Устарело', tone: 'danger', isFixture: false }
  }
  return { label: 'Демо-фикстура (не рыночная котировка)', tone: 'warning', isFixture: true }
}

export function isPriceObservationStale(
  staleAfter: string | null,
  nowMs: number = Date.now(),
): boolean {
  if (!staleAfter) return true
  const parsed = Date.parse(staleAfter)
  if (!Number.isFinite(parsed)) return true
  return nowMs >= parsed
}

export function describeStance(stance: string): { label: string; tone: StatusTone } {
  const normalized = stance.trim().toLowerCase()
  if (normalized === 'constructive') {
    return { label: 'Конструктивный', tone: 'positive' }
  }
  if (normalized === 'cautious') {
    return { label: 'Осторожный', tone: 'warning' }
  }
  if (normalized === 'neutral') {
    return { label: 'Нейтральный', tone: 'neutral' }
  }
  return { label: stance || 'Не определено', tone: 'neutral' }
}

export function describeAssetType(assetType: string): string {
  const normalized = assetType.trim().toLowerCase()
  if (normalized === 'crypto') return 'Крипто'
  if (normalized === 'etf') return 'ETF'
  if (normalized === 'equity' || normalized === 'stock') return 'Акция'
  if (normalized === 'commodity') return 'Сырьё'
  if (normalized === 'fx' || normalized === 'forex') return 'Валюта'
  return assetType || 'Актив'
}

const FEATURE_LABELS: Record<string, string> = {
  brief: 'Рыночный бриф',
  analysis: 'Анализ активов',
  price: 'Наблюдаемые котировки',
  paper_status: 'Статус PAPER-контура',
  watchlist: 'Серверный список наблюдения',
  paper_ledger: 'Хэш-цепочка журнала сделок',
}

export function describeFeature(feature: string): string {
  const normalized = feature.trim().toLowerCase()
  return FEATURE_LABELS[normalized] ?? feature
}

export function normalizeLivePrice(raw: unknown): LivePriceObservation {
  const obj = isObject(raw) ? raw : {}
  return {
    symbol: asString(obj.symbol),
    price: asFiniteNumber(obj.price),
    changePercent24h: asNullableNumber(obj.change_percent_24h),
    source: asString(obj.source, 'unknown'),
    observedAt: asNullableString(obj.observed_at),
    staleAfter: asNullableString(obj.stale_after),
  }
}

export function normalizeReferenceQuote(raw: unknown): ReferenceQuote {
  const obj = isObject(raw) ? raw : {}
  return {
    symbol: asString(obj.symbol),
    price: asFiniteNumber(obj.price),
    source: asString(obj.source, 'unknown'),
    changePercent24h: asFiniteNumber(obj.change_percent_24h),
  }
}

export function normalizeBrief(raw: unknown): MarketBrief {
  const obj = isObject(raw) ? raw : {}
  const macroObj = isObject(obj.macro) ? obj.macro : {}
  const headlinesRaw = Array.isArray(obj.headlines) ? obj.headlines : []
  const watchlistRaw = Array.isArray(obj.watchlist) ? obj.watchlist : []

  return {
    mode: asString(obj.mode, 'demo'),
    freshness: normalizeFreshness(obj.freshness),
    summary: asString(obj.summary),
    macro: {
      dxy: asFiniteNumber(macroObj.dxy),
      us10y: asFiniteNumber(macroObj.us10y),
      vix: asFiniteNumber(macroObj.vix),
      source: asString(macroObj.source, 'unknown'),
    },
    headlines: headlinesRaw.filter(isObject).map((item) => ({
      title: asString(item.title),
      source: asString(item.source, 'unknown'),
      url: asNullableString(item.url),
    })),
    watchlist: watchlistRaw.filter(isObject).map(normalizeReferenceQuote),
    disclaimer: asString(obj.disclaimer),
  }
}

export function normalizeAnalysis(raw: unknown): SymbolAnalysis {
  const obj = isObject(raw) ? raw : {}
  const factorsRaw = Array.isArray(obj.factors) ? obj.factors : []
  const rawRisk = asFiniteNumber(obj.risk_score)
  const rawConfidence = asFiniteNumber(obj.confidence)
  return {
    mode: asString(obj.mode, 'demo'),
    freshness: normalizeFreshness(obj.freshness),
    symbol: asString(obj.symbol),
    quote: normalizeReferenceQuote(obj.quote),
    stance: asString(obj.stance, 'neutral'),
    riskScore: Math.min(100, Math.max(0, Math.round(rawRisk))),
    confidence: Math.min(1, Math.max(0, rawConfidence)),
    factors: factorsRaw.filter((item): item is string => typeof item === 'string' && item.trim().length > 0),
    disclaimer: asString(obj.disclaimer),
  }
}

export function normalizeWatchlist(raw: unknown): ServerWatchlist {
  const obj = isObject(raw) ? raw : {}
  const itemsRaw = Array.isArray(obj.items) ? obj.items : []
  return {
    items: itemsRaw.filter(isObject).map((item) => ({
      symbol: asString(item.symbol),
      assetType: asString(item.asset_type),
      addedAt: asString(item.added_at),
    })),
    asOf: asNullableString(obj.as_of),
  }
}

export function normalizeEntitlements(raw: unknown): EntitlementsSnapshot {
  const obj = isObject(raw) ? raw : {}
  const featuresRaw = Array.isArray(obj.features) ? obj.features : []
  return {
    plan: asString(obj.plan, 'free'),
    features: featuresRaw.filter((item): item is string => typeof item === 'string' && item.trim().length > 0),
    status: asString(obj.status, 'unknown'),
    expiresAt: asNullableString(obj.expires_at),
    asOf: asNullableString(obj.as_of),
  }
}

export async function fetchLivePrice(
  symbol: string,
  signal?: AbortSignal,
): Promise<LivePriceObservation> {
  const data = await apiFetch<unknown>(`/api/v1/price/${encodeURIComponent(symbol)}`, { signal })
  return normalizeLivePrice(data)
}

export async function fetchMarketBrief(signal?: AbortSignal): Promise<MarketBrief> {
  const data = await apiFetch<unknown>('/api/v1/brief', { signal })
  return normalizeBrief(data)
}

export async function fetchSymbolAnalysis(
  symbol: string,
  signal?: AbortSignal,
): Promise<SymbolAnalysis> {
  const data = await apiFetch<unknown>(`/api/v1/analyze/${encodeURIComponent(symbol)}`, { signal })
  return normalizeAnalysis(data)
}

export async function fetchWatchlist(
  token: string,
  signal?: AbortSignal,
): Promise<ServerWatchlist> {
  const data = await apiFetch<unknown>('/api/v1/watchlist', { token, signal })
  return normalizeWatchlist(data)
}

export async function saveWatchlistSymbol(
  token: string,
  symbol: string,
): Promise<WatchlistEntry> {
  const data = await apiFetch<JsonObject>(`/api/v1/watchlist/${encodeURIComponent(symbol)}`, {
    method: 'PUT',
    token,
  })
  return {
    symbol: asString(data.symbol),
    assetType: asString(data.asset_type),
    addedAt: asString(data.added_at),
  }
}

export async function deleteWatchlistSymbol(token: string, symbol: string): Promise<void> {
  await apiFetch<void>(`/api/v1/watchlist/${encodeURIComponent(symbol)}`, {
    method: 'DELETE',
    token,
  })
}

export async function fetchEntitlements(
  token: string,
  signal?: AbortSignal,
): Promise<EntitlementsSnapshot> {
  const data = await apiFetch<unknown>('/api/v1/entitlements', { token, signal })
  return normalizeEntitlements(data)
}
