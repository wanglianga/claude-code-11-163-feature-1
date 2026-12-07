import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { TermCheckRun, TermConcept, TermException } from '../types'
import { formatTime } from './shared'

const LANGS = ['zh-CN', 'fr-FR']
const PAGE_OPTIONS = [
  { code: 'net', name: '网络产品页' },
  { code: 'trv', name: '旅游示例页' },
  { code: 'file', name: '文件工作台' },
  { code: 'promo', name: '促销活动页' },
]

interface ConceptForm {
  id: number | null
  name: string
  explanation: string
  scope_pages: string[]
  forms_text: string
  rules: Record<string, { allowed: string; forbidden: string }>
}

const EMPTY_FORM: ConceptForm = {
  id: null,
  name: '',
  explanation: '',
  scope_pages: [],
  forms_text: 'Port',
  rules: { 'zh-CN': { allowed: '', forbidden: '' }, 'fr-FR': { allowed: '', forbidden: '' } },
}

function csv(s: string): string[] {
  return s.split(/[,，]/).map((x) => x.trim()).filter(Boolean)
}

export default function TerminologyPage() {
  const [concepts, setConcepts] = useState<TermConcept[]>([])
  const [exceptions, setExceptions] = useState<TermException[]>([])
  const [checks, setChecks] = useState<Array<TermCheckRun & { id: number }>>([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [formOpen, setFormOpen] = useState(false)
  const [form, setForm] = useState<ConceptForm>(EMPTY_FORM)
  const [lang, setLang] = useState('zh-CN')
  const [lastRun, setLastRun] = useState<TermCheckRun | null>(null)
  const [excOpen, setExcOpen] = useState(false)
  const [excForm, setExcForm] = useState({ concept_id: 0, key_id: 0, language: 'zh-CN', approved_text: '', reason: '' })

  const load = useCallback(async () => {
    const [cs, es, hs] = await Promise.all([api.listConcepts(), api.listExceptions(), api.termListChecks()])
    setConcepts(cs)
    setExceptions(es)
    setChecks(hs)
  }, [])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  function openCreate() {
    setForm(EMPTY_FORM)
    setFormOpen(true)
    setError('')
  }

  function openEdit(c: TermConcept) {
    const rules: ConceptForm['rules'] = {}
    for (const l of LANGS) {
      const r = c.rules.find((x) => x.language === l)
      rules[l] = { allowed: (r?.allowed_terms ?? []).join(', '), forbidden: (r?.forbidden_terms ?? []).join(', ') }
    }
    setForm({
      id: c.id,
      name: c.name,
      explanation: c.explanation,
      scope_pages: c.scope_pages,
      forms_text: c.forms.map((f) => f.form).join('\n'),
      rules,
    })
    setFormOpen(true)
    setError('')
  }

  async function saveConcept() {
    setError('')
    const forms = form.forms_text.split('\n').map((f) => f.trim()).filter(Boolean).map((f) => ({ form: f, match_type: 'word' }))
    if (!form.name.trim() || forms.length === 0) {
      setError('概念名称与至少一个原文写法必填')
      return
    }
    const rules: Record<string, { allowed_terms: string[]; forbidden_terms: string[] }> = {}
    for (const l of LANGS) {
      rules[l] = { allowed_terms: csv(form.rules[l].allowed), forbidden_terms: csv(form.rules[l].forbidden) }
    }
    const payload = { name: form.name, explanation: form.explanation, scope_pages: form.scope_pages, forms, rules }
    try {
      if (form.id == null) await api.createConcept(payload)
      else await api.updateConcept(form.id, payload)
      setInfo('概念已保存为草稿，须负责人批准后才用于正式检查')
      setFormOpen(false)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function approve(c: TermConcept) {
    const reason = window.prompt(`批准概念 ${c.concept_no} 的新版本，批准理由：`, c.status === 'draft' ? '确认译法与禁用词' : '')
    if (reason === null) return
    try {
      const r = await api.approveConcept(c.id, reason)
      setInfo(
        `已批准 ${c.concept_no} v${r.current_version}` +
          (r.narrowed_languages && r.narrowed_languages.length
            ? `；收窄语言 ${r.narrowed_languages.join(',')}，${r.reopened_segments?.length ?? 0} 个已确认片段须逐项再确认（未静默换字）`
            : ''),
      )
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function runCheck(route: 'scan' | 'explicit') {
    setError('')
    try {
      const r = await api.termRunCheck(lang, route)
      setLastRun(r)
      setInfo(r.ready ? `本次${route === 'scan' ? '扫描' : '显式'}检查就绪（无违规且无未覆盖/待确认）` : '检查未就绪：无报错不等于全部已核实，请看阻塞项')
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function submitException() {
    setError('')
    try {
      await api.grantException({ ...excForm })
      setInfo('例外已批准：仅对该 键×语言×概念 生效，不会解除全库禁用')
      setExcOpen(false)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function revoke(id: number) {
    if (!window.confirm('撤销该例外？撤销后禁用词规则立即对该键重新适用。')) return
    try {
      await api.revokeException(id)
      setInfo('例外已撤销')
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <div className="page-head">
        <h2>概念术语治理（术语负责人）</h2>
        <span className="hint">同形异义分概念 · 批准冻结版本 · 禁用词/允许译法 · 逐项例外不解除全库</span>
      </div>
      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      <div className="panel">
        <div className="toolbar">
          <button className="btn" onClick={openCreate}>新建概念条目</button>
          <label>检查语言
            <select value={lang} onChange={(e) => setLang(e.target.value)}>
              {LANGS.map((l) => <option key={l}>{l}</option>)}
            </select>
          </label>
          <button className="btn secondary" onClick={() => runCheck('scan')}>运行扫描路线检查</button>
          <button className="btn secondary" onClick={() => runCheck('explicit')}>运行显式路线检查</button>
          <button className="btn ghost" onClick={() => setExcOpen(true)}>批准逐项例外</button>
        </div>

        <table>
          <thead>
            <tr>
              <th>概念号</th><th>名称/解释</th><th>产品范围</th><th>登记词形</th>
              <th>各语言允许/禁用</th><th>状态/版本</th><th>操作</th>
            </tr>
          </thead>
          <tbody>
            {concepts.map((c) => (
              <tr key={c.id}>
                <td className="mono">{c.concept_no}</td>
                <td style={{ maxWidth: 220 }}>
                  <b>{c.name}</b>
                  <div className="muted" style={{ fontSize: 12 }}>{c.explanation}</div>
                </td>
                <td>{c.scope_pages.length ? c.scope_pages.join(', ') : <span className="muted">不限</span>}</td>
                <td className="mono">{c.forms.map((f) => f.form).join(' / ')}</td>
                <td style={{ fontSize: 12 }}>
                  {c.rules.map((r) => (
                    <div key={r.language}>
                      <b>{r.language}</b>：允许 <span style={{ color: 'var(--ok)' }}>{r.allowed_terms.join('、') || '—'}</span>
                      ；禁用 <span style={{ color: 'var(--danger)' }}>{r.forbidden_terms.join('、') || '—'}</span>
                    </div>
                  ))}
                </td>
                <td>
                  <span className={`badge ${c.status === 'approved' ? 'approved' : 'draft'}`}>
                    {c.status === 'approved' ? '已批准' : '草稿'}
                  </span>
                  <div className="muted">v{c.current_version}</div>
                </td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  <button className="btn small secondary" onClick={() => openEdit(c)}>编辑译法</button>{' '}
                  <button className="btn small" onClick={() => approve(c)}>批准新版本</button>
                </td>
              </tr>
            ))}
            {concepts.length === 0 && <tr><td colSpan={7} className="muted">还没有概念。可让 PM 先在“用法确认与覆盖”页载入 Port 演示数据。</td></tr>}
          </tbody>
        </table>
      </div>

      {lastRun && (
        <div className="panel">
          <h3>最近一次检查（{lastRun.route} / {lastRun.language}）
            <span className={`badge ${lastRun.ready ? 'approved' : 'fallback'}`} style={{ marginLeft: 8 }}>
              {lastRun.ready ? '就绪' : '未就绪'}
            </span>
          </h3>
          <div className="muted" style={{ marginBottom: 8 }}>{lastRun.notice}</div>
          {lastRun.blockers.length > 0 && (
            <div className="notice warn">
              <b>阻塞项（{lastRun.blockers.length}）：</b>
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {lastRun.blockers.map((b, i) => <li key={i} className="mono" style={{ fontSize: 12 }}>{b}</li>)}
              </ul>
            </div>
          )}
          <table>
            <thead><tr><th>消息键</th><th>概念</th><th>原文用法</th><th>译文片段</th><th>不合规词</th><th>说明/允许译法</th></tr></thead>
            <tbody>
              {(lastRun.findings ?? []).map((f) => (
                <tr key={f.id}>
                  <td className="mono">{f.key}</td>
                  <td>{f.concept_no}<div className="muted" style={{ fontSize: 12 }}>{f.concept_name}</div></td>
                  <td className="mono">{f.source_excerpt} <span className="muted">({f.branch})</span></td>
                  <td className="mono">{f.target_segment}</td>
                  <td>{f.bad_term ? <span className="badge fallback">{f.bad_term}</span> : '—'}</td>
                  <td style={{ fontSize: 12 }}>{f.message}<div className="muted">禁用：{f.forbidden_terms.join('、') || '—'}</div></td>
                </tr>
              ))}
              {(lastRun.findings ?? []).length === 0 && <tr><td colSpan={6} className="muted">无违规命中（但仍须确认无阻塞项才能宣称完成）</td></tr>}
            </tbody>
          </table>
        </div>
      )}

      <div className="panel">
        <h3>逐项例外（只对一个键 + 一种语言 + 一个概念生效）</h3>
        <table>
          <thead><tr><th>概念</th><th>键</th><th>语言</th><th>特批写法</th><th>理由</th><th>状态/版本</th><th>操作</th></tr></thead>
          <tbody>
            {exceptions.map((e) => (
              <tr key={e.id}>
                <td className="mono">{e.concept_no}</td>
                <td className="mono">{e.key}</td>
                <td>{e.language}</td>
                <td className="mono">{e.approved_text}</td>
                <td style={{ fontSize: 12 }}>{e.reason}</td>
                <td>
                  <span className={`badge ${e.status === 'active' ? 'approved' : 'fallback'}`}>{e.status === 'active' ? '生效' : '已撤销'}</span>
                  <div className="muted">v{e.rule_version} · {e.approved_by}</div>
                </td>
                <td>{e.status === 'active' && <button className="btn small danger" onClick={() => revoke(e.id)}>撤销</button>}</td>
              </tr>
            ))}
            {exceptions.length === 0 && <tr><td colSpan={7} className="muted">暂无例外</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <h3>检查历史</h3>
        <table>
          <thead><tr><th>时间</th><th>路线</th><th>语言</th><th>活跃用法</th><th>违规</th><th>待处理</th><th>就绪</th></tr></thead>
          <tbody>
            {checks.map((r) => (
              <tr key={r.id}>
                <td>{r.created_at ? formatTime(r.created_at) : '—'}</td>
                <td>{r.route}</td><td>{r.language}</td><td>{r.active_usages}</td>
                <td style={{ color: r.findings_count ? 'var(--danger)' : undefined }}>{r.findings_count}</td>
                <td>{r.pending_count}</td>
                <td><span className={`badge ${r.ready ? 'approved' : 'fallback'}`}>{r.ready ? '就绪' : '未就绪'}</span></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {formOpen && (
        <div className="modal-mask" onClick={() => setFormOpen(false)}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>{form.id == null ? '新建概念条目' : `编辑概念（保存后回草稿，须重新批准）`}</h3>
              <button className="btn small ghost" onClick={() => setFormOpen(false)}>关闭</button>
            </div>
            <div className="grid2">
              <div>
                <div className="form-row">
                  <label>概念名称</label>
                  <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
                </div>
                <div className="form-row">
                  <label>解释</label>
                  <textarea rows={3} value={form.explanation} onChange={(e) => setForm({ ...form, explanation: e.target.value })} />
                </div>
                <div className="form-row">
                  <label>适用产品范围（不勾=不限页面；同形异义靠逐处确认而非全局）</label>
                  {PAGE_OPTIONS.map((p) => (
                    <label key={p.code} style={{ display: 'inline-block', marginRight: 12, fontWeight: 400 }}>
                      <input type="checkbox" checked={form.scope_pages.includes(p.code)}
                        onChange={(e) => setForm({
                          ...form,
                          scope_pages: e.target.checked
                            ? [...form.scope_pages, p.code]
                            : form.scope_pages.filter((x) => x !== p.code),
                        })} /> {p.name}
                    </label>
                  ))}
                </div>
                <div className="form-row">
                  <label>明确原文写法（每行一个；一个概念可登记多个）</label>
                  <textarea rows={3} value={form.forms_text} onChange={(e) => setForm({ ...form, forms_text: e.target.value })} />
                </div>
              </div>
              <div>
                {LANGS.map((l) => (
                  <div key={l} className="preview-box" style={{ marginBottom: 10 }}>
                    <b>{l}</b>
                    <div className="form-row" style={{ marginTop: 8 }}>
                      <label>允许译法（逗号分隔，可多个合法译法）</label>
                      <input value={form.rules[l].allowed}
                        onChange={(e) => setForm({ ...form, rules: { ...form.rules, [l]: { ...form.rules[l], allowed: e.target.value } } })} />
                    </div>
                    <div className="form-row">
                      <label>禁用词（逗号分隔）</label>
                      <input value={form.rules[l].forbidden}
                        onChange={(e) => setForm({ ...form, rules: { ...form.rules, [l]: { ...form.rules[l], forbidden: e.target.value } } })} />
                    </div>
                  </div>
                ))}
              </div>
            </div>
            {error && <div className="err-text">{error}</div>}
            <div style={{ textAlign: 'right' }}><button className="btn" onClick={saveConcept}>保存草稿</button></div>
          </div>
        </div>
      )}

      {excOpen && (
        <div className="modal-mask" onClick={() => setExcOpen(false)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head"><h3>批准逐项例外</h3>
              <button className="btn small ghost" onClick={() => setExcOpen(false)}>关闭</button></div>
            <div className="form-row">
              <label>概念</label>
              <select value={excForm.concept_id} onChange={(e) => setExcForm({ ...excForm, concept_id: Number(e.target.value) })}>
                <option value={0}>请选择</option>
                {concepts.map((c) => <option key={c.id} value={c.id}>{c.concept_no} {c.name}</option>)}
              </select>
            </div>
            <div className="form-row">
              <label>消息键 ID（数字，可在用法页查到；例外只绑该键，不随产品移动）</label>
              <input type="number" value={excForm.key_id || ''} onChange={(e) => setExcForm({ ...excForm, key_id: Number(e.target.value) })} />
            </div>
            <div className="form-row">
              <label>语言</label>
              <select value={excForm.language} onChange={(e) => setExcForm({ ...excForm, language: e.target.value })}>
                {LANGS.map((l) => <option key={l}>{l}</option>)}
              </select>
            </div>
            <div className="form-row">
              <label>被特批的写法（如特殊品牌按钮原文）</label>
              <input value={excForm.approved_text} onChange={(e) => setExcForm({ ...excForm, approved_text: e.target.value })} />
            </div>
            <div className="form-row">
              <label>理由（必填，不能一条解释解除全库禁用）</label>
              <textarea rows={2} value={excForm.reason} onChange={(e) => setExcForm({ ...excForm, reason: e.target.value })} />
            </div>
            {error && <div className="err-text">{error}</div>}
            <div style={{ textAlign: 'right' }}><button className="btn" onClick={submitException}>批准例外</button></div>
          </div>
        </div>
      )}
    </div>
  )
}
