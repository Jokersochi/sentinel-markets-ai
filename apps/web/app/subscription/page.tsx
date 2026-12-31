'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { ApiError, apiFetch } from '../../lib/api-client'
import { clearOwnerToken, readOwnerToken } from '../../lib/auth-session'

type SubscriptionPlan = 'free' | 'starter' | 'premium'

const PLAN_LABELS: Record<SubscriptionPlan, string> = {
  free: 'Free (бесплатный)',
  starter: 'Starter',
  premium: 'Premium',
}

export default function SubscriptionPage() {
  const [token, setToken] = useState('')
  const [authChecked, setAuthChecked] = useState(false)
  const [plan, setPlan] = useState<SubscriptionPlan>('free')
  const [userId, setUserId] = useState('')
  const [pending, setPending] = useState(false)
  const [result, setResult] = useState<unknown>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    setToken(readOwnerToken())
    setAuthChecked(true)
  }, [])

  const validateUserId = (): number | null => {
    const parsed = Number(userId.trim())
    if (!userId.trim() || !Number.isInteger(parsed) || parsed <= 0) {
      setError('Укажите корректный положительный числовой ID пользователя.')
      return null
    }
    return parsed
  }

  const handleApiError = (err: unknown, fallback: string) => {
    if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
      clearOwnerToken()
      setToken('')
      setError('Сессия владельца недействительна или истекла. Выполните вход в разделе «Портфель».')
      return
    }
    setError(err instanceof Error ? err.message : fallback)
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
    } catch (err) {
      handleApiError(err, 'Не удалось создать подписку.')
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
      handleApiError(err, 'Подписка не найдена.')
    } finally {
      setPending(false)
    }
  }

  return (
    <div style={{ padding: '2rem', maxWidth: '640px', margin: '0 auto' }}>
      <h1 style={{ marginBottom: '0.5rem' }}>Управление подпиской</h1>
      <p style={{ color: '#94a3b8', marginBottom: '1.5rem' }}>
        Доступно только владельцу (требуется активная Bearer-сессия).
      </p>

      {!authChecked ? (
        <p role="status" aria-live="polite">Проверка сессии…</p>
      ) : !token ? (
        <section
          role="status"
          aria-live="polite"
          style={{
            padding: '1.5rem',
            borderRadius: '0.5rem',
            border: '1px solid #8a5b14',
            background: '#39280e',
            color: '#fde7b0',
          }}
        >
          <h2 style={{ fontSize: '1.1rem', marginBottom: '0.5rem' }}>
            Требуется вход владельца
          </h2>
          <p style={{ marginBottom: '1rem' }}>
            Чтобы создавать или проверять подписки, сначала откройте защищённую сессию владельца.
          </p>
          <Link
            href="/portfolio"
            style={{
              display: 'inline-block',
              padding: '0.625rem 1rem',
              borderRadius: '0.375rem',
              background: '#2563eb',
              color: '#ffffff',
              textDecoration: 'none',
              fontWeight: 600,
            }}
          >
            Перейти ко входу в Портфель
          </Link>
        </section>
      ) : (
        <>
          <section
            style={{
              marginBottom: '1.5rem',
              padding: '1.5rem',
              background: '#1e293b',
              borderRadius: '0.5rem',
              border: '1px solid #334155',
            }}
          >
            <h2 style={{ fontSize: '1.15rem', marginBottom: '1rem' }}>Параметры подписки</h2>
            <div style={{ display: 'grid', gap: '1rem' }}>
              <label htmlFor="subscription-user-id" style={{ display: 'grid', gap: '0.375rem' }}>
                ID пользователя
                <input
                  id="subscription-user-id"
                  type="number"
                  min={1}
                  step={1}
                  value={userId}
                  onChange={(e) => setUserId(e.target.value)}
                  placeholder="Например, 1"
                  style={{
                    padding: '0.5rem 0.75rem',
                    background: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '0.375rem',
                    color: '#ffffff',
                  }}
                />
              </label>

              <label htmlFor="subscription-plan" style={{ display: 'grid', gap: '0.375rem' }}>
                Тарифный план
                <select
                  id="subscription-plan"
                  value={plan}
                  onChange={(e) => setPlan(e.target.value as SubscriptionPlan)}
                  style={{
                    padding: '0.5rem 0.75rem',
                    background: '#0f172a',
                    border: '1px solid #334155',
                    borderRadius: '0.375rem',
                    color: '#ffffff',
                  }}
                >
                  {(Object.keys(PLAN_LABELS) as SubscriptionPlan[]).map((value) => (
                    <option key={value} value={value}>
                      {PLAN_LABELS[value]}
                    </option>
                  ))}
                </select>
              </label>

              <div style={{ display: 'flex', gap: '0.75rem', flexWrap: 'wrap' }}>
                <button type="button" onClick={() => void handleSubscribe()} disabled={pending}>
                  {pending ? 'Выполняется…' : 'Оформить подписку'}
                </button>
                <button
                  type="button"
                  onClick={() => void checkSubscription()}
                  disabled={pending}
                  style={{ background: '#059669' }}
                >
                  Проверить статус
                </button>
              </div>
            </div>
          </section>

          {result !== null && (
            <section
              aria-label="Результат запроса"
              style={{
                background: '#1e293b',
                padding: '1rem',
                borderRadius: '0.5rem',
                border: '1px solid #334155',
                marginTop: '1rem',
                overflowX: 'auto',
              }}
            >
              <h2 style={{ fontSize: '1rem', marginBottom: '0.5rem' }}>Результат</h2>
              <pre>{JSON.stringify(result, null, 2)}</pre>
            </section>
          )}

          {error && (
            <div
              role="alert"
              style={{
                background: '#451a1a',
                border: '1px solid #991b1b',
                color: '#fecaca',
                padding: '1rem',
                borderRadius: '0.5rem',
                marginTop: '1rem',
              }}
            >
              Ошибка: {error}
            </div>
          )}
        </>
      )}
    </div>
  )
}
