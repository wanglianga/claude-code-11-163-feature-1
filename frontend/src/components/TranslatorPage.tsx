import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { PrefillResult, Stats, TranslationDto } from '../types'
import { prettyJson, statusBadge, tryParseJson } from './shared'

const LANGS = ['zh-CN', 'fr-FR']

export default function TranslatorPage() {
  const [language, setLanguage] = useState('zh-CN')
  const [statusFilter, setStatusFilter] = useState('')
  const [pageFilter, setPageFilter] = useState('')
  const [rows, setRows] = useState<TranslationDto[]>([])
  const [stats, setStats] = useState<Stats | null>(null)
  const [editing, setEditing] = useState<TranslationDto | null>(null)
  const [draftText, setDraftText] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [preview, setPreview] = useState<{ text: string } | null>(null)
  const [lastPrefill, setLastPrefill] = useState<PrefillResult | null>(null)

  const load = useCallback(async () => {
    const [list, st] = await Promise.all([
      api.translations(language, statusFilter || undefined, pageFilter || undefined),
      api.stats(language),
    ])
    setRows(list)
    setStats(st)
  }, [language, statusFilter, pageFilter])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  async function runPrefill(strategy: 'cross_context' | 'context_bound') {
    setError('')
    setInfo('')
    if (
      !window.confirm(
        strategy === 'cross_context'
          ? '跨语境预填：同原文+同语言的已审译文会跨页面预填为待审建议。短词可能被带错语境（如 Save=保存/节省），仍须逐键审核。继续？'
          : '语境限定预填：还要求语境标签相同才给建议，错义更少，但跨页面同译短句需要手录。继续？',
      )
    )
      return
    try {
      const result = await api.prefill(language, strategy)
      setLastPrefill(result)
      setInfo(
        `预填完成：生成 ${result.suggested} 条待审建议，${result.skipped_already_filled} 个键无匹配来源。建议永不自动通过。`,
      )
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function openEditor(row: TranslationDto) {
    setEditing(row)
    setDraftText(row.target_template == null ? '' : prettyJson(row.target_template))
    setPreview(null)
    setError('')
  }

  async function saveDraft() {
    if (!editing) return
    setError('')
    const parsed = tryParseJson(draftText)
    if (!parsed.ok) {
      setError(`译稿不是合法 JSON：${parsed.error}`)
      return
    }
    try {
      await api.saveDraft(editing.id, parsed.value)
      setInfo(`已保存草稿：${editing.key}`)
      setEditing(null)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function doSubmit(row: TranslationDto) {
    setError('')
    try {
      await api.submit(row.id)
      setInfo(`已提交待审核：${row.key}`)
      await load()
      if (editing?.id === row.id) setEditing(null)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function renderPreview() {
    if (!editing) return
    const parsed = tryParseJson(draftText)
    if (!parsed.ok) {
      setError(`译稿不是合法 JSON：${parsed.error}`)
      return
    }
    try {
      const out = await api.renderTemplate(parsed.value, editing.sample_data)
      setPreview(out)
      setError('')
    } catch (e) {
      setPreview(null)
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <div className="page-head">
        <h2>译者工作区</h2>
        <span className="hint">结构错误程序阻断 · 错义留给审核 · 预填建议永不自动通过</span>
      </div>

      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      {stats && (
        <div className="stat-cards" style={{ marginBottom: 16 }}>
          <div className="stat-card">
            <div className="num">{stats.total}</div>
            <div className="lbl">总键数（{stats.language}）</div>
          </div>
          <div className="stat-card">
            <div className="num">{stats.by_status.empty}</div>
            <div className="lbl">空（待翻译）</div>
          </div>
          <div className="stat-card">
            <div className="num">{stats.by_status.draft}</div>
            <div className="lbl">草稿/建议</div>
          </div>
          <div className="stat-card">
            <div className="num">{stats.by_status.submitted}</div>
            <div className="lbl">待审核</div>
          </div>
          <div className="stat-card">
            <div className="num">{stats.by_status.approved}</div>
            <div className="lbl">已批准</div>
          </div>
          <div className="stat-card">
            <div className="num">{stats.stale_count}</div>
            <div className="lbl">原文已变待重审</div>
          </div>
        </div>
      )}

      <div className="panel">
        <div className="toolbar">
          <label>
            目标语言
            <select value={language} onChange={(e) => setLanguage(e.target.value)}>
              {LANGS.map((l) => (
                <option key={l} value={l}>
                  {l}
                </option>
              ))}
            </select>
          </label>
          <label>
            状态
            <select value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
              <option value="">全部</option>
              <option value="empty">空</option>
              <option value="draft">草稿/建议</option>
              <option value="submitted">待审核</option>
              <option value="approved">已批准</option>
            </select>
          </label>
          <label>
            页面
            <select value={pageFilter} onChange={(e) => setPageFilter(e.target.value)}>
              <option value="">全部</option>
              <option value="file">文件页</option>
              <option value="promo">促销页</option>
            </select>
          </label>
          <button className="btn secondary" onClick={() => runPrefill('cross_context')}>
            跨语境预填（同原文即可）
          </button>
          <button className="btn secondary" onClick={() => runPrefill('context_bound')}>
            语境限定预填（同语境标签）
          </button>
        </div>

        {lastPrefill && (
          <div className="notice info">
            最近一次预填（{lastPrefill.strategy}）：建议 {lastPrefill.suggested} 条 / 无匹配{' '}
            {lastPrefill.skipped_already_filled} 个
            {lastPrefill.suggestions.length > 0 && (
              <details style={{ marginTop: 6 }}>
                <summary>查看建议明细（前 20 条）</summary>
                <table style={{ marginTop: 8 }}>
                  <thead>
                    <tr>
                      <th>目标键</th>
                      <th>来源键（已审）</th>
                      <th>预填译文</th>
                    </tr>
                  </thead>
                  <tbody>
                    {lastPrefill.suggestions.slice(0, 20).map((s, i) => (
                      <tr key={i}>
                        <td className="mono">{s.target_key}</td>
                        <td className="mono">{s.donor_key}</td>
                        <td className="mono">{prettyJson(s.target_template)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
            )}
          </div>
        )}

        <table>
          <thead>
            <tr>
              <th>消息键</th>
              <th>页面/语境</th>
              <th>原文（当前版本）</th>
              <th>译稿</th>
              <th>状态</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td className="mono">{r.key}</td>
                <td>
                  {r.page_code}
                  <br />
                  <span className="badge ctx">{r.context_tag}</span>
                  {r.stale && (
                    <>
                      <br />
                      <span className="badge stale">原文已变 v{r.current_revision}</span>
                    </>
                  )}
                </td>
                <td className="mono" style={{ maxWidth: 240 }}>
                  {prettyJson(r.source_template)}
                </td>
                <td className="mono" style={{ maxWidth: 220 }}>
                  {r.target_template == null ? <span className="muted">（空）</span> : prettyJson(r.target_template)}
                  {r.suggested && r.status !== 'approved' && (
                    <>
                      <br />
                      <span className="badge suggest">预填建议·待审</span>
                    </>
                  )}
                </td>
                <td>{statusBadge(r.status)}</td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  <button className="btn small secondary" onClick={() => openEditor(r)}>
                    {r.target_template == null ? '翻译' : '编辑'}
                  </button>{' '}
                  <button
                    className="btn small"
                    disabled={r.status !== 'draft'}
                    onClick={() => doSubmit(r)}
                  >
                    提交审核
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {editing && (
        <div className="modal-mask" onClick={() => setEditing(null)}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>
                翻译：{editing.key} <span className="muted">（{editing.language}）</span>
              </h3>
              <button className="btn small ghost" onClick={() => setEditing(null)}>
                关闭
              </button>
            </div>
            <div className="grid2">
              <div>
                <div className="form-row">
                  <label>原文（v{editing.current_revision}）</label>
                  <div className="raw-template">{prettyJson(editing.source_template)}</div>
                </div>
                <div className="form-row">
                  <label>示例数据</label>
                  <div className="raw-template">{prettyJson(editing.sample_data)}</div>
                </div>
                {editing.suggested && (
                  <div className="notice warn">
                    当前译文来自预填建议。跨语境的短词可能被带错意思（如 Save 在促销页应是“节省”而非“保存”），请对照页面语境确认。
                  </div>
                )}
              </div>
              <div>
                <div className="form-row">
                  <label>译稿（JSON；占位符名称与次数必须与原文逐分支一致）</label>
                  <textarea rows={8} value={draftText} onChange={(e) => setDraftText(e.target.value)} />
                </div>
                <div className="toolbar">
                  <button className="btn ghost small" onClick={renderPreview}>
                    用示例数据渲染自检
                  </button>
                  <button className="btn secondary small" onClick={saveDraft}>
                    保存草稿
                  </button>
                  <button
                    className="btn small"
                    disabled={editing.status !== 'draft'}
                    onClick={async () => {
                      await saveDraft()
                    }}
                  >
                    保存并关闭
                  </button>
                </div>
                {preview && (
                  <div className="preview-box">
                    <div className="muted" style={{ marginBottom: 6 }}>
                      渲染结果（纯文本，不执行 HTML）
                    </div>
                    <div className="rendered-text">{preview.text}</div>
                  </div>
                )}
                <div className="muted" style={{ fontSize: 12, marginTop: 10 }}>
                  提交后进入待审核；审核人退回会回到草稿。缺占位符、占位符重复次数不符、复数缺分支等结构问题会被程序直接阻断。
                </div>
              </div>
            </div>
            {error && <div className="err-text">{error}</div>}
          </div>
        </div>
      )}
    </div>
  )
}
