export type DataState = 'idle' | 'loading' | 'ready' | 'degraded' | 'unauthorized'

export interface PaperAccount {
  profile: string
  initialCapital: number
  cash: number
  equity: number
  marketValue: number
}

export interface PaperRisk {
  dailyStop: number
  maxDrawdown: number
  maxPosition: number
  maxOpenPositions: number
  dailyLoss: number
  drawdown: number
  dailyStopActive: boolean
  drawdownKillSwitch: boolean
  realTradingAllowed: boolean
}

export interface PaperStatistics {
  grossPnl: number
  netPnl: number
  realizedPnl: number
  unrealizedPnl: number
  commissions: number
  slippage: number
  winRate: number | null
  profitFactor: number | null
  expectancy: number | null
  closedTrades: number
}

export interface PaperPosition {
  id: string
  symbol: string
  quantity: number
  averagePrice: number
  marketPrice: number | null
  marketValue: number
  unrealizedPnl: number
}

export interface PaperOrder {
  id: string
  symbol: string
  side: string
  quantity: number
  status: string
  createdAt: string | null
}

export interface LedgerEntry {
  id: string
  event: string
  amount: number | null
  createdAt: string | null
}

export interface Reconciliation {
  status: string
  checkedAt: string | null
  discrepancy: number
  message: string | null
}

export interface PilotStatus {
  status: string
  validSessions: number
  requiredSessions: number
  observationSessions: number
  nextRunAt: string | null
  lastDecision: string | null
}

export interface SystemStatus {
  tradingMode: string
  realTradingAllowed: boolean
  workerState: string
  workerCheckedAt: string | null
  workerLastOutcome: string | null
  version: string
}

export interface PaperSnapshot {
  account: PaperAccount
  risk: PaperRisk
  statistics: PaperStatistics
  positions: PaperPosition[]
  orders: PaperOrder[]
  ledger: LedgerEntry[]
  reconciliation: Reconciliation
  pilot: PilotStatus
  system: SystemStatus
  unavailable: string[]
}

export const PROFILE_DEFAULTS = {
  profile: 'PAPER_AGGRESSIVE_1000',
  initialCapital: 1000,
  dailyStop: 100,
  maxDrawdown: 150,
  maxPosition: 200,
  maxOpenPositions: 3,
} as const
