import type {
  EventRow,
  LoginUser,
  MessageKeyDto,
  PrefillResult,
  ReleaseBatch,
  SamplePage,
  Stats,
  TermCheckRun,
  TermConcept,
  TermCoverage,
  TermException,
  TermOccurrence,
  TermReleaseGate,
  TermUncovered,
  TranslationDto,
} from './types'

const TOKEN_KEY = 'i18n_username'

export function getUsername(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setUsername(username: string | null) {
  if (username) localStorage.setItem(TOKEN_KEY, username)
  else localStorage.removeItem(TOKEN_KEY)
}

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  const username = getUsername()
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    ...(options.headers as Record<string, string> | undefined),
  }
  if (username) headers['X-Username'] = username
  const resp = await fetch(path, { ...options, headers })
  if (!resp.ok) {
    let detail = `HTTP ${resp.status}`
    try {
      const body = await resp.json()
      detail = body.detail || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  if (resp.status === 204) return undefined as T
  return resp.json() as Promise<T>
}

export const api = {
  login: (username: string, password: string) =>
    request<LoginUser>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => request<{ status: string }>('/api/auth/logout', { method: 'POST' }),
  meta: () => request<{
    languages: Array<{ code: string; name: string }>
    prefill_strategies: Array<{ code: string; name: string }>
    statuses: Record<string, string>
  }>('/api/meta'),

  listKeys: (pageCode?: string, includeDeleted = false) =>
    request<MessageKeyDto[]>(
      `/api/keys?include_deleted=${includeDeleted}${pageCode ? `&page_code=${pageCode}` : ''}`,
    ),
  createKey: (payload: unknown) =>
    request<MessageKeyDto>('/api/keys', { method: 'POST', body: JSON.stringify(payload) }),
  updateKey: (id: number, payload: unknown) =>
    request<MessageKeyDto>(`/api/keys/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  deleteKey: (id: number) =>
    request<{ is_deleted: boolean }>(`/api/keys/${id}`, { method: 'DELETE' }),
  keyHistory: (id: number) =>
    request<{
      key: string
      revisions: Array<{
        revision: number
        source_template: unknown
        context_tag: string
        change_note: string
        created_at: string
      }>
      review_records: Array<{
        action: string
        language: string
        source_revision: number
        target_template: unknown
        reviewer: string
        comment: string
        created_at: string
      }>
    }>(`/api/keys/${id}/history`),

  validateTemplate: (template: unknown) =>
    request<{ valid: boolean; type?: string; placeholders?: unknown; detail?: string }>(
      '/api/templates/validate',
      { method: 'POST', body: JSON.stringify({ template, variables: {} }) },
    ),
  renderTemplate: (template: unknown, variables: Record<string, unknown>) =>
    request<{ text: string; html_escaped: string }>('/api/templates/render', {
      method: 'POST',
      body: JSON.stringify({ template, variables }),
    }),

  translations: (language: string, status?: string, pageCode?: string) => {
    const q = new URLSearchParams({ language })
    if (status) q.set('status', status)
    if (pageCode) q.set('page_code', pageCode)
    return request<TranslationDto[]>(`/api/translations?${q.toString()}`)
  },
  stats: (language: string) => request<Stats>(`/api/stats?language=${language}`),
  saveDraft: (id: number, target_template: unknown) =>
    request<TranslationDto>(`/api/translations/${id}/draft`, {
      method: 'PUT',
      body: JSON.stringify({ target_template }),
    }),
  submit: (id: number) =>
    request<TranslationDto>(`/api/translations/${id}/submit`, { method: 'POST' }),
  review: (id: number, approve: boolean, comment: string) =>
    request<TranslationDto>(
      `/api/translations/${id}/review?approve=${approve}`,
      { method: 'POST', body: JSON.stringify({ comment }) },
    ),
  prefill: (language: string, strategy: string) =>
    request<PrefillResult>('/api/prefill', {
      method: 'POST',
      body: JSON.stringify({ language, strategy }),
    }),
  suggestions: (language: string) =>
    request<
      Array<{
        target_key: string
        donor_key: string
        language: string
        strategy: string
        target_template: unknown
        applied: boolean
        created_at: string
      }>
    >(`/api/suggestions?language=${language}`),

  createRelease: (language: string) =>
    request<ReleaseBatch>('/api/releases', {
      method: 'POST',
      body: JSON.stringify({ language }),
    }),
  listReleases: () => request<ReleaseBatch[]>('/api/releases'),
  getRelease: (id: number) => request<ReleaseBatch>(`/api/releases/${id}`),
  releasePackage: (id: number) =>
    request<{
      batch_no: string
      language: string
      messages: Record<string, unknown>
      fallback_keys: string[]
    }>(`/api/releases/${id}/package`),

  samplePage: (pageCode: string, batchId: number, variables: Record<string, unknown>) =>
    request<SamplePage>(
      `/api/sample-pages/${pageCode}?batch_id=${batchId}&variables=${encodeURIComponent(
        JSON.stringify(variables),
      )}`,
    ),

  events: (limit = 100) => request<EventRow[]>(`/api/events?limit=${limit}`),

  // ---------- 概念术语治理 ----------
  loadDemoFixture: () =>
    request<{ loaded: boolean; reason?: string }>('/api/term/demo-fixture', { method: 'POST' }),

  listConcepts: () => request<TermConcept[]>('/api/term/concepts'),
  createConcept: (payload: unknown) =>
    request<TermConcept>('/api/term/concepts', { method: 'POST', body: JSON.stringify(payload) }),
  updateConcept: (id: number, payload: unknown) =>
    request<TermConcept>(`/api/term/concepts/${id}`, { method: 'PATCH', body: JSON.stringify(payload) }),
  approveConcept: (id: number, reason: string) =>
    request<TermConcept>(`/api/term/concepts/${id}/approve`, {
      method: 'POST',
      body: JSON.stringify({ reason }),
    }),

  termScan: () => request<{ created_candidates: number }>('/api/term/scan', { method: 'POST' }),
  termAnnotate: (payload: unknown) =>
    request<TermOccurrence>('/api/term/annotate', { method: 'POST', body: JSON.stringify(payload) }),
  termOccurrences: (params?: Record<string, string | number | undefined>) => {
    const q = new URLSearchParams()
    if (params) Object.entries(params).forEach(([k, v]) => v != null && v !== '' && q.set(k, String(v)))
    const qs = q.toString()
    return request<TermOccurrence[]>(`/api/term/occurrences${qs ? `?${qs}` : ''}`)
  },
  termConfirm: (id: number, concept_id: number, note = '') =>
    request<TermOccurrence>(`/api/term/occurrences/${id}/confirm`, {
      method: 'POST',
      body: JSON.stringify({ concept_id, note }),
    }),
  termReject: (id: number, note: string) =>
    request<TermOccurrence>(`/api/term/occurrences/${id}/reject`, {
      method: 'POST',
      body: JSON.stringify({ note }),
    }),
  termReattach: (id: number, branch: string, start: number, end: number) =>
    request<TermOccurrence>(`/api/term/occurrences/${id}/reattach`, {
      method: 'POST',
      body: JSON.stringify({ branch, start, end }),
    }),

  termProposeSegment: (occurrenceId: number, language: string) =>
    request<{ proposed: unknown[]; occurrence: TermOccurrence }>(
      `/api/term/occurrences/${occurrenceId}/segments/propose`,
      { method: 'POST', body: JSON.stringify({ language }) },
    ),
  termManualSegment: (occurrenceId: number, language: string, segment_text: string) =>
    request<TermOccurrence>(`/api/term/occurrences/${occurrenceId}/segments/manual`, {
      method: 'POST',
      body: JSON.stringify({ language, segment_text }),
    }),
  termConfirmSegment: (segmentId: number, segment_text?: string) =>
    request<TermOccurrence>(`/api/term/segments/${segmentId}/confirm`, {
      method: 'POST',
      body: JSON.stringify({ segment_text: segment_text ?? null }),
    }),

  listExceptions: () => request<TermException[]>('/api/term/exceptions'),
  grantException: (payload: unknown) =>
    request<TermException>('/api/term/exceptions', { method: 'POST', body: JSON.stringify(payload) }),
  revokeException: (id: number) =>
    request<TermException>(`/api/term/exceptions/${id}/revoke`, { method: 'POST' }),

  termCoverage: (language: string) => request<TermCoverage>(`/api/term/coverage?language=${language}`),
  termUncovered: (language: string) => request<TermUncovered[]>(`/api/term/uncovered?language=${language}`),
  termRunCheck: (language: string, route: 'scan' | 'explicit') =>
    request<TermCheckRun>('/api/term/checks', { method: 'POST', body: JSON.stringify({ language, route }) }),
  termListChecks: () => request<Array<TermCheckRun & { id: number }>>('/api/term/checks'),
  termReleaseGate: (language: string) =>
    request<TermReleaseGate>(`/api/term/release-gate?language=${language}`),
}
