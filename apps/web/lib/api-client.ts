type JsonObject = Record<string, unknown>

export interface ApiFetchOptions extends Omit<RequestInit, 'body' | 'headers'> {
  body?: unknown
  headers?: HeadersInit
  params?: Record<string, string | number | boolean | null | undefined>
  token?: string | null
}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === 'object' && value !== null && !Array.isArray(value)

export function extractApiErrorCode(payload: unknown): string | null {
  if (!isObject(payload)) return null
  if (isObject(payload.error) && typeof payload.error.code === 'string' && payload.error.code.trim()) {
    return payload.error.code
  }
  return null
}

export function extractApiErrorMessage(payload: unknown, fallback: string): string {
  if (!isObject(payload)) return fallback
  if (isObject(payload.error) && typeof payload.error.message === 'string' && payload.error.message.trim()) {
    return payload.error.message
  }
  if (typeof payload.detail === 'string' && payload.detail.trim()) {
    return payload.detail
  }
  if (typeof payload.message === 'string' && payload.message.trim()) {
    return payload.message
  }
  if (typeof payload.error === 'string' && payload.error.trim()) {
    return payload.error
  }
  return fallback
}

export class ApiError extends Error {
  readonly status: number
  readonly code: string | null
  readonly payload: unknown

  constructor(status: number, message: string, code: string | null = null, payload: unknown = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.payload = payload
  }
}

export async function apiFetch<T>(path: string, options: ApiFetchOptions = {}): Promise<T> {
  const { body, headers: inputHeaders, params, token, cache = 'no-store', ...rest } = options
  const headers = new Headers(inputHeaders)

  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }

  let requestBody: BodyInit | undefined
  if (body !== undefined) {
    if (!headers.has('Content-Type')) {
      headers.set('Content-Type', 'application/json')
    }
    requestBody = JSON.stringify(body)
  }

  let url = path
  if (params) {
    const search = new URLSearchParams()
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== null) {
        search.set(key, String(value))
      }
    }
    const query = search.toString()
    if (query) {
      url = `${path}${path.includes('?') ? '&' : '?'}${query}`
    }
  }

  const response = await fetch(url, {
    ...rest,
    cache,
    headers,
    body: requestBody,
  })

  if (response.status === 204) {
    return undefined as T
  }

  let payload: unknown = null
  const contentType = response.headers.get('content-type') ?? ''
  if (contentType.includes('application/json')) {
    payload = await response.json().catch(() => null)
  } else {
    const text = await response.text().catch(() => '')
    if (text) {
      try {
        payload = JSON.parse(text)
      } catch {
        payload = text
      }
    }
  }

  if (!response.ok) {
    const fallback = `Запрос ${path} завершился ошибкой HTTP ${response.status}`
    throw new ApiError(
      response.status,
      extractApiErrorMessage(payload, fallback),
      extractApiErrorCode(payload),
      payload,
    )
  }

  return payload as T
}
