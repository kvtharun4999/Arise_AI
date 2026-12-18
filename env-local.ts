import { chmod, readFile, writeFile } from 'node:fs/promises'
import path from 'node:path'
import type { ApiKeySource, ProviderKeyStatusMap } from './api-key-status'
import { PROVIDERS, getProvider, type ProviderId } from './providers'

const ENV_LOCAL_PATH = path.join(process.cwd(), '.env.local')
const ENV_LINE_RE = /^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=(.*)$/

let writeQueue: Promise<void> = Promise.resolve()

function enqueueWrite<T>(task: () => Promise<T>): Promise<T> {
  const next = writeQueue.then(task, task)
  writeQueue = next.then(
    () => undefined,
    () => undefined,
  )
  return next
}

function unquoteEnvValue(raw: string): string {
  const trimmed = raw.trim()
  if (trimmed.length >= 2 && trimmed.startsWith('"') && trimmed.endsWith('"')) {
    return trimmed.slice(1, -1).replace(/\\(["\\$])/g, '$1').trim()
  }
  if (trimmed.length >= 2 && trimmed.startsWith("'") && trimmed.endsWith("'")) {
    return trimmed.slice(1, -1).trim()
  }
  return trimmed.replace(/\s+#.*$/, '').trim()
}

function formatEnvValue(value: string): string {
  if (/^[A-Za-z0-9_.-]+$/.test(value)) return value
  return `"${value.replace(/[\\"$]/g, '\\$&')}"`
}

export function maskApiKey(key: string, keyPrefix?: string): string {
  if (key.length <= 4) return '••••'
  if (key.length <= 12) return `••••${key.slice(-4)}`
  if (keyPrefix && key.startsWith(keyPrefix) && keyPrefix.length <= 8) {
    return `${keyPrefix}••••${key.slice(-4)}`
  }
  return `${key.slice(0, 4)}••••${key.slice(-4)}`
}

export function validateApiKey(
  raw: unknown,
  label = 'API',
): { ok: true; value: string } | { ok: false; error: string } {
  if (typeof raw !== 'string') {
    return { ok: false, error: `${label} key must be a string.` }
  }
  const value = raw.trim()
  if (!value) {
    return { ok: false, error: `Enter a ${label} key.` }
  }
  if (/[\x00-\x1f\x7f]/.test(value)) {
    return { ok: false, error: `${label} key contains invalid control characters.` }
  }
  if (value.length < 10) {
    return { ok: false, error: `${label} key looks too short.` }
  }
  if (value.length > 512) {
    return { ok: false, error: `${label} key exceeds the maximum allowed length.` }
  }
  return { ok: true, value }
}

async function readEnvLocalFile(): Promise<string | null> {
  try {
    return await readFile(ENV_LOCAL_PATH, 'utf8')
  } catch (error) {
    if ((error as NodeJS.ErrnoException).code === 'ENOENT') return null
    throw error
  }
}

function parseEnvLocalValues(content: string): Map<string, string> {
  const values = new Map<string, string>()
  for (const line of content.split(/\r?\n/)) {
    const match = line.match(ENV_LINE_RE)
    if (!match) continue
    const [, name, rawValue] = match
    const parsed = unquoteEnvValue(rawValue)
    if (parsed) values.set(name, parsed)
    else values.delete(name)
  }
  return values
}

async function writeEnvLocalContent(content: string): Promise<void> {
  await writeFile(ENV_LOCAL_PATH, content, { encoding: 'utf8', mode: 0o600 })
  await chmod(ENV_LOCAL_PATH, 0o600)
}

function splitEnvLines(content: string | null): string[] {
  if (content === null || content.length === 0) return []
  const lines = content.split(/\r?\n/)
  if (lines.length > 0 && lines[lines.length - 1] === '') lines.pop()
  return lines
}

function resolveProviderKey(
  envVar: string,
  fileValues: Map<string, string>,
): { apiKey: string | null; source: ApiKeySource } {
  const fileKey = fileValues.get(envVar)
  if (fileKey) {
    process.env[envVar] = fileKey
    return { apiKey: fileKey, source: 'env-local' }
  }

  const envKey = process.env[envVar]?.trim()
  if (envKey) {
    return { apiKey: envKey, source: 'process-env' }
  }

  return { apiKey: null, source: null }
}

export async function getProviderApiKey(providerId: ProviderId): Promise<{
  apiKey: string | null
  source: ApiKeySource
}> {
  const provider = getProvider(providerId)
  const content = await readEnvLocalFile()
  const fileValues = content !== null ? parseEnvLocalValues(content) : new Map<string, string>()
  return resolveProviderKey(provider.envVar, fileValues)
}

export async function getAllProviderKeyStatuses(): Promise<ProviderKeyStatusMap> {
  const content = await readEnvLocalFile()
  const fileValues = content !== null ? parseEnvLocalValues(content) : new Map<string, string>()

  const entries = PROVIDERS.map((provider) => {
    const { apiKey, source } = resolveProviderKey(provider.envVar, fileValues)
    return [
      provider.id,
      {
        configured: Boolean(apiKey),
        maskedKey: apiKey ? maskApiKey(apiKey, provider.keyPrefix) : null,
        source,
      },
    ] as const
  })

  return Object.fromEntries(entries) as ProviderKeyStatusMap
}

export function saveProviderApiKeys(
  updates: Partial<Record<ProviderId, string>>,
): Promise<ProviderKeyStatusMap> {
  return enqueueWrite(async () => {
    const lines = splitEnvLines(await readEnvLocalFile())
    const envVarUpdates = new Map<string, string>()

    for (const provider of PROVIDERS) {
      const value = updates[provider.id]
      if (value !== undefined) envVarUpdates.set(provider.envVar, value)
    }

    const handledVars = new Set<string>()
    const nextLines: string[] = []

    for (const line of lines) {
      const match = line.match(ENV_LINE_RE)
      const envName = match?.[1]
      if (envName && envVarUpdates.has(envName)) {
        if (!handledVars.has(envName)) {
          nextLines.push(`${envName}=${formatEnvValue(envVarUpdates.get(envName)!)}`)
          handledVars.add(envName)
        }
      } else {
        nextLines.push(line)
      }
    }

    for (const [envName, value] of envVarUpdates) {
      if (!handledVars.has(envName)) {
        nextLines.push(`${envName}=${formatEnvValue(value)}`)
      }
      process.env[envName] = value
    }

    await writeEnvLocalContent(`${nextLines.join('\n')}\n`)
    return getAllProviderKeyStatuses()
  })
}

export function removeProviderApiKey(
  target: ProviderId | 'all',
): Promise<ProviderKeyStatusMap> {
  return enqueueWrite(async () => {
    const targets = target === 'all' ? PROVIDERS : [getProvider(target)]
    const targetEnvVars = new Set<string>(targets.map((provider) => provider.envVar))

    const content = await readEnvLocalFile()
    if (content !== null) {
      const lines = splitEnvLines(content)
      const nextLines = lines.filter((line) => {
        const match = line.match(ENV_LINE_RE)
        return !match || !targetEnvVars.has(match[1])
      })
      while (nextLines.length > 0 && nextLines[nextLines.length - 1] === '') {
        nextLines.pop()
      }
      await writeEnvLocalContent(nextLines.length > 0 ? `${nextLines.join('\n')}\n` : '')
    }

    for (const envVar of targetEnvVars) {
      delete process.env[envVar]
    }

    return getAllProviderKeyStatuses()
  })
}
