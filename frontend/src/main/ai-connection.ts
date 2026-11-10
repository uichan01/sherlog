import { safeStorage } from 'electron'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

// -193: OpenAI-compatible endpoint for the backend bootstrap. Stored only as an OS-encrypted
// file in userData; never in argv, environment, logs or the results DB. -278 writes it through
// AiConnectionStore and fixed trusted-frame IPC; the backend remains authoritative for validation.
// base_url is the full request URL, used unchanged by probes and AI providers (-542).
export type AiConnection = { base_url: string; model: string; api_key?: string }
export const AI_CONNECTION_FILE = 'ai-connection.bin'

export function loadAiConnection(directory: string): AiConnection | null {
  try {
    if (!safeStorage.isEncryptionAvailable()) return null
    const value = JSON.parse(safeStorage.decryptString(readFileSync(join(directory, AI_CONNECTION_FILE))))
    const { base_url, model, api_key } = value ?? {}
    if (typeof base_url !== 'string' || typeof model !== 'string' || (api_key !== undefined && typeof api_key !== 'string')) return null
    return api_key === undefined ? { base_url, model } : { base_url, model, api_key }
  } catch {
    return null // Missing or unreadable: AI stays unavailable, non-AI analysis is unaffected.
  }
}
