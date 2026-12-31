'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'

import { clearOwnerToken, readOwnerToken, writeOwnerToken } from '../../lib/auth-session'
import {
  createPaperOrder,
  fetchPaperSnapshot,
  loginOwner,
  OwnerAuthenticationError,
  OwnerLoginError,
} from './paper-api'
import { DataState, PaperSnapshot, PROFILE_DEFAULTS } from './paper-types'
import styles from './portfolio.module.css'

const money = (value: number): string =>
  new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: 'USD',
    minimumFractionDigits: 2,
  }).format(value)

const metric = (value: number | null, suffix = ''): string =>
  value === null ? 'Недостаточно данных' : `${value.toFixed(2)}${suffix}`

const dateTime = (value: string | null): string => {
  if (!value) return 'Не запланировано'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleString('ru-RU', { timeZone: 'Europe/Moscow' })
}

function StateNotice({ state, onRetry }: { state: DataState; onRetry: () => void }) {
  if (state === 'loading') {
    return (
      <div className={styles.notice} role="status" aria-live="polite">
        <span className={styles.spinner} aria-hidden="true" />
        Получаем подтверждённые данные paper-счёта…
      </div>
    )
  }
  if (state === 'degraded') {
    return (
      <div className={`${styles.notice} ${styles.warning}`} role="alert">
        Часть сервисов недоступна. Недоступные показатели отмечены ниже.
        <button className={styles.textButton} type="button" onClick={onRetry}>
          Повторить
        </button>
      </div>
    )
  }
  return null
}

function LimitBar({ label, value, limit }: { label: string; value: number; limit: number }) {
  const percent = limit > 0 ? Math.min(100, Math.max(0, (value / limit) * 100)) : 0
  const level = percent >= 100 ? styles.dangerFill : percent >= 75 ? styles.warningFill : styles.safeFill
  return (
    <div className={styles.limit}>
      <div className={styles.limitHeader}>
        <span>{label}</span>
        <strong>{money(value)} / {money(limit)}</strong>
      </div>
      <div
        className={styles.track}
        role="progressbar"
        aria-label={label}
        aria-valuemin={0}
        aria-valuemax={limit}
        aria-valuenow={Math.min(value, limit)}
        aria-valuetext={`${money(value)} из ${money(limit)}`}
      >
        <span className={`${styles.fill} ${level}`} style={{ width: `${percent}%` }} />
      </div>
      <small>{percent >= 100 ? 'Лимит достигнут — увеличение риска заблокировано' : `${percent.toFixed(0)}% лимита использовано`}</small>
    </div>
  )
}

function EmptyState({ children }: { children: React.ReactNode }) {
  return <p className={styles.empty}>{children}</p>
}

