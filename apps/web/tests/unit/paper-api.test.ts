import assert from 'node:assert/strict'
import { describe, it } from 'node:test'

import {
  normalizeAccount,
  normalizeLedger,
  normalizeOrders,
  normalizePilot,
  normalizePositions,
  normalizeReconciliation,
  normalizeRisk,
  normalizeStatistics,
  normalizeSystem,
} from '../../app/portfolio/paper-api'
import { PROFILE_DEFAULTS } from '../../app/portfolio/paper-types'

describe('paper-api normalizers', () => {
  it('normalizeAccount unwraps account envelope and falls back to profile defaults', () => {
    const wrapped = normalizeAccount({
      account: {
        profile_name: 'PAPER_CUSTOM',
        initial_capital_usd: 2500,
        cash_balance_usd: 1500.5,
        equity_usd: 2450.25,
        market_value_usd: 949.75,
      },
    })
    assert.deepEqual(wrapped, {
      profile: 'PAPER_CUSTOM',
      initialCapital: 2500,
      cash: 1500.5,
      equity: 2450.25,
      marketValue: 949.75,
    })

    const empty = normalizeAccount(null)
    assert.equal(empty.profile, PROFILE_DEFAULTS.profile)
    assert.equal(empty.initialCapital, PROFILE_DEFAULTS.initialCapital)
    assert.equal(empty.cash, 0)
    assert.equal(empty.equity, 0)
    assert.equal(empty.marketValue, 0)
  })

  it('normalizeRisk derives dailyLoss from negative daily_pnl and defaults realTradingAllowed false', () => {
    const risk = normalizeRisk({
      risk: {
        daily_pnl_usd: -42.5,
        drawdown_usd: -10,
        daily_stop_active: true,
        drawdown_kill_switch: false,
      },
    })
    assert.equal(risk.dailyLoss, 42.5)
    assert.equal(risk.drawdown, 0)
    assert.equal(risk.dailyStopActive, true)
    assert.equal(risk.drawdownKillSwitch, false)
    assert.equal(risk.realTradingAllowed, false)
    assert.equal(risk.dailyStop, PROFILE_DEFAULTS.dailyStop)
    assert.equal(risk.maxDrawdown, PROFILE_DEFAULTS.maxDrawdown)
    assert.equal(risk.maxPosition, PROFILE_DEFAULTS.maxPosition)
    assert.equal(risk.maxOpenPositions, PROFILE_DEFAULTS.maxOpenPositions)
  })

  it('normalizeStatistics preserves null metrics and calculates grossPnl fallback', () => {
    const stats = normalizeStatistics({
      statistics: {
        net_pnl_usd: 100,
        commissions_usd: 5,
        slippage_usd: 2,
        win_rate_percent: null,
        profit_factor: 'invalid',
        expectancy_usd: 12.5,
        closed_trade_count: 4,
      },
    })
    assert.equal(stats.grossPnl, 107)
    assert.equal(stats.netPnl, 100)
    assert.equal(stats.commissions, 5)
    assert.equal(stats.slippage, 2)
    assert.equal(stats.winRate, null)
    assert.equal(stats.profitFactor, null)
    assert.equal(stats.expectancy, 12.5)
    assert.equal(stats.closedTrades, 4)
  })

  it('normalizePositions handles missing market price as null and filters non-objects', () => {
    const positions = normalizePositions({
      positions: [
        'ignore-me',
        {
          position_id: 'pos-1',
          symbol: 'BTC',
          open_quantity: 0.01,
          average_cost_usd: 95000,
          market_value_usd: 950,
          unrealized_pnl_usd: 10,
        },
        {
          id: 'pos-2',
          symbol: 'ETH',
          quantity: 1,
          average_price: 3000,
          market_price_usd: 3100,
          market_value: 3100,
          unrealized_pnl: 100,
        },
      ],
    })
    assert.equal(positions.length, 2)
    assert.equal(positions[0]?.id, 'pos-1')
    assert.equal(positions[0]?.marketPrice, null)
    assert.equal(positions[1]?.marketPrice, 3100)
  })

  it('normalizeOrders and normalizeLedger handle alternate keys and empty inputs', () => {
    const orders = normalizeOrders({
      orders: [{ order_id: 'o-1', symbol: 'SOL', side: 'BUY', quantity: 2, status: 'FILLED', submitted_at: '2026-01-01T00:00:00Z' }],
    })
    assert.deepEqual(orders, [{
      id: 'o-1',
      symbol: 'SOL',
      side: 'BUY',
      quantity: 2,
      status: 'FILLED',
      createdAt: '2026-01-01T00:00:00Z',
    }])

    const ledger = normalizeLedger({
      entries: [
        { entry_id: 'l-1', entry_type: 'FILL', debit_usd: 20, credit_usd: 5, recorded_at: '2026-01-01T00:00:00Z' },
        { id: 'l-2', event: 'NOTE' },
      ],
    })
    assert.equal(ledger[0]?.amount, 15)
    assert.equal(ledger[1]?.amount, null)
    assert.deepEqual(normalizeOrders({}), [])
    assert.deepEqual(normalizeLedger(undefined), [])
  })

  it('normalizeReconciliation maps ok boolean and computes absolute discrepancy', () => {
    const ok = normalizeReconciliation({
      ok: true,
      expected_cash_usd: 1000,
      actual_cash_usd: 1000,
    })
    assert.equal(ok.status, 'OK')
    assert.equal(ok.discrepancy, 0)

    const mismatch = normalizeReconciliation({
      reconciliation: {
        ok: false,
        expected_cash_usd: 1000,
        actual_cash_usd: 1004.5,
        reason: 'drift detected',
      },
    })
    assert.equal(mismatch.status, 'ERROR')
    assert.equal(mismatch.discrepancy, 4.5)
    assert.equal(mismatch.message, 'drift detected')
  })

  it('normalizePilot counts observation runs and infers ACTIVE status', () => {
    const pilot = normalizePilot({
      pilot: {
        runs: [
          { kind: 'OBSERVATION_ONLY', status: 'SKIPPED' },
          { kind: 'SESSION', status: 'OK' },
        ],
        progress: { completed_sessions: 2, target_sessions: 5 },
      },
    })
    assert.equal(pilot.status, 'ACTIVE')
    assert.equal(pilot.validSessions, 2)
    assert.equal(pilot.requiredSessions, 5)
    assert.equal(pilot.observationSessions, 1)
    assert.equal(pilot.lastDecision, 'SKIPPED')

    const empty = normalizePilot({})
    assert.equal(empty.status, 'NOT_STARTED')
    assert.equal(empty.validSessions, 0)
  })

  it('normalizeSystem defaults tradingMode to unknown (fail-closed signal) and normalizes workerState', () => {
    const empty = normalizeSystem({})
    assert.equal(empty.tradingMode, 'unknown')
    assert.equal(empty.realTradingAllowed, false)
    assert.equal(empty.workerState, 'UNKNOWN')
    assert.equal(empty.version, 'unknown')

    const ready = normalizeSystem({
      system: {
        trading_mode: 'paper',
        real_trading_allowed: false,
        worker: { state: 'ready', checked_at: '2026-01-01T00:00:00Z', last_outcome: 'ok' },
        version: '1.2.3',
      },
    })
    assert.equal(ready.tradingMode, 'paper')
    assert.equal(ready.workerState, 'READY')
    assert.equal(ready.version, '1.2.3')
  })
})
