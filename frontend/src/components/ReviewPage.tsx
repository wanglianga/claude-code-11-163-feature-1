import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { TranslationDto } from '../types'
import { prettyJson, statusBadge, tryParseJson } from './shared'

const LANGS = ['zh-CN', 'fr-FR']

export default function ReviewPage() {
  const [language, setLanguage] = useState('zh-CN')
  const [pageFilter, setPageFilter] = useState('')
  const [rows, setRows] = useState<TranslationDto[]>([])
  const [inspect, setInspect] = useState<TranslationDto | null>(null)
  const [comment, setComment] = useState('')
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [varsText, setVarsText] = useState('{}')
  const [rendered, setRendered] = useState<
    Array<{ side: string; text?: string; error?: string }>
  >([])

  const load = useCallback(async () => {
    const list = await api.translations(language, undefined, pageFilter || undefined)
    setRows(list)
  }, [language, pageFilter])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  function openInspect(row: TranslationDto) {
    setInspect(row)
    setComment('')
    setError('')
    setVarsText(prettyJson(row.sample_data))
    setRendered([])
  }

  async function doRender() {
    if (!inspect) return
    const parsed = tryParseJson(varsText)
    if (!parsed.ok) {
      setError(`变量不是合法 JSON：${parsed.error}`)
      return
    }
    setError('')
    const results: Array<{ side: string; text?: string; error?: string }> = []
    for (const [side, tpl] of [
      ['原文', inspect.source_template],
      ['译稿', inspect.target_template],
    ] as const) {
      try {
        const out = await api.renderTemplate(tpl, parsed.value as Record<string, unknown>)
        results.push({ side, text: out.text })
      } catch (e) {
        results.push({ side, error: (e as Error).message })
      }
    }
    setRendered(results)
  }

  async function decide(approve: boolean) {
    if (!inspect) return
    setError('')
    try {
      await api.review(inspect.id, approve, comment)
      setInfo(
        approve
          ? `已批准：${inspect.key}（审核人在页面样例中确认）`
          : `已退回译者改译：${inspect.key}`,
      )
      setInspect(null)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  const pending = rows.filter((r) => r.status === 'submitted')

  return (
    <div>
      <div className="page-head">
        <h2>审核页面预览（Reviewer）</h2>
        <span className="hint">必须对照当前页面语境与示例数据确认 · 译审同人自动阻断 · 建议逐键审核</span>
      </div>

      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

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
            页面
            <select value={pageFilter} onChange={(e) => setPageFilter(e.target.value)}>
              <option value="">全部</option>
              <option value="file">文件页（file-page）</option>
              <option value="promo">促销页（promo-page）</option>
            </select>
          </label>
          <span className="muted">
            当前待审核 <b style={{ color: 'var(--primary)' }}>{pending.length}</b> 条
          </span>
        </div>
        <table>
          <thead>
            <tr>
              <th>消息键</th>
              <th>页面/语境</th>
              <th>原文</th>
              <th>待审译稿</th>
              <th>状态</th>
              <th>译者</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id} style={r.status === 'submitted' ? { background: '#f4f8ff' } : undefined}>
                <td className="mono">{r.key}</td>
                <td>
                  {r.page_code}
                  <br />
                  <span className="badge ctx">{r.context_tag}</span>
                  {r.stale && (
                    <>
                      <br />
                      <span className="badge stale">原文已变，须重审</span>
                    </>
                  )}
                </td>
                <td className="mono">{prettyJson(r.source_template)}</td>
                <td className="mono">
                  {r.target_template == null ? <span className="muted">（空）</span> : prettyJson(r.target_template)}
                  {r.suggested && r.status !== 'approved' && (
                    <>
                      <br />
                      <span className="badge suggest">预填建议</span>
                    </>
                  )}
                </td>
                <td>{statusBadge(r.status)}</td>
                <td>{r.last_translator || <span className="muted">预填/无</span>}</td>
                <td>
                  <button
                    className="btn small"
                    disabled={r.status !== 'submitted'}
                    onClick={() => openInspect(r)}
                  >
                    页面样例预览
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {inspect && (
        <div className="modal-mask" onClick={() => setInspect(null)}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>
                审核预览：{inspect.key}（{inspect.language}）
              </h3>
              <button className="btn small ghost" onClick={() => setInspect(null)}>
                关闭
              </button>
            </div>

            <div className="notice info">
              所属页面 <b>{inspect.page_code}</b>，语境标签 <b>{inspect.context_tag}</b>
              ；译稿基于原文 v{inspect.source_revision}
              {inspect.stale ? '（已过期，批准会被程序拒绝）' : '（当前版本）'}。
              请在下方样例中实际渲染确认含义，例如促销页 Save 应表达“节省费用”，文件页 Save 才是“保存文件”。
            </div>

            <div className="grid2">
              <div>
                <div className="form-row">
                  <label>原文模板</label>
                  <div className="raw-template">{prettyJson(inspect.source_template)}</div>
                </div>
                <div className="form-row">
                  <label>待审译稿</label>
                  <div className="raw-template">{prettyJson(inspect.target_template)}</div>
                </div>
                <div className="form-row">
                  <label>译者</label>
                  <div>{inspect.last_translator || '预填建议（无署名，须人工逐键确认）'}</div>
                </div>
              </div>
              <div>
                <div className="form-row">
                  <label>示例变量（可改，用于页面样例渲染）</label>
                  <textarea rows={4} value={varsText} onChange={(e) => setVarsText(e.target.value)} />
                </div>
                <button className="btn secondary small" onClick={doRender}>
                  渲染原文/译稿对照
                </button>
                <div style={{ marginTop: 12 }}>
                  {rendered.map((r, i) => (
                    <div key={i} className="preview-box" style={{ marginBottom: 8 }}>
                      <div className="muted">{r.side}</div>
                      {r.error ? (
                        <div className="err-text">{r.error}</div>
                      ) : (
                        <div className="rendered-text">{r.text}</div>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="form-row" style={{ marginTop: 8 }}>
              <label>审核意见（退回时请写明原因）</label>
              <input type="text" value={comment} onChange={(e) => setComment(e.target.value)} />
            </div>
            {error && <div className="err-text">{error}</div>}
            <div style={{ textAlign: 'right', marginTop: 10 }}>
              <button className="btn danger" onClick={() => decide(false)}>
                退回改译
              </button>{' '}
              <button className="btn" onClick={() => decide(true)}>
                确认批准
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