export default function PaperDashboard() {
  const [token, setToken] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [loginError, setLoginError] = useState('')
  const [loginPending, setLoginPending] = useState(false)
  const [orderSymbol, setOrderSymbol] = useState('BTC')
  const [orderSide, setOrderSide] = useState<'BUY' | 'SELL'>('BUY')
  const [orderQuantity, setOrderQuantity] = useState('0.0005')
  const [orderPending, setOrderPending] = useState(false)
  const [orderMessage, setOrderMessage] = useState('')
  const [state, setState] = useState<DataState>('idle')
  const [snapshot, setSnapshot] = useState<PaperSnapshot | null>(null)

  const load = useCallback(async (ownerToken: string) => {
    if (!ownerToken) {
      setState('unauthorized')
      setSnapshot(null)
      return
    }
    setState('loading')
    try {
      const next = await fetchPaperSnapshot(ownerToken)
      setSnapshot(next)
      setState(next.unavailable.length ? 'degraded' : 'ready')
    } catch (error) {
      setSnapshot(null)
      setState(error instanceof OwnerAuthenticationError ? 'unauthorized' : 'degraded')
    }
  }, [])

  useEffect(() => {
    const stored = readOwnerToken()
    setToken(stored)
    void load(stored)
  }, [load])

  useEffect(() => {
    if (!token) return
    const timer = window.setInterval(() => void load(token), 30_000)
    return () => window.clearInterval(timer)
  }, [load, token])

  const authenticate = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setLoginPending(true)
    setLoginError('')
    try {
      const nextToken = await loginOwner(email.trim(), password)
      writeOwnerToken(nextToken)
      setToken(nextToken)
      setPassword('')
      await load(nextToken)
    } catch (error) {
      setLoginError(error instanceof OwnerLoginError ? error.message : 'Не удалось выполнить вход.')
    } finally {
      setLoginPending(false)
    }
  }

  const forgetToken = () => {
    clearOwnerToken()
    setToken('')
    setSnapshot(null)
    setState('unauthorized')
  }

  const submitPaperOrder = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const parsedQuantity = Number(orderQuantity)
    if (!Number.isFinite(parsedQuantity) || parsedQuantity <= 0) {
      setOrderMessage('Количество должно быть положительным числом.')
      return
    }
    setOrderPending(true)
    setOrderMessage('')
    try {
      const order = await createPaperOrder(token, {
        symbol: orderSymbol.trim().toUpperCase(),
        side: orderSide,
        quantity: parsedQuantity,
      })
      setOrderMessage(
        order.status === 'FILLED'
          ? `PAPER ${order.side} ${order.symbol} исполнена.`
          : `PAPER-заявка ${order.status}: серверный risk engine не разрешил исполнение.`,
      )
      await load(token)
    } catch (error) {
      setOrderMessage(
        error instanceof Error ? error.message : 'Не удалось отправить PAPER-заявку.',
      )
    } finally {
      setOrderPending(false)
    }
  }

  const unsafeServer = snapshot?.risk.realTradingAllowed === true
    || snapshot?.system.realTradingAllowed === true
    || (snapshot !== null && snapshot.system.tradingMode !== 'paper' && snapshot.system.tradingMode !== 'unknown')
  const unverifiedMode = !unsafeServer && snapshot !== null && snapshot.system.tradingMode === 'unknown'
  const account = snapshot?.account
  const risk = snapshot?.risk
  const statistics = snapshot?.statistics
  const buyBlocked = orderSide === 'BUY'
    && Boolean(risk?.dailyStopActive || risk?.drawdownKillSwitch)
  const bannerClassName = [
    styles.safetyBanner,
    unsafeServer ? styles.safetyError : unverifiedMode ? styles.safetyUnverified : '',
  ].filter(Boolean).join(' ')
  const bannerTitle = unsafeServer
    ? 'ОШИБКА КОНФИГУРАЦИИ'
    : unverifiedMode
      ? 'РЕЖИМ НЕ ПОДТВЕРЖДЁН'
      : 'PAPER ONLY'
  const bannerDescription = unsafeServer
    ? 'Сервер сообщил о доступности real trading. Операции не выполняются.'
    : unverifiedMode
      ? 'Сервер не подтвердил режим paper. Отправка заявок заблокирована до проверки.'
      : 'Реальные деньги и брокерские заявки отключены'

  return (
    <div className={styles.page}>
      <section className={bannerClassName} aria-label="Режим торговли">
        <div>
          <span className={styles.lockIcon} aria-hidden="true">●</span>
          <strong>{bannerTitle}</strong>
          <span>{bannerDescription}</span>
        </div>
        {snapshot && <span className={`${styles.workerBadge} ${snapshot.system.workerState === 'READY' ? styles.workerReady : styles.workerDegraded}`}>Worker: {snapshot.system.workerState}</span>}
        {token && <button type="button" className={styles.secondaryButton} onClick={forgetToken}>Завершить сессию</button>}
      </section>

      <header className={styles.hero}>
        <div>
          <p className={styles.eyebrow}>Личный виртуальный контур</p>
          <h1>Paper-портфель</h1>
          <p>Фактические позиции, риск и журнал. Автообновление каждые 30 секунд.</p>
        </div>
      </header>

      {state === 'unauthorized' && (
        <section className={styles.authCard} aria-labelledby="owner-auth-title">
          <div>
            <p className={styles.eyebrow}>Owner-only</p>
            <h2 id="owner-auth-title">Подключите защищённую сессию</h2>
            <p>После входа защищённая сессия хранится только в текущей вкладке. Пароль не сохраняется.</p>
          </div>
          <form onSubmit={authenticate} className={styles.authForm}>
            <label htmlFor="owner-email">Почта владельца</label>
            <input
              id="owner-email"
              type="email"
              autoComplete="username"
              value={email}
              onChange={(event) => setEmail(event.target.value)}
              required
            />
            <label htmlFor="owner-password">Пароль</label>
            <input
              id="owner-password"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(event) => setPassword(event.target.value)}
              minLength={8}
              required
            />
            {loginError && <p className={styles.formError} role="alert">{loginError}</p>}
            <button type="submit" disabled={loginPending}>
              {loginPending ? 'Проверяем…' : 'Открыть paper-данные'}
            </button>
          </form>
        </section>
      )}

      <StateNotice state={state} onRetry={() => void load(token)} />

      {snapshot && (
        <>
          <section className={styles.summaryGrid} aria-label="Состояние paper-счёта">
            <article className={styles.primaryCard}>
              <span>Equity</span>
              <strong>{money(account?.equity ?? 0)}</strong>
              <small>Стартовый капитал {money(account?.initialCapital ?? PROFILE_DEFAULTS.initialCapital)}</small>
            </article>
            <article className={styles.card}>
              <span>Доступные средства</span>
              <strong>{money(account?.cash ?? 0)}</strong>
              <small>Рыночная стоимость {money(account?.marketValue ?? 0)}</small>
            </article>
            <article className={styles.card}>
              <span>Net P&amp;L</span>
              <strong className={(statistics?.netPnl ?? 0) < 0 ? styles.negative : styles.neutral}>{money(statistics?.netPnl ?? 0)}</strong>
              <small>После комиссий и проскальзывания</small>
            </article>
            <article className={styles.card}>
              <span>Профиль</span>
              <strong className={styles.profile}>{account?.profile ?? PROFILE_DEFAULTS.profile}</strong>
              <small>До 3 позиций, без short и плеча</small>
            </article>
          </section>

          <section className={styles.twoColumn}>
            <article className={styles.panel}>
              <div className={styles.panelHeading}>
                <div><p className={styles.eyebrow}>Risk engine</p><h2>Лимиты риска</h2></div>
                <span className={`${styles.badge} ${(risk?.dailyStopActive || risk?.drawdownKillSwitch) ? styles.blockedBadge : styles.okBadge}`}>
                  {(risk?.dailyStopActive || risk?.drawdownKillSwitch) ? 'REDUCE ONLY' : 'В НОРМЕ'}
                </span>
              </div>
              <LimitBar label="Дневной убыток" value={risk?.dailyLoss ?? 0} limit={risk?.dailyStop ?? PROFILE_DEFAULTS.dailyStop} />
              <LimitBar label="Общая просадка" value={risk?.drawdown ?? 0} limit={risk?.maxDrawdown ?? PROFILE_DEFAULTS.maxDrawdown} />
              <div className={styles.ruleGrid}>
                <span>Одна позиция<strong>{money(risk?.maxPosition ?? PROFILE_DEFAULTS.maxPosition)}</strong></span>
                <span>Открытых позиций<strong>{snapshot.positions.length} / {risk?.maxOpenPositions ?? PROFILE_DEFAULTS.maxOpenPositions}</strong></span>
              </div>
            </article>

            <article className={styles.panel}>
              <div className={styles.panelHeading}>
                <div><p className={styles.eyebrow}>Ежедневный пилот</p><h2>{snapshot.pilot.status}</h2></div>
                <span className={styles.badge}>READ ONLY</span>
              </div>
              <div className={styles.pilotNumber}>{snapshot.pilot.validSessions} <span>/ {snapshot.pilot.requiredSessions} корректных сессий</span></div>
              <p>Наблюдений вне окна: <strong>{snapshot.pilot.observationSessions}</strong></p>
              <dl className={styles.details}>
                <div><dt>Следующий запуск</dt><dd>{dateTime(snapshot.pilot.nextRunAt)} MSK</dd></div>
                <div><dt>Последнее решение</dt><dd>{snapshot.pilot.lastDecision ?? 'Решений пока нет'}</dd></div>
                <div><dt>Worker heartbeat</dt><dd>{dateTime(snapshot.system.workerCheckedAt)} MSK</dd></div>
              </dl>
            </article>
          </section>

          <section className={styles.panel} aria-labelledby="paper-ticket-title">
            <div className={styles.panelHeading}>
              <div>
                <p className={styles.eyebrow}>Server-side execution</p>
                <h2 id="paper-ticket-title">PAPER-ticket</h2>
              </div>
              <span className={`${styles.badge} ${styles.okBadge}`}>PAPER ONLY</span>
            </div>
            <p className={styles.ticketHelp}>
              Цена берётся только с сервера. Перед виртуальным исполнением сервер проверит дневной
              стоп, drawdown, лимит $200, доступный cash и максимум три позиции.
            </p>
            <form className={styles.orderTicket} onSubmit={submitPaperOrder}>
              <label>
                Инструмент
                <input
                  name="symbol"
                  value={orderSymbol}
                  onChange={(event) => setOrderSymbol(event.target.value)}
                  pattern="[A-Za-z0-9._-]+"
                  maxLength={32}
                  required
                />
              </label>
              <label>
                Сторона
                <select
                  name="side"
                  value={orderSide}
                  onChange={(event) => setOrderSide(event.target.value as 'BUY' | 'SELL')}
                >
                  <option value="BUY">BUY — увеличить позицию</option>
                  <option value="SELL">SELL — только сократить позицию</option>
                </select>
              </label>
              <label>
                Количество
                <input
                  name="quantity"
                  type="number"
                  min="0.0000000001"
                  step="any"
                  value={orderQuantity}
                  onChange={(event) => setOrderQuantity(event.target.value)}
                  required
                />
              </label>
              <button type="submit" disabled={orderPending || unsafeServer || unverifiedMode || buyBlocked}>
                {orderPending ? 'Проверяем risk engine…' : `Отправить PAPER ${orderSide}`}
              </button>
            </form>
            {buyBlocked && (
              <p className={styles.formError} role="alert">
                BUY заблокирован лимитом риска. Разрешён только reduce-only SELL.
              </p>
            )}
            {orderMessage && <p className={styles.ticketStatus} role="status">{orderMessage}</p>}
          </section>

          <section className={styles.panel} aria-labelledby="positions-title">
            <div className={styles.panelHeading}><div><p className={styles.eyebrow}>Фактические данные</p><h2 id="positions-title">Открытые позиции</h2></div><span>{snapshot.positions.length}</span></div>
            {snapshot.positions.length === 0 ? <EmptyState>Открытых paper-позиций нет. Это нормальное состояние, если стратегия выбрала HOLD.</EmptyState> : (
              <div
                className={styles.tableScroll}
                role="region"
                aria-label="Таблица открытых позиций"
                tabIndex={0}
              ><table><thead><tr><th>Инструмент</th><th>Количество</th><th>Средняя цена</th><th>Рыночная цена</th><th>Стоимость</th><th>Unrealized P&amp;L</th></tr></thead><tbody>
                {snapshot.positions.map((position) => <tr key={position.id}><td><strong>{position.symbol}</strong></td><td>{position.quantity}</td><td>{money(position.averagePrice)}</td><td>{position.marketPrice === null ? 'Нет отметки' : money(position.marketPrice)}</td><td>{money(position.marketValue)}</td><td className={position.unrealizedPnl < 0 ? styles.negative : styles.neutral}>{money(position.unrealizedPnl)}</td></tr>)}
              </tbody></table></div>
            )}
          </section>

          <section className={styles.twoColumn}>
            <article className={styles.panel}>
              <div className={styles.panelHeading}><div><p className={styles.eyebrow}>Execution</p><h2>Paper-заявки</h2></div><span>{snapshot.orders.length}</span></div>
              {snapshot.orders.length === 0 ? <EmptyState>Paper-заявок пока нет. Реальные заявки в приложении отсутствуют.</EmptyState> : (
                <ul className={styles.activityList}>{snapshot.orders.slice(0, 8).map((order) => <li key={order.id}><div><strong>{order.side} {order.symbol}</strong><span>{order.quantity} · {order.status}</span></div><time>{dateTime(order.createdAt)}</time></li>)}</ul>
              )}
            </article>
            <article className={styles.panel}>
              <div className={styles.panelHeading}><div><p className={styles.eyebrow}>Audit</p><h2>Reconciliation</h2></div><span className={`${styles.badge} ${snapshot.reconciliation.status === 'OK' ? styles.okBadge : styles.blockedBadge}`}>{snapshot.reconciliation.status}</span></div>
              <dl className={styles.details}>
                <div><dt>Расхождение</dt><dd>{money(snapshot.reconciliation.discrepancy)}</dd></div>
                <div><dt>Последняя проверка</dt><dd>{dateTime(snapshot.reconciliation.checkedAt)}</dd></div>
              </dl>
              <p>{snapshot.reconciliation.message ?? 'Дополнительных сообщений нет.'}</p>
            </article>
          </section>

          <section className={styles.twoColumn}>
            <article className={styles.panel}>
              <div className={styles.panelHeading}><div><p className={styles.eyebrow}>После издержек</p><h2>Статистика</h2></div></div>
              <dl className={styles.metricGrid}>
                <div><dt>Gross P&amp;L</dt><dd>{money(statistics?.grossPnl ?? 0)}</dd></div>
                <div><dt>Realized</dt><dd>{money(statistics?.realizedPnl ?? 0)}</dd></div>
                <div><dt>Unrealized</dt><dd>{money(statistics?.unrealizedPnl ?? 0)}</dd></div>
                <div><dt>Комиссии</dt><dd>{money(statistics?.commissions ?? 0)}</dd></div>
                <div><dt>Проскальзывание</dt><dd>{money(statistics?.slippage ?? 0)}</dd></div>
                <div><dt>Закрытые сделки</dt><dd>{statistics?.closedTrades ?? 0}</dd></div>
                <div><dt>Win rate</dt><dd>{metric(statistics?.winRate ?? null, '%')}</dd></div>
                <div><dt>Profit factor</dt><dd>{metric(statistics?.profitFactor ?? null)}</dd></div>
              </dl>
            </article>
            <article className={styles.panel}>
              <div className={styles.panelHeading}><div><p className={styles.eyebrow}>Неизменяемый журнал</p><h2>Trust Ledger</h2></div><span>{snapshot.ledger.length}</span></div>
              {snapshot.ledger.length === 0 ? <EmptyState>Записей пока нет. Журнал появится после первого paper-события.</EmptyState> : (
                <ul className={styles.activityList}>{snapshot.ledger.slice(0, 8).map((entry) => <li key={entry.id}><div><strong>{entry.event}</strong>{entry.amount !== null && <span>{money(entry.amount)}</span>}</div><time>{dateTime(entry.createdAt)}</time></li>)}</ul>
              )}
            </article>
          </section>

          {snapshot.unavailable.length > 0 && <p className={styles.degradedDetail} role="status">Не удалось получить: {snapshot.unavailable.join(', ')}. Для этих разделов показано безопасное пустое состояние, а не оценочные данные.</p>}
        </>
      )}
    </div>
  )
}
