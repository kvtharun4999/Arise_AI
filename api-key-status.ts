import type { ProviderId } from './providers'

export type ApiKeySource = 'env-local' | 'process-env' | null

export type ProviderKeyStatus = {
  configured: boolean
  maskedKey: string | null
  source: ApiKeySource
}

export type ProviderKeyStatusMap = Record<ProviderId, ProviderKeyStatus>

export function parseChatError(error: unknown): { message: string; needsKey: boolean } {
  const raw = error instanceof Error ? error.message : ''
  let message = raw

  if (raw.trim().startsWith('{')) {
    try {
      const parsed = JSON.parse(raw) as { error?: unknown }
      if (typeof parsed.error === 'string' && parsed.error.trim()) {
        message = parsed.error.trim()
      }
    } catch {
      // Keep original error message when response body is not JSON.
    }
  }

  const statusCode =
    typeof error === 'object' && error !== null && 'statusCode' in error
      ? (error as { statusCode?: unknown }).statusCode
      : undefined

  const needsKey =
    statusCode === 401 ||
    statusCode === 403 ||
    /api key|unauthorized/i.test(message)

  return {
    message: message || 'The connection faltered. Try again in a moment.',
    needsKey,
  }
}
