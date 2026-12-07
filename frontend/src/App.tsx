import { useState } from 'react'
import { api, setUsername } from './api'
import type { LoginUser, Role } from './types'
import Login from './components/Login'
import KeysPage from './components/KeysPage'
import TranslatorPage from './components/TranslatorPage'
import ReviewPage from './components/ReviewPage'
import ReleasePage from './components/ReleasePage'
import SamplePagesPage from './components/SamplePagesPage'
import EventsPage from './components/EventsPage'
import TerminologyPage from './components/TerminologyPage'
import UsageCoveragePage from './components/UsageCoveragePage'
import TermTranslatorPage from './components/TermTranslatorPage'

type NavKey =
  | 'keys' | 'translator' | 'review' | 'release' | 'sample' | 'events'
  | 'terms' | 'usage' | 'termtrans'

const NAV: Array<{ key: NavKey; label: string; roles: Role[] }> = [
  { key: 'keys', label: '产品键编辑', roles: ['pm'] },
  { key: 'usage', label: '用法确认与覆盖', roles: ['pm'] },
  { key: 'translator', label: '译者工作区', roles: ['translator'] },
  { key: 'termtrans', label: '译者术语纠正', roles: ['translator'] },
  { key: 'review', label: '审核页面预览', roles: ['reviewer'] },
  { key: 'terms', label: '概念术语治理', roles: ['terminologist'] },
  { key: 'release', label: '发布管理', roles: ['pm'] },
  { key: 'sample', label: '虚构产品页面', roles: ['pm', 'translator', 'reviewer', 'terminologist'] },
  { key: 'events', label: '操作审计日志', roles: ['pm', 'translator', 'reviewer', 'terminologist'] },
]

export default function App() {
  const [user, setUser] = useState<LoginUser | null>(() => {
    const u = localStorage.getItem('i18n_user')
    return u ? (JSON.parse(u) as LoginUser) : null
  })
  const [nav, setNav] = useState<NavKey>('keys')

  function handleLogin(u: LoginUser) {
    localStorage.setItem('i18n_user', JSON.stringify(u))
    setUser(u)
    if (u.roles.includes('terminologist')) setNav('terms')
    else if (u.roles.includes('pm')) setNav('keys')
    else if (u.roles.includes('translator')) setNav('translator')
    else setNav('review')
  }

  async function handleLogout() {
    try {
      await api.logout()
    } catch {
      /* ignore */
    }
    setUsername(null)
    localStorage.removeItem('i18n_user')
    setUser(null)
  }

  if (!user) return <Login onLogin={handleLogin} />

  const visibleNav = NAV.filter((n) => n.roles.some((r) => user.roles.includes(r)))
  const activeNav = visibleNav.some((n) => n.key === nav) ? nav : visibleNav[0]?.key

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">本地化译审平台</div>
        <nav>
          {visibleNav.map((n) => (
            <button
              key={n.key}
              className={`nav-item ${activeNav === n.key ? 'active' : ''}`}
              onClick={() => setNav(n.key)}
            >
              {n.label}
            </button>
          ))}
        </nav>
        <div className="user-box">
          <b>{user.display_name}</b>
          <br />
          {user.username}（{user.roles.join(' / ')}）
          <br />
          <button onClick={handleLogout}>退出登录</button>
        </div>
      </aside>
      <main className="main">
        {activeNav === 'keys' && <KeysPage />}
        {activeNav === 'usage' && <UsageCoveragePage />}
        {activeNav === 'translator' && <TranslatorPage />}
        {activeNav === 'termtrans' && <TermTranslatorPage />}
        {activeNav === 'review' && <ReviewPage />}
        {activeNav === 'terms' && <TerminologyPage />}
        {activeNav === 'release' && <ReleasePage />}
        {activeNav === 'sample' && <SamplePagesPage />}
        {activeNav === 'events' && <EventsPage />}
      </main>
    </div>
  )
}
