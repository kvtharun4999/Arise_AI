export type ModeId = 'swift' | 'sage' | 'sovereign'

export const PROVIDERS = [
  {
    id: 'anthropic',
    label: 'Anthropic',
    shortLabel: 'Claude',
    envVar: 'ANTHROPIC_API_KEY',
    placeholder: 'sk-ant-…',
    keyPrefix: 'sk-ant-',
    description: 'Direct Claude models via Anthropic API.',
    models: {
      swift: 'claude-haiku-5-5',
      sage: 'claude-sonnet-5-5',
      sovereign: 'claude-opus-5-5',
    },
  },
  {
    id: 'openai',
    label: 'OpenAI',
    shortLabel: 'OpenAI',
    envVar: 'OPENAI_API_KEY',
    placeholder: 'sk-…',
    keyPrefix: 'sk-',
    description: 'Direct GPT models via OpenAI API.',
    models: {
      swift: 'gpt-5.4-mini',
      sage: 'gpt-5.5',
      sovereign: 'gpt-6.2-astra',
    },
  },
  {
    id: 'google',
    label: 'Google Gemini',
    shortLabel: 'Gemini',
    envVar: 'GOOGLE_GENERATIVE_AI_API_KEY',
    placeholder: 'AIza…',
    keyPrefix: 'AIza',
    description: 'Direct Gemini models via Google AI.',
    models: {
      swift: 'gemini-3.5-flash-lite',
      sage: 'gemini-3.5-flash',
      sovereign: 'gemini-4-hydrogen',
    },
  },
  {
    id: 'groq',
    label: 'Groq',
    shortLabel: 'Groq',
    envVar: 'GROQ_API_KEY',
    placeholder: 'gsk_…',
    keyPrefix: 'gsk_',
    description: 'Fast open-weight models via Groq LPU API.',
    models: {
      swift: 'qwen/qwen3.8-27b',
      sage: 'openai/gpt-oss-20b',
      sovereign: 'openai/gpt-oss-120b',
    },
  },
  {
    id: 'gateway',
    label: 'AI Gateway',
    shortLabel: 'Gateway',
    envVar: 'AI_GATEWAY_API_KEY',
    placeholder: 'vck_…',
    keyPrefix: 'vck_',
    description: 'Unified routing via Vercel AI Gateway.',
    models: {
      swift: 'anthropic/claude-haiku-5.5',
      sage: 'anthropic/claude-sonnet-5.5',
      sovereign: 'anthropic/claude-opus-5.5',
    },
  },
] as const

export type Provider = (typeof PROVIDERS)[number]
export type ProviderId = Provider['id']

export const DEFAULT_PROVIDER: ProviderId = 'anthropic'

export function isProviderId(value: unknown): value is ProviderId {
  return PROVIDERS.some((provider) => provider.id === value)
}

export function getProvider(id: unknown): Provider {
  return PROVIDERS.find((provider) => provider.id === id) ?? PROVIDERS[0]
}
