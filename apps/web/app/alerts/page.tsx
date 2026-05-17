'use client'

import { useState } from 'react'
import Link from 'next/link'

interface Alert {
  id: number
  symbol: string
  condition: string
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
  const [newCondition, setNewCondition] = useState('above')
  const [newThreshold, setNewThreshold] = useState('')

  const addAlert = () => {
    if (!newSymbol || !newThreshold) return
    setAlerts([...alerts, {
      id: Date.now(),
      symbol: newSymbol.toUpperCase(),
      condition: newCondition,
      threshold: parseFloat(newThreshold),
      enabled: true,
    }])
    setNewSymbol('')
    setNewThreshold('')
  }

  const toggleAlert = (id: number) => {
    setAlerts(alerts.map(a => a.id === id ? { ...a, enabled: !a.enabled } : a))
  }

  const deleteAlert = (id: number) => {
    setAlerts(alerts.filter(a => a.id !== id))
  }

  return (
    <main style={{ padding: '2rem', fontFamily: 'sans-serif', maxWidth: '1200px', margin: '0 auto' }}>
      <h1>Price Alerts</h1>
      <nav style={{ marginBottom: '2rem', display: 'flex', gap: '1rem' }}>
        <Link href="/dashboard" style={{ color: '#3b82f6' }}>Dashboard</Link>
        <Link href="/portfolio" style={{ color: '#3b82f6' }}>Portfolio</Link>
        <Link href="/alerts" style={{ color: '#3b82f6' }}>Alerts</Link>
        <Link href="/subscription" style={{ color: '#3b82f6' }}>Subscription</Link>
      </nav>

      <div style={{ marginBottom: '2rem', padding: '1.5rem', background: '#1e293b', borderRadius: '0.5rem', border: '1px solid #334155' }}>
        <h2>Create Alert</h2>
        <div style={{ display: 'flex', gap: '1rem', marginTop: '1rem', alignItems: 'center' }}>
          <input
            placeholder="Symbol (e.g. BTC)"
            value={newSymbol}
            onChange={e => setNewSymbol(e.target.value)}
            style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }}
          />
          <select
            value={newCondition}
            onChange={e => setNewCondition(e.target.value)}
            style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }}
          >
            <option value="above">Above</option>
            <option value="below">Below</option>
          </select>
          <input
            type="number"
            placeholder="Price threshold"
            value={newThreshold}
            onChange={e => setNewThreshold(e.target.value)}
            style={{ padding: '0.5rem', background: '#0f172a', border: '1px solid #334155', borderRadius: '0.25rem', color: 'white' }}
          />
          <button onClick={addAlert} style={{ padding: '0.5rem 1rem', background: '#3b82f6', color: 'white', border: 'none', borderRadius: '0.25rem', cursor: 'pointer' }}>
            Add Alert
          </button>
        </div>
      </div>

      <div style={{ display: 'flex', flexDirection: 'column', gap: '0.75rem' }}>
        {alerts.map(alert => (
          <div key={alert.id} style={{
            display: 'flex',
            justifyContent: 'space-between',
            alignItems: 'center',
            padding: '1rem',
            background: '#1e293b',
            borderRadius: '0.5rem',
            border: '1px solid #334155',
            opacity: alert.enabled ? 1 : 0.5,
          }}>
            <div>
              <strong>{alert.symbol}</strong> {alert.condition} ${alert.threshold.toLocaleString()}
            </div>
            <div style={{ display: 'flex', gap: '0.5rem' }}>
              <button onClick={() => toggleAlert(alert.id)} style={{
                padding: '0.25rem 0.75rem',
                background: alert.enabled ? '#f59e0b' : '#22c55e',
                color: 'white',
                border: 'none',
                borderRadius: '0.25rem',
                cursor: 'pointer',
              }}>
                {alert.enabled ? 'Pause' : 'Resume'}
              </button>
              <button onClick={() => deleteAlert(alert.id)} style={{
                padding: '0.25rem 0.75rem',
                background: '#ef4444',
                color: 'white',
                border: 'none',
                borderRadius: '0.25rem',
                cursor: 'pointer',
              }}>
                Delete
              </button>
            </div>
          </div>
        ))}
        {alerts.length === 0 && (
          <p style={{ color: '#64748b', textAlign: 'center' }}>No alerts configured</p>
        )}
      </div>
    </main>
  )
}
