import type { TranslationStatus } from '../types'

export function prettyJson(value: unknown): string {
  return JSON.stringify(value, null, 2)
}

export function tryParseJson(text: string): { ok: boolean; value?: unknown; error?: string } {
  try {
    return { ok: true, value: JSON.parse(text) }
  } catch (e) {
    return { ok: false, error: (e as Error).message }
  }
}

export function statusBadge(status: TranslationStatus) {
  const map: Record<TranslationStatus, string> = {
    empty: '空',
    draft: '草稿/建议',
    submitted: '待审核',
    approved: '已批准',
  }
  return <span className={`badge ${status}`}>{map[status]}</span>
}

export function formatTime(iso: string): string {
  return iso.replace('T', ' ').slice(0, 19)
}
