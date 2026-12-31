import {
  LedgerEntry,
  PaperAccount,
  PaperOrder,
  PaperPosition,
  PaperRisk,
  PaperSnapshot,
  PaperStatistics,
  PilotStatus,
  PROFILE_DEFAULTS,
  Reconciliation,
  SystemStatus,
} from './paper-types'

type JsonObject = Record<string, unknown>

export class OwnerAuthenticationError extends Error {}

export class OwnerLoginError extends Error {}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

const objectValue = (value: unknown, envelope?: string): JsonObject => {
  if (!isObject(value)) return {}
  if (envelope && isObject(value[envelope])) return value[envelope]
  return value
}

const arrayValue = (value: unknown, envelope: string): JsonObject[] => {
  const candidate = isObject(value) ? value[envelope] : value
  return Array.isArray(candidate) ? candidate.filter(isObject) : []
}

const first = (value: JsonObject, keys: string[]): unknown => {
  for (const key of keys) {
    if (value[key] !== undefined && value[key] !== null) return value[key]
  }
  return undefined
}

const numberValue = (value: JsonObject, keys: string[], fallback = 0): number => {
  const candidate = Number(first(value, keys))
  return Number.isFinite(candidate) ? candidate : fallback
}

const stringValue = (value: JsonObject, keys: string[], fallback: string): string => {
  const candidate = first(value, keys)
  if (typeof candidate === 'string' && candidate.trim()) return candidate
  return typeof candidate === 'number' && Number.isFinite(candidate) ? String(candidate) : fallback
}

const optionalString = (value: JsonObject, keys: string[]): string | null => {
  const candidate = first(value, keys)
  return typeof candidate === 'string' && candidate.trim() ? candidate : null
}

const booleanValue = (value: JsonObject, keys: string[], fallback = false): boolean => {
  const candidate = first(value, keys)
  return typeof candidate === 'boolean' ? candidate : fallback
}

const fetchEndpoint = async (path: string, token: string): Promise<unknown> => {
  const response = await fetch(`/api/v1${path}`, {
    cache: 'no-store',
    headers: { Authorization: `Bearer ${token}` },
  })
  if (response.status === 401 || response.status === 403) {
    throw new OwnerAuthenticationError('Owner authentication is required.')
  }
  if (!response.ok) throw new Error(`${path} returned ${response.status}`)
  return response.json() as Promise<unknown>
}

export async function loginOwner(email: string, password: string): Promise<string> {
  const response = await fetch('/api/v1/auth/login', {
    method: 'POST',
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) {
    const message = response.status === 503
      ? 'Вход владельца ещё не настроен на сервере.'
      : response.status === 401
        ? 'Неверная почта или пароль владельца.'
        : 'Не удалось открыть owner-сессию.'
    throw new OwnerLoginError(message)
  }
  const payload = objectValue(await response.json())
  const token = optionalString(payload, ['access_token'])
  if (!token) throw new OwnerLoginError('Сервер не вернул owner-токен.')
  return token
}

export async function createPaperOrder(
  token: string,
  input: { symbol: string; side: 'BUY' | 'SELL'; quantity: number },
): Promise<PaperOrder> {
  const response = await fetch('/api/v1/paper/orders', {
    method: 'POST',
    cache: 'no-store',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      ...input,
      execution_mode: 'PAPER',
      idempotency_key: `web-${Date.now()}-${crypto.randomUUID()}`,
    }),
  })
  if (response.status === 401 || response.status === 403) {
    throw new OwnerAuthenticationError('Owner authentication is required.')
  }
  const payload = await response.json() as unknown
  if (!response.ok) {
    const value = objectValue(payload)
    const detail = first(value, ['detail', 'message', 'error'])
    throw new Error(typeof detail === 'string' ? detail : 'Paper-заявка отклонена сервером.')
  }
  const [order] = normalizeOrders([payload])
  if (!order) throw new Error('Сервер не вернул paper-заявку.')
  return order
}

const settledValue = (result: PromiseSettledResult<unknown>): unknown =>
  result.status === 'fulfilled' ? result.value : {}

export const normalizeAccount = (raw: unknown): PaperAccount => {
  const value = objectValue(raw, 'account')
  return {
    profile: stringValue(value, ['profile', 'profile_name'], PROFILE_DEFAULTS.profile),
    initialCapital: numberValue(
      value,
      ['initial_capital_usd', 'initial_capital'],
      PROFILE_DEFAULTS.initialCapital,
    ),
    cash: numberValue(value, ['cash_balance_usd', 'cash_usd', 'cash_balance', 'cash']),
    equity: numberValue(value, ['equity_usd', 'equity']),
    marketValue: numberValue(value, ['market_value_usd', 'market_value']),
  }
}

