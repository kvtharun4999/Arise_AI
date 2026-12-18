import { getProvider, type ModeId, type ProviderId } from './providers'

/** Conversation modes exposed in the top bar. The server only accepts models mapped from this list. */
export const MODES = [
  {
    id: 'swift',
    label: 'Swift',
    description: 'Quick, light replies',
  },
  {
    id: 'sage',
    label: 'Sage',
    description: 'Balanced depth and pace',
  },
  {
    id: 'sovereign',
    label: 'Sovereign',
    description: 'Deepest, most deliberate reasoning',
  },
] as const

export type Mode = (typeof MODES)[number]
export type { ModeId }

export const DEFAULT_MODE: ModeId = 'swift'

export function getMode(id: unknown): Mode {
  return MODES.find((mode) => mode.id === id) ?? MODES[0]
}

export function getModelForMode(providerId: ProviderId, modeId: ModeId): string {
  return getProvider(providerId).models[modeId]
}
