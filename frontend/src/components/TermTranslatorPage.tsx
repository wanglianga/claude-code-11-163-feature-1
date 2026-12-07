import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { TermCheckRun, TermConcept, TermOccurrence, TranslationDto } from '../types'
import { prettyJson, tryParseJson } from './shared'

const LANGS = ['zh-CN', 'fr-FR']

export default function TermTranslatorPage() {
  const [lang, setLang] = useState('zh-CN')
  const [concepts, setConcepts] = useState<TermConcept[]>([])
  const [occs, setOccs] = useState<TermOccurrence[]>([])
  const [translations, setTranslations] = useState<TranslationDto[]>([])
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [segInput, setSegInput] = useState<Record<number, string>>({})
  const [editTarget, setEditTarget] = useState<{ occ: TermOccurrence; text: string } | null>(null)
  const [run, setRun] = useState<TermCheckRun | null>(null)

  const load = useCallback(async () => {
    const [cs, os, ts] = await Promise.all([
      api.listConcepts(),
      api.termOccurrences({ status: 'active' }),
      api.translations(lang),
    ])
    setConcepts(cs)
    setOccs(os)
    setTranslations(ts)
  }, [lang])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  const trByKey = new Map(translations.map((t) => [t.key, t]))
  const conceptById = new Map(concepts.map((c) => [c.id, c]))

  async function saveSegment(o: TermOccurrence) {
    const text = (segInput[o.id] ?? '').trim()
    if (!text) {
      setError('请填写从当前译稿划出的对应片段（必须是译稿子串）')
      return
    }
    setError('')
    try {
      await api.termManualSegment(o.id, lang, text)
      setInfo(`已确认 ${o.key} 的译文片段“${text}”，检查只核这一片段，不以消息别处用词掩盖本处`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function confirmPending(o: TermOccurrence) {
    const seg = o.segments.find((s) => s.language === lang)
    if (!seg) return
    setError('')
    try {
      await api.termConfirmSegment(seg.id)
      setInfo(`已确认预划片段：${o.key}`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function saveTargetAndSegment() {
    if (!editTarget) return
    const parsed = tryParseJson(editTarget.text)
    if (!parsed.ok) {
      setError(`译稿不是合法 JSON：${parsed.error}`)
      return
    }
    const tr = trByKey.get(editTarget.occ.key)
    if (!tr) return
    setError('')
    try {
      await api.saveDraft(tr.id, parsed.value)
      setInfo(`已保存 ${editTarget.occ.key} 草稿，请重新划出对应片段（旧片段可能已失效）`)
      setEditTarget(null)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function runCheck() {
    setError('')
    try {
      setRun(await api.termRunCheck(lang, 'scan'))
    } catch (e) {
      setError((e as Error).message)
    }
  }

  return (
    <div>
      <div className="page-head">
        <h2>译者术语逐处纠正</h2>
        <span className="hint">检查只落在已核语义用法的对应译文片段 · 禁用词逐处定位 · 不以别处正确词掩盖本处错误</span>
      </div>
      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      <div className="panel">
        <div className="toolbar">
          <label>目标语言
            <select value={lang} onChange={(e) => setLang(e.target.value)}>
              {LANGS.map((l) => <option key={l}>{l}</option>)}
            </select>
          </label>
          <button className="btn secondary" onClick={runCheck}>对当前语言跑一次术语检查</button>
        </div>

        {run && (
          <div className={`notice ${run.ready ? 'ok' : 'warn'}`}>
            检查结论：{run.ready ? '就绪' : '未就绪'}（违规 {run.findings_count} / 待处理 {run.pending_count}）。
            {run.notice}
            {run.blockers.length > 0 && (
              <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                {run.blockers.map((b, i) => <li key={i} className="mono" style={{ fontSize: 12 }}>{b}</li>)}
              </ul>
            )}
          </div>
        )}

        <table>
          <thead>
            <tr><th>消息键/原文用法</th><th>概念规则（允许/禁用）</th><th>当前译稿</th><th>对应片段</th><th>操作</th></tr>
          </thead>
          <tbody>
            {occs.map((o) => {
              const concept = o.concept_id ? conceptById.get(o.concept_id) : undefined
              const rule = concept?.rules.find((r) => r.language === lang)
              const tr = trByKey.get(o.key)
              const seg = o.segments.find((s) => s.language === lang)
              const myFinding = run?.findings?.find((f) => f.key === o.key)
              const stale = seg ? seg.rule_version !== (concept?.current_version ?? 0) : false
              return (
                <tr key={o.id}>
                  <td style={{ maxWidth: 240 }}>
                    <div className="mono"><b>{o.key}</b></div>
                    <div className="muted" style={{ fontSize: 12 }}>{o.context_text}</div>
                    <div>命中原文：<mark style={{ background: '#fff1b8' }}>{o.excerpt}</mark> <span className="muted">{o.branch}[{o.start}:{o.end}]</span></div>
                  </td>
                  <td style={{ fontSize: 12 }}>
                    <div>{o.concept_no} {concept?.name}</div>
                    <div style={{ color: 'var(--ok)' }}>允许：{rule?.allowed_terms.join('、') || '—'}</div>
                    <div style={{ color: 'var(--danger)' }}>禁用：{rule?.forbidden_terms.join('、') || '—'}</div>
                    {!concept?.current_version && <div className="err-text">概念尚未批准，暂不能核查</div>}
                  </td>
                  <td className="mono" style={{ maxWidth: 200 }}>
                    {tr?.target_template == null ? <span className="muted">（空，请先在译者工作区翻译）</span> : prettyJson(tr.target_template)}
                    {tr && (
                      <div><button className="btn small ghost" onClick={() => setEditTarget({ occ: o, text: prettyJson(tr.target_template) })}>改译文</button></div>
                    )}
                  </td>
                  <td style={{ maxWidth: 200 }}>
                    {seg ? (
                      <>
                        <div className="mono">“{seg.segment}”</div>
                        <span className={`badge ${seg.status === 'confirmed' ? 'approved' : 'draft'}`}>
                          {seg.status === 'confirmed' ? '已确认' : '待确认'}
                        </span>
                        {stale && <div className="err-text">规则已更新到 v{concept?.current_version}，须重新确认</div>}
                      </>
                    ) : (
                      <span className="muted">尚未划片段</span>
                    )}
                    <input style={{ width: '100%', marginTop: 6 }} placeholder="从译稿划出对应片段，如 端口"
                      value={segInput[o.id] ?? seg?.segment ?? ''}
                      onChange={(e) => setSegInput((m) => ({ ...m, [o.id]: e.target.value }))} />
                  </td>
                  <td style={{ whiteSpace: 'nowrap' }}>
                    <button className="btn small" disabled={!concept?.current_version} onClick={() => saveSegment(o)}>
                      {seg ? '重新划/确认片段' : '划出并确认片段'}
                    </button>
                    {seg && seg.status === 'pending' && (
                      <div style={{ marginTop: 6 }}><button className="btn small secondary" onClick={() => confirmPending(o)}>确认预划片段</button></div>
                    )}
                    {myFinding && (
                      <div className="notice err" style={{ marginTop: 6, padding: 6 }}>
                        {myFinding.bad_term ? `禁用词：${myFinding.bad_term}` : myFinding.message}
                      </div>
                    )}
                  </td>
                </tr>
              )
            })}
            {occs.length === 0 && <tr><td colSpan={5} className="muted">还没有已核语义用法。请先由 PM 在“用法确认与覆盖”页扫描确认或显式标注。</td></tr>}
          </tbody>
        </table>
      </div>

      {editTarget && (
        <div className="modal-mask" onClick={() => setEditTarget(null)}>
          <div className="modal" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>纠正译文：{editTarget.occ.key}（{lang}）</h3>
              <button className="btn small ghost" onClick={() => setEditTarget(null)}>关闭</button>
            </div>
            <div className="notice info">保存为草稿后回到列表，按新译稿重新“划出并确认片段”。系统不会全局替换任何已审译文。</div>
            <textarea rows={5} value={editTarget.text} onChange={(e) => setEditTarget({ ...editTarget, text: e.target.value })} />
            {error && <div className="err-text">{error}</div>}
            <div style={{ textAlign: 'right', marginTop: 10 }}><button className="btn" onClick={saveTargetAndSegment}>保存草稿</button></div>
          </div>
        </div>
      )}
    </div>
  )
}
