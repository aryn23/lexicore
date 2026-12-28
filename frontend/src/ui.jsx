import { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react'
import { get, message } from './api'

export const Auth = createContext(null)
export const useAuth = () => useContext(Auth)
const TZ = 'Asia/Kolkata'
export const day = (d) => d ? new Date(d.length === 10 ? d + 'T00:00:00+05:30' : d).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', timeZone: TZ }) : ''
export const clock = (d) => new Date(d).toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: TZ })
export const when = (d) => `${day(d)}, ${clock(d)}`
export const isoDay = (d) => new Date(d).toLocaleDateString('en-CA', { timeZone: TZ })
export const partialDate = (s) => s.startsWith('----') ? new Date(`2000${s.slice(4)}T00:00:00Z`).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', timeZone: 'UTC' }) + ' (no year)' : day(s)
export const nice = (s) => s ? (s[0].toUpperCase() + s.slice(1)).replaceAll('_', ' ') : ''

export function useLoad(url, params) {
  const [s, set] = useState({ data: null, error: '', loading: true })
  const key = JSON.stringify([url, params])
  const n = useRef(0)
  const reload = useCallback(async (quiet) => {
    const id = ++n.current
    if (!url) return
    if (!quiet) set((x) => ({ ...x, loading: true, error: '' }))
    try { const data = await get(url, params); if (id === n.current) set({ data, error: '', loading: false }) } catch (e) { const m = await message(e); if (id === n.current) set((x) => ({ data: quiet ? x.data : null, error: m, loading: false })) }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key])
  useEffect(() => { reload(); return () => { n.current++ } }, [reload])
  return { ...s, reload, set: (data) => set({ data, error: '', loading: false }) }
}

export function useAction() {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const run = async (fn) => {
    setBusy(true); setError('')
    try { return await fn() } catch (e) { setError(await message(e)) } finally { setBusy(false) }
  }
  return { busy, error, run, setError }
}

export const Err = ({ children }) => children ? <div className="note err" role="alert">{children}</div> : null
export const Loading = ({ what = 'Loading' }) => <p className="empty" role="status">{what}…</p>
export function Load({ state, children }) {
  if (state.error && !state.data) return <Err>{state.error} <button className="link" onClick={() => state.reload()}>Try again</button></Err>
  if (!state.data) return <Loading />
  return children(state.data)
}
export const Head = ({ title, children, crumb, actions }) => <div className="head"><div className="grow">{crumb && <div className="crumb">{crumb}</div>}<h1 className="wrap">{title}</h1>{children && <p>{children}</p>}</div>{actions && <div className="row">{actions}</div>}</div>
export const Panel = ({ title, aside, children, pad }) => <section className="panel">{title && <header><h2>{title}</h2>{aside}</header>}{pad ? <div className="pad stack">{children}</div> : children}</section>
export const Tag = ({ tone = '', children }) => <span className={`tag ${tone}`}>{children}</span>
export const F = ({ label, wide, children }) => <label className={`f${wide ? ' wide' : ''}`}><span>{label}</span>{children}</label>
export const Tabs = ({ items, value, onChange }) => <div className="tabs" role="tablist">{items.map(([k, l]) => <button key={k} role="tab" aria-selected={k === value} onClick={() => onChange(k)}>{l}</button>)}</div>

export function Modal({ title, onClose, children }) {
  const ref = useRef()
  useEffect(() => { const d = ref.current; d.showModal(); return () => d.close() }, [])
  return <dialog ref={ref} onCancel={(e) => { e.preventDefault(); onClose() }} aria-label={title}><header><h2>{title}</h2><button className="link" onClick={onClose}>Close</button></header>{children}</dialog>
}