export const normalizeRisk = (raw: unknown): PaperRisk => {
  const value = objectValue(raw, 'risk')
  const dailyPnl = numberValue(value, ['daily_pnl_usd', 'daily_pnl'])
  return {
    dailyStop: numberValue(value, ['daily_stop_usd', 'daily_stop'], PROFILE_DEFAULTS.dailyStop),
    maxDrawdown: numberValue(
      value,
      ['max_drawdown_usd', 'max_drawdown'],
      PROFILE_DEFAULTS.maxDrawdown,
    ),
    maxPosition: numberValue(
      value,
      ['max_position_usd', 'max_position'],
      PROFILE_DEFAULTS.maxPosition,
    ),
    maxOpenPositions: numberValue(
      value,
      ['max_open_positions'],
      PROFILE_DEFAULTS.maxOpenPositions,
    ),
    dailyLoss: Math.max(0, numberValue(value, ['daily_loss_usd', 'daily_loss'], -dailyPnl)),
    drawdown: Math.max(0, numberValue(value, ['drawdown_usd', 'drawdown'])),
    dailyStopActive: booleanValue(value, ['daily_stop_active']),
    drawdownKillSwitch: booleanValue(value, ['drawdown_kill_switch', 'kill_switch_active']),
    realTradingAllowed: booleanValue(value, ['real_trading_allowed']),
  }
}

export const normalizeStatistics = (raw: unknown): PaperStatistics => {
  const value = objectValue(raw, 'statistics')
  const nullableMetric = (keys: string[]): number | null => {
    const candidate = first(value, keys)
    if (candidate === null || candidate === undefined) return null
    const parsed = Number(candidate)
    return Number.isFinite(parsed) ? parsed : null
  }
  const netPnl = numberValue(value, ['net_pnl_usd', 'net_pnl', 'total_pnl_usd'])
  const commissions = numberValue(value, ['commissions_usd', 'commissions'])
  const slippage = numberValue(value, ['slippage_usd', 'slippage'])
  return {
    grossPnl: numberValue(value, ['gross_pnl_usd', 'gross_pnl'], netPnl + commissions + slippage),
    netPnl,
    realizedPnl: numberValue(value, ['realized_pnl_usd', 'realized_pnl']),
    unrealizedPnl: numberValue(value, ['unrealized_pnl_usd', 'unrealized_pnl']),
    commissions,
    slippage,
    winRate: nullableMetric(['win_rate_percent', 'win_rate']),
    profitFactor: nullableMetric(['profit_factor']),
    expectancy: nullableMetric(['expectancy_usd', 'expectancy']),
    closedTrades: numberValue(value, ['closed_trades', 'closed_trade_count']),
  }
}

export const normalizePositions = (raw: unknown): PaperPosition[] =>
  arrayValue(raw, 'positions').map((value, index) => ({
    id: stringValue(value, ['id', 'position_id'], `position-${index}`),
    symbol: stringValue(value, ['symbol'], '—'),
    quantity: numberValue(value, ['quantity', 'open_quantity']),
    averagePrice: numberValue(value, ['average_cost_usd', 'average_price_usd', 'average_price']),
    marketPrice:
      first(value, ['market_price_usd', 'market_price']) === undefined
        ? null
        : numberValue(value, ['market_price_usd', 'market_price']),
    marketValue: numberValue(value, ['market_value_usd', 'market_value']),
    unrealizedPnl: numberValue(value, ['unrealized_pnl_usd', 'unrealized_pnl']),
  }))

export const normalizeOrders = (raw: unknown): PaperOrder[] =>
  arrayValue(raw, 'orders').map((value, index) => ({
    id: stringValue(value, ['id', 'order_id'], `order-${index}`),
    symbol: stringValue(value, ['symbol'], '—'),
    side: stringValue(value, ['side'], '—'),
    quantity: numberValue(value, ['quantity']),
    status: stringValue(value, ['status'], 'UNKNOWN'),
    createdAt: optionalString(value, ['requested_at', 'created_at', 'submitted_at']),
  }))

