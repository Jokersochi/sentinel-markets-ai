'use client'

import { useState } from 'react'

interface Alert {
  id: number
  symbol: string
  condition: 'above' | 'below'
  threshold: number
  enabled: boolean
}

export default function Alerts() {
  const [alerts, setAlerts] = useState<Alert[]>([
    { id: 1, symbol: 'BTC', condition: 'above', threshold: 100000, enabled: true },
    { id: 2, symbol: 'ETH', condition: 'below', threshold: 1500, enabled: true },
    { id: 3, symbol: 'SOL', condition: 'above', threshold: 200, enabled: false },
  ])
  const [newSymbol, setNewSymbol] = useState('')
  const [newCondition, setNewCondition] = useState<'above' | 'below'>('above')
  const [newThreshold, setNewThreshold] = useState('')
  const [formError, setFormError] = useState('')

  const addAlert = () => {
    const symbol = newSymbol.trim().toUpperCase()
    const threshold = Number(newThreshold)
    if (!symbol) {
      setFormError('Укажите тикер актива (например, BTC).')
      return
    }
    if (!Number.isFinite(threshold) || threshold <= 0) {
      setFormError('Порог цены должен быть положительным числом.')
      return
    }
    setFormError('')
    setAlerts((current) => [
      ...current,
      {
        id: Date.now(),
        symbol,
        condition: newCondition,
        threshold,
        enabled: true,
      },
    ])
    setNewSymbol('')
    setNewThreshold('')
  }

  const toggleAlert = (id: number) => {
    setAlerts((current) => current.map((a) => (a.id === id ? { ...a, enabled: !a.enabled } : a)))
  }

  const deleteAlert = (id: number) => {
    setAlerts((current) => current.filter((a) => a.id !== id))
  }

  return (
    <div style={{ padding: '2rem', maxWidth: '1200px', margin: '0 auto' }}>
      <h1 style={{ marginBottom: '0.75rem' }}>Ценовые алерты</h1>

      <section
        role="note"
        aria-label="Предупреждение о демо-режиме"
        style={{
          marginBottom: '1.5rem',
          padding: '1rem 1.25rem',
          borderRadius: '0.5rem',
          border: '1px solid #8a5b14',
          background: '#39280e',
          color: '#fde7b0',
        }}
      >
        <strong>ДЕМО-ПРЕДПРОСМОТР (локально, без сохранения):</strong> правила хранятся только
        в памяти текущей вкладки. Серверные уведомления не активны и сбрасываются при обновлении
        страницы.
      </section>

      <section
        aria-labelledby="create-alert-heading"
        style={{
          marginBottom: '2rem',
          padding: '1.5rem',
          background: '#1e293b',
          borderRadius: '0.5rem',
          border: '1px solid #334155',
        }}
      >
        <h2 id="create-alert-heading" style={{ fontSize: '1.15rem', marginBottom: '1rem' }}>
          Создать локальный алерт
        </h2>
        <div style={{ display: 'flex', gap: '0.75rem', alignItems: 'end', flexWrap: 'wrap' }}>
          <label htmlFor="alert-symbol" style={{ display: 'grid', gap: '0.35rem', fontSize: '0.875rem' }}>
            Тикер
            <input
              id="alert-symbol"
              placeholder="BTC"
              value={newSymbol}
              onChange={(e) => setNewSymbol(e.target.value)}
              style={{
                padding: '0.5rem 0.75rem',
                background: '#0f172a',
                border: '1px solid #334155',
                borderRadius: '0.375rem',
                color: '#ffffff',
              }}
            />
          </label>
          <label htmlFor="alert-condition" style={{ display: 'grid', gap: '0.35rem', fontSize: '0.875rem' }}>
            Условие
            <select
              id="alert-condition"
              value={newCondition}
              onChange={(e) => setNewCondition(e.target.value as 'above' | 'below')}
              style={{
                padding: '0.5rem 0.75rem',
                background: '#0f172a',
                border: '1px solid #334155',
                borderRadius: '0.375rem',
                color: '#ffffff',
              }}
            >
              <option value="above">Выше</option>
              <option value="below">Ниже</option>
            </select>
          </label>
          <label htmlFor="alert-threshold" style={{ display: 'grid', gap: '0.35rem', fontSize: '0.875rem' }}>
            Порог цены (USD)
            <input
              id="alert-threshold"
              type="number"
              min="0.0001"
              step="any"
              placeholder="100000"
              value={newThreshold}
              onChange={(e) => setNewThreshold(e.target.value)}
              style={{
                padding: '0.5rem 0.75rem',
                background: '#0f172a',
                border: '1px solid #334155',
                borderRadius: '0.375rem',
                color: '#ffffff',
              }}
            />
          </label>
          <button type="button" onClick={addAlert}>
            Добавить (демо)
          </button>
        </div>
        {formError && (
          <p role="alert" style={{ color: '#fecaca', marginTop: '0.75rem', fontSize: '0.875rem' }}>
            {formError}
          </p>
        )}
      </section>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
        {alerts.map((alert) => (
          <div
            key={alert.id}
            style={{
              display: 'flex',
              justifyContent: 'space-between',
              alignItems: 'center',
              gap: '1rem',
              flexWrap: 'wrap',
              padding: '1rem',
              background: '#1e293b',
              borderRadius: '0.5rem',
              border: '1px solid #334155',
              opacity: alert.enabled ? 1 : 0.6,
            }}
          >
            <div>
              <strong>{alert.symbol}</strong>{' '}
              {alert.condition === 'above' ? 'выше' : 'ниже'}{' '}
              ${alert.threshold.toLocaleString('en-US')}
              <span style={{ marginLeft: '0.75rem', fontSize: '0.75rem', color: '#fde7b0' }}>
                (локальное демо)
              </span>
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button
                type="button"
                onClick={() => toggleAlert(alert.id)}
                style={{
                  background: alert.enabled ? '#d97706' : '#059669',
                }}
              >
                {alert.enabled ? 'Пауза' : 'Включить'}
              </button>
              <button
                type="button"
                onClick={() => deleteAlert(alert.id)}
                style={{ background: '#dc2626' }}
              >
                Удалить
              </button>
            </div>
          </div>
        ))}
        {alerts.length === 0 && (
          <p style={{ color: '#94a3b8', textAlign: 'center' }}>Локальные демо-алерты не заданы</p>
        )}
      </div>
    </div>
  )
}
