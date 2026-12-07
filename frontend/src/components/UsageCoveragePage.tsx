import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { TermConcept, TermCoverage, TermOccurrence, TermReleaseGate, TermUncovered } from '../types'

const LANGS = ['zh-CN', 'fr-FR']
const STATUS_LABEL: Record<string, string> = {
  pending_candidate: '待确认候选',
  active: '已核语义',
  rejected: '已排除(普通词)',
  broken: '源文失配待重挂',
}

export default function UsageCoveragePage() {
  const [lang, setLang] = useState('zh-CN')
  const [concepts, setConcepts] = useState<TermConcept[]>([])
  const [occs, setOccs] = useState<TermOccurrence[]>([])
  const [uncovered, setUncovered] = useState<TermUncovered[]>([])
  const [coverage, setCoverage] = useState<TermCoverage | null>(null)
  const [gate, setGate] = useState<TermReleaseGate | null>(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [filter, setFilter] = useState('')
  const [reattach, setReattach] = useState<Record<number, { start: string; end: string }>>({})

  const load = useCallback(async () => {
    const [cs, os, us, cov, g] = await Promise.all([
      api.listConcepts(),
      api.termOccurrences(filter ? { status: filter } : undefined),
      api.termUncovered(lang),
      api.termCoverage(lang),
      api.termReleaseGate(lang),
    ])
    setConcepts(cs)
    setOccs(os)
    setUncovered(us)
    setCoverage(cov)
    setGate(g)
  }, [lang, filter])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  async function loadFixture() {
    setError('')
    try {
      const r = await api.loadDemoFixture()
      setInfo(r.loaded ? '已载入 Port 演示：net/trv 各 5 键 + 网络/港口两个草稿概念（待术语负责人批准）' : '演示数据已存在，跳过')
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function scan() {
    setError('')
    try {
      const r = await api.termScan()
      setInfo(`扫描完成：新增 ${r.created_candidates} 个待确认候选。同形普通词会产生提醒，须人工确认概念或排除。`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function confirm(o: TermOccurrence, conceptId: number) {
    setError('')
    try {
      await api.termConfirm(o.id, conceptId, '产品确认概念')
      setInfo(`已把 ${o.key} 的用法确认为概念 #${conceptId}`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function reject(o: TermOccurrence) {
    setError('')
    try {
      await api.termReject(o.id, '同形普通词，排除出术语检查')
      setInfo(`已排除 ${o.key} 的该用法`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function annotate(u: TermUncovered, conceptId: number) {
    setError('')
    try {
      await api.termAnnotate({ key_id: u.key_id, branch: u.branch, start: u.start, end: u.end, concept_id: conceptId })
      setInfo(`已在 ${u.key} 显式标注概念 #${conceptId}（码点 ${u.start}:${u.end}）`)
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function doReattach(o: TermOccurrence) {
    const v = reattach[o.id]
    const start = Number(v?.start)
    const end = Number(v?.end)
    if (Number.isNaN(start) || Number.isNaN(end)) {
      setError('请填写重挂的码点起止下标')
      return
    }
    setError('')
    try {
      const r = await api.termReattach(o.id, o.branch, start, end)
      setInfo(`已重挂 ${o.key} 到当前原文码点 ${start}:${end}，旧译文片段已作废，待译者重划`)
      setReattach((m) => ({ ...m, [o.id]: { start: String(r.start), end: String(r.end) } }))
      await load()
    } catch (e) {
      setError((e as Error).message)
    }
  }

  function guessReattach(o: TermOccurrence) {
    const idx = o.context_text.toLowerCase().indexOf(o.excerpt.toLowerCase())
    if (idx < 0) return { start: '', end: '' }
    return { start: String(idx), end: String(idx + o.excerpt.length) }
  }

  return (
    <div>
      <div className="page-head">
        <h2>用法确认与术语覆盖（PM）</h2>
        <span className="hint">扫描候选人工定概念 · 或在稳定码点显式标注 · 源文失配必须重挂 · 公开未覆盖消息</span>
      </div>
      {info && <div className="notice ok">{info}</div>}
      {error && <div className="notice err">{error}</div>}

      <div className="panel">
        <div className="toolbar">
          <button className="btn" onClick={loadFixture}>载入 Port 演示数据</button>
          <button className="btn secondary" onClick={scan}>扫描登记词形（生成候选）</button>
          <label>语言
            <select value={lang} onChange={(e) => setLang(e.target.value)}>
              {LANGS.map((l) => <option key={l}>{l}</option>)}
            </select>
          </label>
          <label>用法状态
            <select value={filter} onChange={(e) => setFilter(e.target.value)}>
              <option value="">全部</option>
              {Object.entries(STATUS_LABEL).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
            </select>
          </label>
        </div>

        {coverage && (
          <div className="stat-cards" style={{ marginBottom: 14 }}>
            <div className="stat-card"><div className="num">{coverage.active_usages}</div><div className="lbl">已核语义用法</div></div>
            <div className="stat-card"><div className="num">{coverage.pending_candidates}</div><div className="lbl">待确认候选</div></div>
            <div className="stat-card"><div className="num">{coverage.rejected_ordinary}</div><div className="lbl">已排除普通词</div></div>
            <div className="stat-card"><div className="num">{coverage.broken_need_reattach}</div><div className="lbl">失配待重挂</div></div>
            <div className="stat-card"><div className="num">{coverage.uncovered_span_count}</div><div className="lbl">未覆盖码点</div></div>
            <div className="stat-card"><div className="num">{coverage.segment_confirmed}/{coverage.segment_total}</div><div className="lbl">译文片段已确认</div></div>
          </div>
        )}

        {gate && (
          <div className={`notice ${gate.ready ? 'ok' : 'warn'}`}>
            <b>发布术语闸门（{lang}）：{gate.ready ? '两路线就绪，可发布' : '未就绪，发布将被拦截'}</b>
            <div style={{ fontSize: 12, marginTop: 6 }}>
              扫描路线 {gate.scan.ready ? '✓' : '✗'}（违规 {gate.scan.violation_count} / 阻塞 {gate.scan.blocker_count}）；
              显式路线 {gate.explicit.ready ? '✓' : '✗'}（违规 {gate.explicit.violation_count} / 阻塞 {gate.explicit.blocker_count}）。
              无报错 ≠ 全部用法已核实。
            </div>
            {!gate.ready && (
              <details style={{ marginTop: 6 }}>
                <summary>查看阻塞项</summary>
                <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {[...gate.scan.blockers, ...gate.explicit.blockers].map((b, i) => (
                    <li key={i} className="mono" style={{ fontSize: 12 }}>{b}</li>
                  ))}
                </ul>
              </details>
            )}
          </div>
        )}
      </div>

      <div className="panel">
        <h3>未覆盖 / 可显式标注的码点（{uncovered.length}）</h3>
        <div className="muted" style={{ fontSize: 12, marginBottom: 8 }}>
          显式路线：产品先在此标出概念，检查只针对已核语义用法；原文新增/改动后须补标，否则这里会持续暴露未覆盖。
        </div>
        <table>
          <thead><tr><th>消息键</th><th>分支/码点</th><th>原句（高亮命中）</th><th>候选概念</th><th>显式标注</th></tr></thead>
          <tbody>
            {uncovered.slice(0, 40).map((u, i) => (
              <tr key={`${u.key_id}-${u.branch}-${u.start}-${i}`}>
                <td className="mono">{u.key}</td>
                <td className="mono">{u.branch}[{u.start}:{u.end}]</td>
                <td style={{ maxWidth: 360 }}>
                  {u.context_text.slice(0, u.start)}
                  <mark style={{ background: '#fff1b8' }}>{u.context_text.slice(u.start, u.end)}</mark>
                  {u.context_text.slice(u.end)}
                </td>
                <td>{u.candidate_concept_nos.join(' / ')}</td>
                <td>
                  <AnnotateButton concepts={concepts} defaultId={u.candidate_concept_id} onPick={(cid) => annotate(u, cid)} />
                </td>
              </tr>
            ))}
            {uncovered.length === 0 && <tr><td colSpan={5} className="muted">当前没有未覆盖码点（或尚未载入/批准概念）</td></tr>}
          </tbody>
        </table>
      </div>

      <div className="panel">
        <h3>全部用法记录（{occs.length}）</h3>
        <table>
          <thead><tr><th>消息键</th><th>路线</th><th>状态</th><th>原句/码点</th><th>概念</th><th>操作</th></tr></thead>
          <tbody>
            {occs.map((o) => (
              <tr key={o.id}>
                <td className="mono">{o.key}<div className="muted" style={{ fontSize: 11 }}>{o.branch}[{o.start}:{o.end}] rev{o.revision}</div></td>
                <td><span className="badge ctx">{o.route === 'scan' ? '扫描' : '显式'}</span></td>
                <td><span className={`badge ${o.status === 'active' ? 'approved' : o.status === 'broken' ? 'fallback' : 'draft'}`}>{STATUS_LABEL[o.status] ?? o.status}</span></td>
                <td style={{ maxWidth: 320, fontSize: 12 }}>
                  <div className="mono">“{o.excerpt}”</div>
                  <div className="muted">{o.context_text}</div>
                  {o.status === 'broken' && <div className="err-text">失配：{o.decision_note}</div>}
                </td>
                <td>{o.concept_no ?? <span className="muted">未定</span>}</td>
                <td style={{ whiteSpace: 'nowrap' }}>
                  {o.status === 'pending_candidate' && (
                    <>
                      <ConfirmPick concepts={concepts} onPick={(cid) => confirm(o, cid)} />{' '}
                      <button className="btn small danger" onClick={() => reject(o)}>排除为普通词</button>
                    </>
                  )}
                  {o.status === 'broken' && (
                    <div>
                      <input style={{ width: 64 }} placeholder="start"
                        value={reattach[o.id]?.start ?? guessReattach(o).start}
                        onChange={(e) => setReattach((m) => ({ ...m, [o.id]: { ...(m[o.id] ?? guessReattach(o)), start: e.target.value } }))} />
                      <input style={{ width: 64 }} placeholder="end"
                        value={reattach[o.id]?.end ?? guessReattach(o).end}
                        onChange={(e) => setReattach((m) => ({ ...m, [o.id]: { ...(m[o.id] ?? guessReattach(o)), end: e.target.value } }))} />
                      <button className="btn small" onClick={() => doReattach(o)}>重挂</button>
                    </div>
                  )}
                  {(o.status === 'active' || o.status === 'rejected') && <span className="muted">{o.confirmed_by ? `由 ${o.confirmed_by} 处理` : ''}</span>}
                </td>
              </tr>
            ))}
            {occs.length === 0 && <tr><td colSpan={6} className="muted">还没有用法。先扫描或在上方显式标注。</td></tr>}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function AnnotateButton({ concepts, defaultId, onPick }: { concepts: TermConcept[]; defaultId: number; onPick: (id: number) => void }) {
  const [cid, setCid] = useState(defaultId)
  return (
    <span>
      <select style={{ width: 130 }} value={cid} onChange={(e) => setCid(Number(e.target.value))}>
        {concepts.map((c) => <option key={c.id} value={c.id}>{c.concept_no} {c.name}</option>)}
      </select>{' '}
      <button className="btn small" onClick={() => onPick(cid)}>标注</button>
    </span>
  )
}

function ConfirmPick({ concepts, onPick }: { concepts: TermConcept[]; onPick: (id: number) => void }) {
  const [cid, setCid] = useState(concepts[0]?.id ?? 0)
  return (
    <span>
      <select style={{ width: 130 }} value={cid} onChange={(e) => setCid(Number(e.target.value))}>
        {concepts.map((c) => <option key={c.id} value={c.id}>{c.concept_no} {c.name}</option>)}
      </select>{' '}
      <button className="btn small" disabled={!cid} onClick={() => onPick(cid)}>确认概念</button>
    </span>
  )
}
