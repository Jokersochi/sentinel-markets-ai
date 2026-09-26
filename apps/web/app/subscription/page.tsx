'use client'

import { useState } from 'react'
import axios from 'axios'

export default function SubscriptionPage() {
  const [plan, setPlan] = useState('basic')
  const [userId, setUserId] = useState('')
  const [result, setResult] = useState<unknown>(null)
  const [error, setError] = useState('')

  const handleSubscribe = async () => {
    try {
      setError('')
      const response = await axios.post('/api/v1/subscription', null, {
        params: { plan, user_id: userId }
      })
      setResult(response.data)
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) && typeof err.response?.data?.detail === 'string'
        ? err.response.data.detail
        : 'Subscription failed'
      setError(detail)
    }
  }

  const checkSubscription = async () => {
    try {
      setError('')
      const response = await axios.get(`/api/v1/subscription/${userId}`)
      setResult(response.data)
    } catch (err: unknown) {
      const detail = axios.isAxiosError(err) && typeof err.response?.data?.detail === 'string'
        ? err.response.data.detail
        : 'Not found'
      setError(detail)
    }
  }

  return (
    <main style={{ padding: '2rem', fontFamily: 'sans-serif', maxWidth: '600px', margin: '0 auto' }}>
      <h1>Subscription Management</h1>
      
      <div style={{ marginBottom: '2rem' }}>
        <h2>Create Subscription</h2>
        <div style={{ marginBottom: '1rem' }}>
          <label>User ID: </label>
          <input 
            type="number" 
            value={userId} 
            onChange={(e) => setUserId(e.target.value)}
            style={{ padding: '0.5rem', marginLeft: '0.5rem' }}
          />
        </div>
        <div style={{ marginBottom: '1rem' }}>
          <label>Plan: </label>
          <select 
            value={plan} 
            onChange={(e) => setPlan(e.target.value)}
            style={{ padding: '0.5rem', marginLeft: '0.5rem' }}
          >
            <option value="basic">Basic</option>
            <option value="premium">Premium</option>
            <option value="pro">Pro</option>
          </select>
        </div>
        <button 
          onClick={handleSubscribe}
          style={{
            background: '#3b82f6',
            color: 'white',
            border: 'none',
            padding: '0.75rem 1.5rem',
            borderRadius: '0.375rem',
            cursor: 'pointer',
            fontSize: '1rem'
          }}
        >
          Subscribe
        </button>
      </div>

      <div style={{ marginBottom: '2rem' }}>
        <h2>Check Subscription</h2>
        <button 
          onClick={checkSubscription}
          style={{
            background: '#10b981',
            color: 'white',
            border: 'none',
            padding: '0.75rem 1.5rem',
            borderRadius: '0.375rem',
            cursor: 'pointer',
            fontSize: '1rem'
          }}
        >
          Check Status
        </button>
      </div>

      {result !== null && (
        <div style={{ 
          background: '#1e293b', 
          padding: '1rem', 
          borderRadius: '0.5rem',
          marginTop: '1rem'
        }}>
          <h3>Result:</h3>
          <pre>{JSON.stringify(result, null, 2)}</pre>
        </div>
      )}

      {error && (
        <div style={{ 
          background: '#dc2626', 
          color: 'white',
          padding: '1rem', 
          borderRadius: '0.5rem',
          marginTop: '1rem'
        }}>
          Error: {error}
        </div>
      )}
    </main>
  )
}
