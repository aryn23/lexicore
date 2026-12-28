import { Component, useEffect, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { post, refresh, setSignOut, setToken } from './api'
import { Auth, Loading, nice } from './ui'
import SignIn from './pages/SignIn'
import Dashboard from './pages/Dashboard'
import Research from './pages/Research'
import { Analyzer, Compare, DocumentView } from './pages/Documents'
import { CaseIntelligence, IntelligenceHome } from './pages/Intelligence'
import { DraftEditor, DraftHome, NewDraft } from './pages/Drafting'
import { CaseView, Cases, ClientView, Clients } from './pages/Practice'
import Calendar from './pages/Calendar'
import Knowledge from './pages/Knowledge'
import Settings from './pages/Settings'

const NAV = [['/', 'Dashboard'], ['/research', 'Legal Research'], ['/documents', 'Document Analyzer'], ['/intelligence', 'Case Intelligence'], ['/drafting', 'Legal Drafting'], ['/clients', 'Clients'], ['/cases', 'Cases'], ['/calendar', 'Calendar'], ['/knowledge', 'Knowledge Base'], ['/settings', 'Settings']]

class Boundary extends Component {
  state = { failed: false }
  static getDerivedStateFromError() { return { failed: true } }
  render() { return this.state.failed ? <div className="note err" role="alert">This page stopped working. <button className="link" onClick={() => location.reload()}>Reload</button></div> : this.props.children }
}

export default function App() {
  const [user, setUser] = useState(undefined)
  const [open, setOpen] = useState(false)
  const loc = useLocation()
  useEffect(() => { setSignOut(() => { setToken(null); setUser(null) }); refresh().then((d) => setUser(d.user)).catch(() => setUser(null)) }, [])
  useEffect(() => { setOpen(false); window.scrollTo(0, 0) }, [loc.pathname])
  if (user === undefined) return <Loading what="Opening LexiCore" />
  const enter = (d) => { setToken(d.access_token); setUser(d.user) }
  if (!user) return <SignIn enter={enter} />
  const signOut = async () => { try { await post('/auth/logout') } finally { setToken(null); setUser(null) } }
  return <Auth.Provider value={{ user, setUser }}>
    <div className="topbar"><Link to="/" className="brand">LexiCore</Link><button className="btn" aria-expanded={open} onClick={() => setOpen(true)}>Menu</button></div>
    <div className="shell">
      <aside className={`side${open ? ' open' : ''}`}>
        <div className="row between"><Link to="/" className="brand">LexiCore</Link>{open && <button className="btn" style={{ marginRight: 16 }} onClick={() => setOpen(false)}>Close</button>}</div>
        <div className="firm">{user.firm.name}</div>
        <nav aria-label="Main">{NAV.map(([to, l]) => <NavLink key={to} to={to} end={to === '/'}>{l}</NavLink>)}</nav>
        <div className="who"><b>{user.full_name}</b>{nice(user.role)} · <button className="link" onClick={signOut}>Sign out</button></div>
      </aside>
      <main className="main"><Boundary key={loc.pathname}><Routes>
        <Route path="/" element={<Dashboard />} /><Route path="/research" element={<Research />} />
        <Route path="/documents" element={<Analyzer />} /><Route path="/documents/compare" element={<Compare />} /><Route path="/documents/:id" element={<DocumentView />} />
        <Route path="/intelligence" element={<IntelligenceHome />} /><Route path="/intelligence/:id" element={<CaseIntelligence />} />
        <Route path="/drafting" element={<DraftHome />} /><Route path="/drafting/new/:category" element={<NewDraft />} /><Route path="/drafting/:id" element={<DraftEditor />} />
        <Route path="/clients" element={<Clients />} /><Route path="/clients/:id" element={<ClientView />} /><Route path="/cases" element={<Cases />} /><Route path="/cases/:id" element={<CaseView />} />
        <Route path="/calendar" element={<Calendar />} /><Route path="/knowledge" element={<Knowledge />} /><Route path="/settings" element={<Settings />} /><Route path="*" element={<Navigate to="/" replace />} />
      </Routes></Boundary></main>
    </div>
  </Auth.Provider>
}
