// 与后端 schemas 对应的类型定义

export type Role = 'pm' | 'translator' | 'reviewer' | 'terminologist'
export type TranslationStatus = 'empty' | 'draft' | 'submitted' | 'approved'

export interface LoginUser {
  username: string
  display_name: string
  role: string
  roles: Role[]
}

export interface MessageKeyDto {
  id: number
  key: string
  page_code: string
  page_name: string
  context_tag: string
  description: string
  sample_data: Record<string, unknown>
  source_template: unknown
  current_revision: number
  is_deleted: boolean
}

export interface TranslationDto {
  id: number
  key_id: number
  key: string
  page_code: string
  context_tag: string
  language: string
  target_template: unknown | null
  status: TranslationStatus
  source_revision: number
  current_revision: number
  stale: boolean
  suggested: boolean
  last_translator: string | null
  last_reviewer: string | null
  source_template: unknown
  sample_data: Record<string, unknown>
}

export interface PrefillResult {
  strategy: 'cross_context' | 'context_bound'
  suggested: number
  skipped_already_filled: number
  suggestions: Array<{
    target_key: string
    donor_key: string
    context_tag: string
    target_template: unknown
  }>
}

export interface ReleaseItem {
  key: string
  page_code: string
  context_tag: string
  source_revision: number
  source_template: unknown
  target_template: unknown
  is_fallback: boolean
  reviewer: string | null
}

export interface ReleaseBatch {
  id: number
  batch_no: string
  language: string
  total_keys: number
  translated_count: number
  fallback_count: number
  created_by: string
  created_at: string
  items: ReleaseItem[]
  missing_keys?: Array<{ key: string; reason: string }>
  term_manifest?: Array<{ concept_no: string; name: string; rule_version: number; scope_pages: string[] }>
}

export interface SamplePageItem {
  key: string
  context_tag: string
  is_fallback: boolean
  source_revision: number
  raw_template: unknown
  text: string | null
  error?: string
}

export interface SamplePage {
  page_code: string
  batch_no: string
  language: string
  variables: Record<string, unknown>
  items: SamplePageItem[]
  errors: Array<{ key: string; error: string }>
}

export interface EventRow {
  id: number
  actor: string
  action: string
  target: string
  detail: string
  created_at: string
}

export interface Stats {
  language: string
  total: number
  by_status: Record<TranslationStatus, number>
  stale_count: number
  open_suggestions: number
}

// ---------- 概念术语治理 ----------

export type TermConceptStatus = 'draft' | 'approved' | 'archived'
export type TermOccStatus = 'pending_candidate' | 'active' | 'rejected' | 'broken'
export type TermRoute = 'scan' | 'explicit'

export interface TermForm {
  id?: number
  form: string
  match_type: 'word' | 'exact'
  note?: string
}

export interface TermLanguageRule {
  id?: number
  language: string
  allowed_terms: string[]
  forbidden_terms: string[]
  note?: string
}

export interface TermConcept {
  id: number
  concept_no: string
  name: string
  explanation: string
  scope_pages: string[]
  status: TermConceptStatus
  current_version: number
  approved_by: string | null
  created_by: string
  forms: TermForm[]
  rules: TermLanguageRule[]
  versions: Array<{ version: number; approved_by: string; reason: string; created_at: string }>
  narrowed_languages?: string[]
  reopened_segments?: number[]
}

export interface TermSegment {
  id: number
  language: string
  segment: string
  status: 'pending' | 'confirmed'
  confirmed_by: string | null
  rule_version: number
}

export interface TermOccurrence {
  id: number
  key_id: number
  key: string
  page_code: string
  revision: number
  current_revision: number
  branch: string
  start: number
  end: number
  excerpt: string
  context_text: string
  matched_form: string
  route: TermRoute
  status: TermOccStatus
  concept_id: number | null
  concept_no: string | null
  concept_name: string | null
  confirmed_by: string | null
  decision_note: string
  segments: TermSegment[]
}

export interface TermUncovered {
  key_id: number
  key: string
  page_code: string
  branch: string
  start: number
  end: number
  excerpt: string
  context_text: string
  matched_form: string
  candidate_concept_id: number
  candidate_concept_no: string
  candidate_concept_ids: number[]
  candidate_concept_nos: string[]
}

export interface TermException {
  id: number
  concept_id: number
  concept_no: string | null
  key_id: number
  key: string
  occurrence_id: number | null
  language: string
  approved_text: string
  reason: string
  status: 'active' | 'revoked'
  approved_by: string
  rule_version: number
  revoked_at: string | null
}

export interface TermCheckFinding {
  id: number
  key: string
  concept_no: string
  concept_name: string
  branch: string
  severity: string
  bad_term: string | null
  message: string
  source_excerpt: string
  target_segment: string | null
  allowed_terms: string[]
  forbidden_terms: string[]
  status: string
}

export interface TermCheckRun {
  run_id?: number
  id?: number
  ready: boolean
  language: string
  route: TermRoute
  active_usages: number
  findings_count: number
  pending_count: number
  blockers: string[]
  findings?: TermCheckFinding[]
  notice?: string
  run_by?: string
  created_at?: string
}

export interface TermCoverage {
  language: string
  occurrences_by_status: Record<string, number>
  active_usages: number
  pending_candidates: number
  rejected_ordinary: number
  broken_need_reattach: number
  uncovered_span_count: number
  uncovered_spans: TermUncovered[]
  segment_total: number
  segment_confirmed: number
}

export interface TermReleaseGate {
  language: string
  has_term_data: boolean
  ready: boolean
  scan: { ready: boolean; active_usages: number; violation_count: number; blocker_count: number; blockers: string[] }
  explicit: { ready: boolean; active_usages: number; violation_count: number; blocker_count: number; blockers: string[] }
}
