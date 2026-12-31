'use client'

import Link from 'next/link'
import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, apiFetch } from '../../lib/api-client'
import { clearOwnerToken, readOwnerToken } from '../../lib/auth-session'
import {
  describeFeature,
  type EntitlementsSnapshot,
  fetchEntitlements,
} from '../../lib/market-api'
import styles from '../terminal.module.css'

type SubscriptionPlan = 'free' | 'starter' | 'premium'

const PLAN_LABELS: Record<SubscriptionPlan, string> = {
  free: 'Free (бесплатный)',
  starter: 'Starter',
  premium: 'Premium',
}

const formatUtc = (value: string | null): string => {
  if (!value) return 'Без срока истечения'
  const parsed = new Date(value)
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleString('ru-RU', { timeZone: 'UTC' }) + ' UTC'
}

export default function SubscriptionPage() {
  const [token, setToken] = useState('')
  const [authChecked, setAuthChecked] = useState(false)

  const [entitlements, setEntitlements] = useState<EntitlementsSnapshot | null>(null)
  const [entitlementsLoading, setEntitlementsLoading] = useState(false)
  const [entitlementsError, setEntitlementsError] = useState('')
  const entitlementsAbortRef = useRef<AbortController | null>(null)

  const [plan, setPlan] = useState<SubscriptionPlan>('free')
  const [userId, setUserId] = useState('')
  const [pending, setPending] = useState(false)
  const [result, setResult] = useState<unknown>(null)
  const [error, setError] = useState('')

  const handleApiError = useCallback((err: unknown, fallback: string, target: 'admin' | 'entitlements') => {
    if (err instanceof ApiError && err.status === 401) {
      clearOwnerToken()
      setToken('')
      setEntitlements(null)
      const msg = 'Сессия владельца недействительна или истекла. Выполните вход в разделе «Портфель».'
      setError(msg)
      setEntitlementsError(msg)
      return
    }
    const message = err instanceof Error ? err.message : fallback
    if (target === 'entitlements') {
      setEntitlementsError(message)
    } else {
      setError(message)
    }
  }, [])

  const loadEntitlements = useCallback(
    async (ownerToken: string) => {
      if (!ownerToken) {
        setEntitlements(null)
        return
      }
      entitlementsAbortRef.current?.abort()
      const controller = new AbortController()
      entitlementsAbortRef.current = controller
      setEntitlementsLoading(true)
      setEntitlementsError('')
      try {
        const data = await fetchEntitlements(ownerToken, controller.signal)
        if (entitlementsAbortRef.current !== controller) return
        setEntitlements(data)
      } catch (err) {
        if (controller.signal.aborted || entitlementsAbortRef.current !== controller) return
        if (err instanceof DOMException && err.name === 'AbortError') return
        handleApiError(err, 'Не удалось загрузить права доступа.', 'entitlements')
      } finally {
        if (entitlementsAbortRef.current === controller) {
          setEntitlementsLoading(false)
          entitlementsAbortRef.current = null
        }
      }
    },
    [handleApiError],
  )

  useEffect(() => {
    const stored = readOwnerToken()
    setToken(stored)
    setAuthChecked(true)
    if (stored) {
      void loadEntitlements(stored)
    }
    return () => {
      const active = entitlementsAbortRef.current
      entitlementsAbortRef.current = null
      active?.abort()
    }
  }, [loadEntitlements])

  const validateUserId = (): number | null => {
    const parsed = Number(userId.trim())
    if (!userId.trim() || !Number.isInteger(parsed) || parsed <= 0) {
      setError('Укажите корректный положительный числовой ID пользователя.')
      return null
    }
    return parsed
  }

  const handleSubscribe = async () => {
    if (!token) return
    const validUserId = validateUserId()
    if (validUserId === null) return

    setPending(true)
    setError('')
    setResult(null)
    try {
      const data = await apiFetch<unknown>('/api/v1/subscription', {
        method: 'POST',
        params: { plan, user_id: validUserId },
        token,
      })
      setResult(data)
      await loadEntitlements(token)
    } catch (err) {
      handleApiError(err, 'Не удалось создать подписку.', 'admin')
    } finally {
      setPending(false)
    }
  }

  const checkSubscription = async () => {
    if (!token) return
    const validUserId = validateUserId()
    if (validUserId === null) return

    setPending(true)
    setError('')
    setResult(null)
    try {
      const data = await apiFetch<unknown>(`/api/v1/subscription/${validUserId}`, {
        token,
      })
      setResult(data)
    } catch (err) {
      handleApiError(err, 'Подписка не найдена.', 'admin')
    } finally {
      setPending(false)
    }
  }

  return (
    <div className={`${styles.container} ${styles.narrow}`}>
      <header className={styles.hero}>
        <h1>Управление подпиской</h1>
        <p className={styles.subtitle}>
          Серверные права доступа (<code>/api/v1/entitlements</code>) и администрирование подписок
          владельцем.
        </p>
      </header>

      {!authChecked ? (
        <p role="status" className={styles.muted}>
          Проверка сессии…
        </p>
      ) : !token ? (
        <section role="status" className={styles.notice}>
          <h2>Требуется вход владельца</h2>
          <p>
            Чтобы просматривать доступные возможности и управлять подписками, сначала откройте
            защищённую сессию владельца.
          </p>
          <div>
            <Link href="/portfolio" className={styles.linkButton}>
              Перейти ко входу в Портфель
            </Link>
          </div>
        </section>
      ) : (
        <>
          <section className={styles.section} aria-labelledby="entitlements-heading">
            <div className={styles.sectionHeader}>
              <h2 id="entitlements-heading">Доступные возможности</h2>
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={() => void loadEntitlements(token)}
                disabled={entitlementsLoading}
              >
                Обновить доступ
              </button>
            </div>

            {entitlementsLoading && !entitlements ? (
              <p role="status" className={styles.muted}>
                Загрузка прав доступа…
              </p>
            ) : entitlementsError ? (
              <div role="alert" className={styles.alert}>
                <span>{entitlementsError}</span>
              </div>
            ) : entitlements ? (
              <article className={styles.card}>
                <div className={styles.badgeRow}>
                  <span className={`${styles.badge} ${styles.badgePositive}`}>
                    План: {entitlements.plan}
                  </span>
                  <span className={`${styles.badge} ${styles.badgeNeutral}`}>
                    Статус: {entitlements.status}
                  </span>
                </div>
                <p className={styles.meta}>
                  Истекает: {formatUtc(entitlements.expiresAt)} · Обновлено:{' '}
                  {formatUtc(entitlements.asOf)}
                </p>
                <div>
                  <h3>Открытые функции</h3>
                  <ul className={styles.list}>
                    {entitlements.features.map((feature) => (
                      <li key={feature}>{describeFeature(feature)}</li>
                    ))}
                  </ul>
                </div>
              </article>
            ) : null}
          </section>

          <section className={styles.section} aria-labelledby="admin-subscription-heading">
            <h2 id="admin-subscription-heading">Администрирование подписок пользователей</h2>
            <article className={styles.card}>
              <div className={styles.field}>
                <label htmlFor="subscription-user-id">ID пользователя</label>
                <input
                  id="subscription-user-id"
                  type="number"
                  min={1}
                  step={1}
                  value={userId}
                  onChange={(e) => setUserId(e.target.value)}
                  placeholder="Например, 1"
                  className={styles.select}
                />
              </div>

              <div className={styles.field}>
                <label htmlFor="subscription-plan">Тарифный план</label>
                <select
                  id="subscription-plan"
                  value={plan}
                  onChange={(e) => setPlan(e.target.value as SubscriptionPlan)}
                  className={styles.select}
                >
                  {(Object.keys(PLAN_LABELS) as SubscriptionPlan[]).map((value) => (
                    <option key={value} value={value}>
                      {PLAN_LABELS[value]}
                    </option>
                  ))}
                </select>
              </div>

              <div className={styles.cardFooter}>
                <button type="button" onClick={() => void handleSubscribe()} disabled={pending}>
                  {pending ? 'Выполняется…' : 'Оформить подписку'}
                </button>
                <button
                  type="button"
                  onClick={() => void checkSubscription()}
                  disabled={pending}
                  className={styles.secondaryButton}
                >
                  Проверить статус
                </button>
              </div>
            </article>

            {result !== null && (
              <article className={styles.card}>
                <h3>Результат</h3>
                <pre style={{ overflowX: 'auto' }}>{JSON.stringify(result, null, 2)}</pre>
              </article>
            )}

            {error && (
              <div role="alert" className={styles.alert}>
                <span>Ошибка: {error}</span>
              </div>
            )}
          </section>
        </>
      )}
    </div>
  )
}
