export const OWNER_TOKEN_KEY = 'sentinel_owner_token'

export function readOwnerToken(): string {
  if (typeof window === 'undefined') return ''
  try {
    return window.sessionStorage.getItem(OWNER_TOKEN_KEY) ?? ''
  } catch {
    return ''
  }
}

export function writeOwnerToken(token: string): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.setItem(OWNER_TOKEN_KEY, token)
  } catch {
    // Ignore storage quota/privacy mode errors cleanly.
  }
}

export function clearOwnerToken(): void {
  if (typeof window === 'undefined') return
  try {
    window.sessionStorage.removeItem(OWNER_TOKEN_KEY)
  } catch {
    // Ignore storage errors cleanly.
  }
}
