import { useState } from 'react'
import { http, patch, post } from '../api'
import { Activity, Err, Form, Head, Load, Modal, Panel, Tabs, Tag, nice, useAction, useAuth, useLoad, when } from '../ui'

const ROLES = ['admin', 'partner', 'associate', 'paralegal'].map((r) => [r, nice(r)])
export default function Settings() {
  const { user } = useAuth(), [tab, setTab] = useState('firm'), senior = ['admin', 'partner'].includes(user.role)
  return <><Head title="Settings" /><Tabs value={tab} onChange={setTab} items={[['firm', 'Firm and AI'], ['team', 'Team'], ['password', 'Password'], ...(senior ? [['audit', 'Audit log']] : [])]} />{tab === 'firm' ? <Firm /> : tab === 'team' ? <Team /> : tab === 'password' ? <Password /> : <Audit />}</>
}

function Firm() {
  const { user, setUser } = useAuth(), act = useAction(), admin = user.role === 'admin', on = user.firm.external_ai_allowed
  const flip = () => { if (!on && !confirm('Allow case documents, extracts and draft passages to be sent to Google Gemini when an AI feature uses them? Check your client agreements first.')) return; act.run(async () => setUser(await patch('/firm', { external_ai_allowed: !on }))) }
  return <div className="stack" style={{ maxWidth: 760, gap: 18 }}><Panel title="AI provider" pad><p>{user.ai.configured ? <>Gemini is connected, using <b>{user.ai.model}</b>.</> : <>No Gemini API key is set, so LexiCore runs in <b>local mode</b>. Search, extraction, comparison, risk checks and templates all work. Answers are quoted passages.</>}</p>{!user.ai.configured && <p className="muted">To connect Gemini, the server owner sets GEMINI_API_KEY in backend/.env and restarts the backend.</p>}
    <label className="check"><input type="checkbox" checked={on} disabled={!admin || act.busy} onChange={flip} /><span><b>Allow firm documents to be sent to Gemini</b><br /><span className="muted">Off: only public judgments and Acts can go to Gemini, along with the question as typed. Case documents and drafts are processed on this server. {!admin && 'Only an admin can change this.'}</span></span></label><Err>{act.error}</Err></Panel>
    <Panel title="Firm details" pad>{admin ? <Form key={user.firm.name} initial={user.firm} fields={[['name', 'Firm name', 'text', { required: true, min: 2 }], ['city', 'City']]} submit={(v) => patch('/firm', v)} onDone={(u) => u && setUser(u)} /> : <p>{user.firm.name}{user.firm.city && `, ${user.firm.city}`}</p>}</Panel></div>
}

function Team() {
  const { user } = useAuth(), s = useLoad('/users'), act = useAction(), [add, setAdd] = useState(false), admin = user.role === 'admin'
  const edit = (u, b) => act.run(async () => { await patch(`/users/${u.id}`, b); await s.reload(true) })
  return <div className="stack"><div className="row between"><p className="muted prose">Admins manage people and see every document. Partners see everything except private files. Associates and paralegals see firm-wide files, plus team files for their own cases. Only advocates can review contradictions.</p>{admin && <button className="btn primary" onClick={() => setAdd(true)}>Add team member</button>}</div><Err>{act.error}</Err>
    <Load state={s}>{(d) => <Panel><div className="scroll"><table><thead><tr><th>Name</th><th>Email</th><th>Role</th><th>Access</th></tr></thead><tbody>{d.map((u) => <tr key={u.id}><td>{u.full_name}{u.id === user.id && <span className="muted"> (you)</span>}</td><td>{u.email}</td><td>{admin ? <select aria-label={`Role of ${u.full_name}`} value={u.role} disabled={act.busy} onChange={(e) => edit(u, { role: e.target.value })}>{ROLES.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select> : nice(u.role)}</td><td>{admin && u.id !== user.id ? <button className="link" onClick={() => edit(u, { is_active: !u.is_active })}>{u.is_active ? 'Remove access' : 'Restore access'}</button> : <Tag>{u.is_active ? 'Active' : 'No access'}</Tag>}</td></tr>)}</tbody></table></div></Panel>}</Load>
    {add && <Modal title="Add team member" onClose={() => setAdd(false)}><Form fields={[['full_name', 'Name', 'text', { required: true, min: 2 }], ['role', 'Role', 'select', { options: [...ROLES].reverse(), quiet: true }], ['email', 'Email', 'email', { required: true, wide: true }], ['password', 'First password, at least 10 characters', 'password', { required: true, min: 10, wide: true, auto: 'new-password' }]]} submit={(v) => post('/users', v)} onDone={() => { setAdd(false); s.reload(true) }} /></Modal>}</div>
}

function Password() {
  const [ok, setOk] = useState(0)
  return <div style={{ maxWidth: 560 }} className="stack">{ok > 0 && <div className="note" role="status">Password changed. Your other sessions were signed out.</div>}<Panel title="Change password"><Form key={ok} label="Change password" fields={[['current', 'Current password', 'password', { required: true, wide: true, auto: 'current-password' }], ['new', 'New password, at least 10 characters', 'password', { required: true, min: 10, wide: true, auto: 'new-password' }]]} submit={(v) => http.post('/auth/password', v)} onDone={(r) => r && setOk(ok + 1)} /></Panel></div>
}

function Audit() {
  const [action, setAction] = useState(''), s = useLoad('/audit', { action }), act = useAction()
  const more = () => act.run(async () => { const r = await http.get('/audit', { params: { action, before: s.data.at(-1).id } }); s.set([...s.data, ...r.data]) })
  return <div className="stack"><div className="filters"><select aria-label="Type of action" value={action} onChange={(e) => setAction(e.target.value)}>{[['', 'All actions'], ['document', 'Documents'], ['case', 'Cases'], ['ai', 'AI use'], ['draft', 'Drafts'], ['user', 'Permissions'], ['auth', 'Sign-ins']].map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select><p className="muted">Entries cannot be edited or deleted.</p></div><Err>{act.error}</Err>
    <Load state={s}>{(d) => d.length ? <><Panel><div className="scroll"><table><thead><tr><th>Time</th><th>Action</th><th>Details</th><th>Address</th></tr></thead><tbody>{d.map((a) => <tr key={a.id}><td className="num" style={{ whiteSpace: 'nowrap' }}>{when(a.at)}</td><td><Activity a={a} /></td><td className="small muted wrap">{Object.entries(a.detail).filter(([k]) => !['name', 'title'].includes(k)).map(([k, v]) => `${nice(k)}: ${typeof v === 'object' ? JSON.stringify(v) : v}`).join('; ')}</td><td className="small muted">{a.ip}</td></tr>)}</tbody></table></div></Panel>{d.length % 60 === 0 && <div><button className="btn" disabled={act.busy} onClick={more}>Show older entries</button></div>}</> : <p className="empty">No entries of this type.</p>}</Load></div>
}
