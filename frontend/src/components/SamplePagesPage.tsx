import { useCallback, useEffect, useMemo, useState } from 'react'
import { api } from '../api'
import type { ReleaseBatch, SamplePage } from '../types'
import { prettyJson } from './shared'

export default function SamplePagesPage() {
  const [batches, setBatches] = useState<ReleaseBatch[]>([])
  const [batchId, setBatchId] = useState<number | ''>('')
  const [pageCode, setPageCode] = useState<'file' | 'promo'>('file')
  const [name, setName] = useState('Ada')
  const [count, setCount] = useState('3')
  const [amount, setAmount] = useState('¥20')
  const [data, setData] = useState<SamplePage | null>(null)
  const [error, setError] = useState('')

  const loadBatches = useCallback(async () => {
    const list = await api.listReleases()
    setBatches(list)
    if (list.length && batchId === '') setBatchId(list[0].id)
  }, [batchId])

  useEffect(() => {
    loadBatches().catch((e) => setError(e.message))
  }, [loadBatches])

  const variables = useMemo(() => {
    const vars: Record<string, unknown> = { name, amount }
    if (count.trim() !== '') {
      // 保留原始输入：非法输入交给后端规则报错，前端不静默处理
      const n = Number(count)
      vars.count = Number.isInteger(n) ? n : count
    }
    return vars
  }, [name, amount, count])

  const loadPage = useCallback(async () => {
    if (batchId === '') return
    setError('')
    try {
      setData(await api.samplePage(pageCode, Number(batchId), variables))
    } catch (e) {
      setError((e as Error).message)
    }
  }, [batchId, pageCode, variables])

  useEffect(() => {
    loadPage()
  }, [loadPage])

  const batch = batches.find((b) => b.id === batchId)
  const saveItems = data?.items.filter((i) => i.key.includes('.save.')) ?? []
  const resetItems = data?.items.filter((i) => i.key.includes('.reset.')) ?? []
  const demoItems =
    data?.items.filter((i) => !i.key.includes('.save.') && !i.key.includes('.reset.')) ?? []

  return (
    <div>
      <div className="page-head">
        <h2>虚构产品页面（实际加载发布批次语言包）</h2>
        <span className="hint">样例从所选批次快照取词 · 纯文本渲染不执行 HTML · 缺变量明确报错</span>
      </div>

      {error && <div className="notice err">{error}</div>}

      <div className="panel">
        <div className="toolbar">
          <label>
            发布批次
            <select value={batchId} onChange={(e) => setBatchId(Number(e.target.value))}>
              {batches.map((b) => (
                <option key={b.id} value={b.id}>
                  {b.batch_no}（{b.language}，回退 {b.fallback_count}）
                </option>
              ))}
            </select>
          </label>
          <div className="pill-tabs">
            <button
              className={pageCode === 'file' ? 'active' : ''}
              onClick={() => setPageCode('file')}
            >
              文件工作台
            </button>
            <button
              className={pageCode === 'promo' ? 'active' : ''}
              onClick={() => setPageCode('promo')}
            >
              促销活动页
            </button>
          </div>
          <label>
            姓名 name
            <input type="text" value={name} onChange={(e) => setName(e.target.value)} />
          </label>
          <label>
            数量 count（非负整数）
            <input
              type="text"
              value={count}
              style={{ width: 90 }}
              onChange={(e) => setCount(e.target.value)}
            />
          </label>
          <label>
            金额 amount
            <input type="text" value={amount} onChange={(e) => setAmount(e.target.value)} />
          </label>
        </div>

        {batches.length === 0 && (
          <div className="notice warn">
            还没有发布批次。请先用 PM 账号在“发布管理”生成一个批次，样例页面才能加载语言包。
          </div>
        )}

        {data && batch && (
          <div className={`product-page ${pageCode}`}>
            <div className="product-header">
              <h3>{pageCode === 'file' ? '📁 文件工作台' : '🎉 限时促销活动页'}</h3>
              <div>
                批次 {data.batch_no} · 语言 {data.language} · 变量 {prettyJson(variables)}
              </div>
            </div>
            <div className="product-body">
              <h3>带占位符 / 单复数的业务文案</h3>
              {demoItems.length === 0 && <div className="muted">本页无演示文案键</div>}
              {demoItems.map((it) => (
                <div key={it.key} className="preview-box" style={{ marginBottom: 10 }}>
                  <div className="muted mono" style={{ fontSize: 12 }}>
                    {it.key}
                    {it.is_fallback && <span className="fallback-flag">⚠ 缺译回退原文</span>}
                  </div>
                  {it.error ? (
                    <div className="err-text">渲染报错：{it.error}</div>
                  ) : (
                    <div className="rendered-text">{it.text}</div>
                  )}
                </div>
              ))}

              <h3 style={{ marginTop: 18 }}>
                Save 按钮 ×10（语境：{pageCode === 'file' ? '保存文件动作' : '节省费用动作'}）
              </h3>
              <div className="btn-grid">
                {saveItems.map((it) => (
                  <button key={it.key} className="product-btn save" type="button">
                    {it.error ? <span className="err-text">变量错误</span> : it.text}
                    {it.is_fallback && <span className="fallback-flag">回退</span>}
                    <span className="k">{it.key}</span>
                  </button>
                ))}
              </div>

              <h3 style={{ marginTop: 18 }}>Reset 按钮 ×10（语境：重置操作）</h3>
              <div className="btn-grid">
                {resetItems.map((it) => (
                  <button key={it.key} className="product-btn reset" type="button">
                    {it.error ? <span className="err-text">变量错误</span> : it.text}
                    {it.is_fallback && <span className="fallback-flag">回退</span>}
                    <span className="k">{it.key}</span>
                  </button>
                ))}
              </div>

              {data.errors.length > 0 && (
                <div className="notice err" style={{ marginTop: 14 }}>
                  本页有 {data.errors.length} 个键渲染失败（缺示例变量或数量非法），已明确报错，不会输出
                  undefined 或静默吃字：
                  <ul style={{ margin: '6px 0 0', paddingLeft: 18 }}>
                    {data.errors.map((e) => (
                      <li key={e.key} className="mono">
                        {e.key}: {e.error}
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