/** Data-driven form. fields: [key, label, type, {options, wide, required, max}] */
export function Form({ fields, initial = {}, submit, label = 'Save', onDone, onCancel }) {
  const [v, setV] = useState(() => Object.fromEntries(fields.map(([k, , t, o]) => [k, initial[k] ?? (t === 'select' && !o?.blank ? (o.options[0]?.[0] ?? '') : '')])))
  const { busy, error, run } = useAction()
  const send = (e) => {
    e.preventDefault()
    run(async () => {
      const out = Object.fromEntries(fields.map(([k, , t, o]) => [k, v[k] === '' && (t === 'date' || o?.blank) ? null : t === 'number' ? Number(v[k]) : v[k]]))
      onDone(await submit(out))
    })
  }
  return <form className="stack" onSubmit={send}>
    <Err>{error}</Err>
    <div className="form">{fields.map(([k, l, t = 'text', o = {}]) => {
      const p = { value: v[k], onChange: (e) => setV({ ...v, [k]: e.target.value }), required: o.required, maxLength: o.max, minLength: o.min, autoComplete: o.auto }
      return <F key={k} label={l + (o.required ? '' : o.quiet ? '' : ' (optional)')} wide={o.wide || t === 'textarea'}>{t === 'textarea' ? <textarea {...p} /> : t === 'select' ? <select {...p}>{o.blank && <option value="">{o.blank}</option>}{o.options.map(([a, b]) => <option key={a} value={a}>{b}</option>)}</select> : <input type={t} {...p} min={o.lo} max={o.hi} />}</F>
    })}</div>
    <div className="row"><button className="btn primary" disabled={busy}>{busy ? 'Saving…' : label}</button>{onCancel && <button type="button" className="btn" onClick={onCancel}>Cancel</button>}</div>
  </form>
}

const KIND = { source_quote: ['', 'Source text'], extracted: ['navy', 'Extracted fact'], interpretation: ['red', 'AI interpretation'] }
export const Kind = ({ k }) => <Tag tone={KIND[k][0]}>{KIND[k][1]}</Tag>
export const Legend = () => <div className="row small muted"><Kind k="source_quote" /> copied word for word <Kind k="extracted" /> read by rule <Kind k="interpretation" /> written by a model</div>

export const PRIORITY = { high: 'red', normal: '', low: '' }
export const STATUS = { active: ['navy', 'Active'], on_hold: ['warn', 'On hold'], closed: ['', 'Closed'] }
export const Status = ({ s }) => <Tag tone={STATUS[s][0]}>{STATUS[s][1]}</Tag>
export const DOC_STATUS = { ready: ['ok', 'Ready'], queued: ['warn', 'Queued'], processing: ['warn', 'Processing'], failed: ['red', 'Failed'] }
export const ACCESS = [['firm', 'Everyone in the firm'], ['case_team', 'Case team only'], ['private', 'Only me and admins']]

const VERBS = { 'document.uploaded': 'uploaded', 'document.viewed': 'opened', 'document.downloaded': 'downloaded', 'document.deleted': 'deleted', 'document.permissions_changed': 'changed access to', 'case.created': 'opened case', 'case.updated': 'updated case', 'case.team_changed': 'changed the team on', 'case.note_added': 'added a note to', 'client.created': 'added client', 'client.updated': 'updated client', 'task.created': 'created task', 'task.completed': 'completed', 'task.updated': 'updated task', 'task.deleted': 'deleted task', 'hearing.created': 'listed a hearing in', 'hearing.updated': 'updated a hearing in', 'draft.saved': 'saved', 'draft.exported': 'exported', 'ai.research': 'ran a research query', 'ai.document_analysed': 'analysed', 'ai.brief_generated': 'generated a brief of', 'ai.documents_compared': 'compared', 'ai.inconsistencies_checked': 'checked documents for inconsistencies', 'ai.case_analysed': 'analysed the file in', 'ai.draft_generated': 'generated draft', 'ai.passage_rewritten': 'asked for new wording in', 'ai.citations_checked': 'checked citations', 'finding.reviewed': 'reviewed a contradiction', 'user.created': 'added team member', 'user.permissions_changed': 'changed permissions for', 'firm.settings_changed': 'changed firm settings', 'firm.created': 'created the firm', 'auth.login': 'signed in', 'auth.logout': 'signed out', 'auth.login_failed': 'failed sign-in attempt', 'auth.password_changed': 'changed their password' }
export const Activity = ({ a }) => <><b>{a.user}</b> {VERBS[a.action] || a.action} {a.action === 'ai.documents_compared' ? `${a.detail.before} with ${a.detail.after}` : <span className="wrap">{a.detail.title || a.detail.name || ''}</span>}</>

export function highlight(text, needle) {
  if (!needle) return text
  const rx = needle.trim().split(/\s+/).slice(0, 60).map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('\\s+')
  let m
  try { m = new RegExp(rx).exec(text) } catch { return text }
  return m ? <>{text.slice(0, m.index)}<mark id="hit">{m[0]}</mark>{text.slice(m.index + m[0].length)}</> : text
}