export const normalizeLedger = (raw: unknown): LedgerEntry[] =>
  arrayValue(raw, 'entries').map((value, index) => ({
    id: stringValue(value, ['id', 'entry_id'], `entry-${index}`),
    event: stringValue(value, ['event', 'entry_type', 'description', 'account_code'], 'Ledger entry'),
    amount:
      first(value, ['amount_usd', 'amount', 'debit_usd', 'credit_usd']) === undefined
        ? null
        : numberValue(value, ['amount_usd', 'amount'], numberValue(value, ['debit_usd']) - numberValue(value, ['credit_usd'])),
    createdAt: optionalString(value, ['created_at', 'recorded_at']),
  }))

export const normalizeReconciliation = (raw: unknown): Reconciliation => {
  const value = objectValue(raw, 'reconciliation')
  const expectedCash = numberValue(value, ['expected_cash_usd'])
  const actualCash = numberValue(value, ['actual_cash_usd'])
  return {
    status: typeof value.ok === 'boolean'
      ? (value.ok ? 'OK' : 'ERROR')
      : stringValue(value, ['status'], 'UNKNOWN').toUpperCase(),
    checkedAt: optionalString(value, ['checked_at', 'created_at']),
    discrepancy: Math.abs(numberValue(
      value,
      ['discrepancy_usd', 'cash_discrepancy_usd', 'difference_usd'],
      expectedCash - actualCash,
    )),
    message: optionalString(value, ['details', 'message', 'reason']),
  }
}

export const normalizePilot = (raw: unknown): PilotStatus => {
  const value = objectValue(raw, 'pilot')
  const progress = isObject(value.progress) ? value.progress : value
  const runs = Array.isArray(value.runs) ? value.runs.filter(isObject) : []
  const latest = runs[0] ?? {}
  const validSessions = numberValue(progress, ['valid_sessions', 'completed_sessions', 'sessions'])
  return {
    status: stringValue(
      value,
      ['status'],
      validSessions > 0 || runs.length > 0 ? 'ACTIVE' : 'NOT_STARTED',
    ).toUpperCase(),
    validSessions,
    requiredSessions: numberValue(progress, ['required_sessions', 'target_sessions'], 5),
    observationSessions: numberValue(
      progress,
      ['observation_sessions', 'observations'],
      runs.filter((run) => run.kind === 'OBSERVATION_ONLY').length,
    ),
    nextRunAt: optionalString(value, ['next_run_at', 'next_scheduled_at']),
    lastDecision: optionalString(value, ['last_decision', 'decision'])
      ?? optionalString(latest, ['status', 'kind']),
  }
}

export const normalizeSystem = (raw: unknown): SystemStatus => {
  const value = objectValue(raw, 'system')
  const worker = isObject(value.worker) ? value.worker : {}
  return {
    tradingMode: stringValue(value, ['trading_mode'], 'unknown'),
    realTradingAllowed: booleanValue(value, ['real_trading_allowed']),
    workerState: stringValue(worker, ['state'], 'unknown').toUpperCase(),
    workerCheckedAt: optionalString(worker, ['checked_at']),
    workerLastOutcome: optionalString(worker, ['last_outcome']),
    version: stringValue(value, ['version'], 'unknown'),
  }
}

export async function fetchPaperSnapshot(token: string): Promise<PaperSnapshot> {
  const paths = [
    '/paper/account',
    '/paper/risk',
    '/paper/statistics',
    '/paper/positions',
    '/paper/orders',
    '/paper/account/ledger',
    '/paper/reconciliation',
    '/pilot',
    '/system/status',
  ] as const
  const results = await Promise.allSettled(paths.map((path) => fetchEndpoint(path, token)))
  const unauthorized = results.find(
    (result) => result.status === 'rejected' && result.reason instanceof OwnerAuthenticationError,
  )
  if (unauthorized) throw new OwnerAuthenticationError('Owner authentication is required.')

  const unavailable = paths.filter((_, index) => results[index].status === 'rejected')
  return {
    account: normalizeAccount(settledValue(results[0])),
    risk: normalizeRisk(settledValue(results[1])),
    statistics: normalizeStatistics(settledValue(results[2])),
    positions: normalizePositions(settledValue(results[3])),
    orders: normalizeOrders(settledValue(results[4])),
    ledger: normalizeLedger(settledValue(results[5])),
    reconciliation: normalizeReconciliation(settledValue(results[6])),
    pilot: normalizePilot(settledValue(results[7])),
    system: normalizeSystem(settledValue(results[8])),
    unavailable: [...unavailable],
  }
}
