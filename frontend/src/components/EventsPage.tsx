import { useCallback, useEffect, useState } from 'react'
import { api } from '../api'
import type { EventRow } from '../types'
import { formatTime } from './shared'

export default function EventsPage() {
  const [rows, setRows] = useState<EventRow[]>([])
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setRows(await api.events(200))
  }, [])

  useEffect(() => {
    load().catch((e) => setError(e.message))
  }, [load])

  return (
    <div>
      <div className="page-head">
        <h2>操作审计日志</h2>
        <span className="hint">录入 / 预填 / 提交 / 退回 / 批准 / 发布全部留痕，可追到人和批次</span>
      </div>
      {error && <div className="notice err">{error}</div>}
      <div className="panel">
        <button className="btn small ghost" onClick={() => load().catch((e) => setError(e.message))}>
          刷新
        </button>
        <table style={{ marginTop: 10 }}>
          <thead>
            <tr>
              <th>时间</th>
              <th>操作人</th>
              <th>动作</th>
              <th>对象</th>
              <th>详情</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.id}>
                <td style={{ whiteSpace: 'nowrap' }}>{formatTime(r.created_at)}</td>
                <td>{r.actor}</td>
                <td className="mono">{r.action}</td>
                <td className="mono">{r.target}</td>
                <td className="mono" style={{ fontSize: 12 }}>
                  {r.detail}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  )
}
