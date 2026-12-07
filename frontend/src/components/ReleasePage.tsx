import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { ReleaseBatch, TermReleaseGate } from '../types'
import { prettyJson } from './shared'

const LANGS = ['zh-CN', 'fr-FR']

export default function ReleasePage() {
  const [language, setLanguage] = useState('zh-CN')
  const [batches, setBatches] = useState<ReleaseBatch[]>([])
  const [detail, setDetail] = useState<ReleaseBatch | null>(null)
  const [pkg, setPkg] = useState<Awaited<ReturnType<typeof api.releasePackage>> | null>(null)
  const [gate, setGate] = useState<TermReleaseGate | null>(null)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  const load = useCallback(async () => {
    setBatches(await api.listReleases())
  }, [])

  const loadGate = useCallback(async () => {
    try {
      setGate(await api.termReleaseGate(language))
    } catch {
      setGate(null)
    }
  }, [language])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  useEffect(() => {
    loadGate()
  }, [loadGate])

  async function createBatch() {
    setError('')
    setInfo('')
    try {
      const batch = await api.createRelease(language)
      setInfo(
        `批次 ${batch.batch_no} 已生成：已批 ${batch.translated_count} 条，缺译回退 ${batch.fallback_count} 条（回退项已明确标识）；术语清单已冻结 ${batch.term_manifest?.length ?? 0} 个概念版本`,
      )
      await load()
      setDetail(batch)
    } catch (e) {
      setError((e as Error).message)
    }
  }

  async function openDetail(b: ReleaseBatch) {
    const full = await api.getRelease(b.id)
    setDetail(full)
    setPkg(await api.releasePackage(b.id))
  }

  function downloadPackage() {
    if (!pkg) return
    const blob = new Blob([prettyJson(pkg)], { type: 'application/json' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = `${pkg.batch_no}.json`
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div>
      <div className="page-head">
        <h2>发布管理（PM）</h2>
        <span className="hint">按目标语言冻结完整语言包 · 未审稿不得进包 · 缺译固定回退原文并标识</span>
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
          <button className="btn" onClick={createBatch}>
            生成发布批次
          </button>
          <span className="muted">
            批次快照逐键记录原文版本、语境与译文；生成后再改原文不影响该批次，新旧原文不会混入。
          </span>
        </div>
        {gate && gate.has_term_data && (
          <div className={`notice ${gate.ready ? 'ok' : 'err'}`} style={{ marginTop: 0 }}>
            术语就绪闸门（{language}）：{gate.ready ? '扫描与显式两路线均已核实，可发布' : '未就绪，生成批次会被后端拦截'}
            <span className="muted" style={{ marginLeft: 8 }}>
              扫描 违规{gate.scan.violation_count}/阻塞{gate.scan.blocker_count} ；显式 违规{gate.explicit.violation_count}/阻塞{gate.explicit.blocker_count}
              （无报错 ≠ 全部用法已核实）
            </span>
          </div>
        )}
        <table>
          <thead>
            <tr>
              <th>批次号</th>
              <th>语言</th>
              <th>总键数</th>
              <th>已批译文</th>
              <th>缺译回退</th>
              <th>创建人/时间</th>
              <th>操作</th>
            </tr>
          </thead>
          <tbody>
            {batches.map((b) => (
              <tr key={b.id}>
                <td className="mono">{b.batch_no}</td>
                <td>{b.language}</td>
                <td>{b.total_keys}</td>
                <td style={{ color: 'var(--ok)', fontWeight: 600 }}>{b.translated_count}</td>
                <td style={{ color: b.fallback_count ? 'var(--danger)' : undefined, fontWeight: 600 }}>
                  {b.fallback_count}
                </td>
                <td>
                  {b.created_by}
                  <br />
                  <span className="muted">{b.created_at.replace('T', ' ').slice(0, 19)}</span>
                </td>
                <td>
                  <button className="btn small secondary" onClick={() => openDetail(b)}>
                    查看快照/语言包
                  </button>
                </td>
              </tr>
            ))}
            {batches.length === 0 && (
              <tr>
                <td colSpan={7} className="muted">
                  还没有发布批次
                </td>
              </tr>
            )}
          </tbody>
        </table>
      </div>

      {detail && (
        <div className="modal-mask" onClick={() => setDetail(null)}>
          <div className="modal wide" onClick={(e) => e.stopPropagation()}>
            <div className="modal-head">
              <h3>
                批次 {detail.batch_no}（{detail.language}）
              </h3>
              <button className="btn small ghost" onClick={() => setDetail(null)}>
                关闭
              </button>
            </div>

            {detail.missing_keys && detail.missing_keys.length > 0 && (
              <div className="notice warn">
                <b>缺译清单（{detail.missing_keys.length}）：</b>
                <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                  {detail.missing_keys.map((m) => (
                    <li key={m.key} className="mono">
                      {m.key} — {m.reason}
                    </li>
                  ))}
                </ul>
              </div>
            )}

            <table>
              <thead>
                <tr>
                  <th>键</th>
                  <th>页面/语境</th>
                  <th>原文版本</th>
                  <th>语言包文本</th>
                  <th>来源</th>
                  <th>审核人</th>
                </tr>
              </thead>
              <tbody>
                {detail.items.map((it) => (
                  <tr key={it.key}>
                    <td className="mono">{it.key}</td>
                    <td>
                      {it.page_code}
                      <br />
                      <span className="badge ctx">{it.context_tag}</span>
                    </td>
                    <td>v{it.source_revision}</td>
                    <td className="mono" style={{ maxWidth: 280 }}>
                      {prettyJson(it.target_template)}
                    </td>
                    <td>
                      {it.is_fallback ? (
                        <span className="badge fallback">缺译·回退原文</span>
                      ) : (
                        <span className="badge approved">已批译文</span>
                      )}
                    </td>
                    <td>{it.reviewer || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>

            {pkg && (
              <div style={{ marginTop: 16 }}>
                <div className="toolbar">
                  <h3 style={{ margin: 0 }}>语言包 JSON（样例页面实际加载的内容）</h3>
                  <button className="btn small" onClick={downloadPackage}>
                    下载
                  </button>
                </div>
                {pkg.fallback_keys.length > 0 && (
                  <div className="notice err">
                    fallback_keys 标识：{pkg.fallback_keys.join(', ')}
                  </div>
                )}
                <div className="code-block">{prettyJson(pkg)}</div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
