import assert from 'node:assert/strict'
import { afterEach, describe, it } from 'node:test'

import {
  ApiError,
  apiFetch,
  extractApiErrorCode,
  extractApiErrorMessage,
} from '../../lib/api-client'

const originalFetch = globalThis.fetch

afterEach(() => {
  globalThis.fetch = originalFetch
})

describe('api-client helpers', () => {
  it('extractApiErrorMessage and extractApiErrorCode read backend ErrorEnvelope', () => {
    const envelope = {
      error: {
        code: 'validation_error',
        message: 'Request validation failed',
        detail: [],
      },
    }
    assert.equal(extractApiErrorCode(envelope), 'validation_error')
    assert.equal(extractApiErrorMessage(envelope, 'fallback'), 'Request validation failed')
  })

  it('extractApiErrorMessage falls back through detail, message, error string, and default', () => {
    assert.equal(extractApiErrorMessage({ detail: 'Unsupported symbol' }, 'fallback'), 'Unsupported symbol')
    assert.equal(extractApiErrorMessage({ message: 'Bad request' }, 'fallback'), 'Bad request')
    assert.equal(extractApiErrorMessage({ error: 'Boom' }, 'fallback'), 'Boom')
    assert.equal(extractApiErrorMessage(null, 'fallback'), 'fallback')
    assert.equal(extractApiErrorCode({ detail: 'x' }), null)
  })

  it('apiFetch injects Bearer token, appends query params, and returns parsed JSON', async () => {
    let seenUrl = ''
    let seenAuth = ''
    globalThis.fetch = (async (input: RequestInfo | URL, init?: RequestInit) => {
      seenUrl = String(input)
      seenAuth = new Headers(init?.headers).get('Authorization') ?? ''
      return new Response(JSON.stringify({ ok: true }), {
        status: 200,
        headers: { 'content-type': 'application/json' },
      })
    }) as typeof fetch

    const result = await apiFetch<{ ok: boolean }>('/api/v1/subscription', {
      method: 'POST',
      params: { plan: 'starter', user_id: 7, ignored: undefined },
      token: 'jwt-123',
    })

    assert.deepEqual(result, { ok: true })
    assert.equal(seenUrl, '/api/v1/subscription?plan=starter&user_id=7')
    assert.equal(seenAuth, 'Bearer jwt-123')
  })

  it('apiFetch throws ApiError with envelope code and message on non-2xx responses', async () => {
    globalThis.fetch = (async () => new Response(
      JSON.stringify({
        error: { code: 'unauthorized', message: 'Token expired' },
      }),
      {
        status: 401,
        headers: { 'content-type': 'application/json' },
      },
    )) as typeof fetch

    await assert.rejects(
      () => apiFetch('/api/v1/subscription/1', { token: 'expired' }),
      (err: unknown) => {
        assert.ok(err instanceof ApiError)
        assert.equal(err.status, 401)
        assert.equal(err.code, 'unauthorized')
        assert.equal(err.message, 'Token expired')
        return true
      },
    )
  })
})
