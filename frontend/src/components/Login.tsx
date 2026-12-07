import { useState } from 'react'
import { api, setUsername } from '../api'
import type { LoginUser } from '../types'

const ACCOUNTS = [
  { username: 'pm', password: 'pm123', desc: '产品经理：键管理、用法确认/覆盖、发布' },
  { username: 'trans', password: 'trans123', desc: '译者：工作区、术语逐处片段确认与纠正' },
  { username: 'rev', password: 'rev123', desc: '审核人：页面样例预览、批准/退回' },
  { username: 'term', password: 'term123', desc: '术语负责人：概念/译法/禁用词批准、逐项例外' },
  { username: 'dual', password: 'dual123', desc: '双职账号：验证译审同人阻断' },
]

export default function Login({ onLogin }: { onLogin: (u: LoginUser) => void }) {
  const [username, setU] = useState('pm')
  const [password, setP] = useState('pm123')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function doLogin(e: React.FormEvent) {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const user = await api.login(username, password)
      setUsername(user.username)
      onLogin(user)
    } catch (err) {
      setError((err as Error).message)
    } finally {
      setLoading(false)
    }
  }

  return (
    <div className="login-wrap">
      <form className="login-card" onSubmit={doLogin}>
        <h1>产品本地化译审平台</h1>
        <p className="sub">消息键 · 语境 · 译稿 · 审核 · 发布批次（演示环境，不接翻译服务）</p>
        <label>账号</label>
        <input value={username} onChange={(e) => setU(e.target.value)} autoFocus />
        <label>密码</label>
        <input type="password" value={password} onChange={(e) => setP(e.target.value)} />
        {error && <div className="err">{error}</div>}
        <button className="btn" style={{ marginTop: 18, width: '100%' }} disabled={loading}>
          {loading ? '登录中…' : '登录'}
        </button>
        <div className="login-hint">
          {ACCOUNTS.map((a) => (
            <div key={a.username}>
              <code>{a.username}</code> / <code>{a.password}</code> — {a.desc}
            </div>
          ))}
        </div>
      </form>
    </div>
  )
}
