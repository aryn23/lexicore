import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts'
import { patch } from '../api'
import { Activity, Err, Head, Load, Panel, Tag, clock, day, useAction, useAuth, useLoad, when } from '../ui'

const tip = { contentStyle: { border: '1px solid #c9c5bb', borderRadius: 3, fontSize: 12, padding: '6px 10px' }, cursor: { fill: '#f3f1ec' } }

export default function Dashboard() {
  const { user } = useAuth()
  const s = useLoad('/dashboard')
  const nav = useNavigate()
  const [q, setQ] = useState('')
  const act = useAction()
  const finish = (t) => act.run(async () => { await patch(`/tasks/${t.id}`, { done: true }); await s.reload(true) })
  const today = new Date().toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Asia/Kolkata' })
  return <Load state={s}>{(d) => {
    const next = d.hearings[0]
    return <>
      <Head title={`Good to see you, ${user.full_name.split(' ')[0]}`} actions={<><Link className="btn" to="/cases?new=1">New case</Link><Link className="btn" to="/documents">Upload documents</Link><Link className="btn" to="/drafting">Start a draft</Link></>}>{today}. {next ? `Next hearing: ${next.case}, ${when(next.scheduled_at)}.` : 'No hearings are listed.'}</Head>
      <div className="figures">
        <Link to="/cases?status=active"><b>{d.active}</b><span>Active cases{d.on_hold ? `, plus ${d.on_hold} on hold` : ''}</span></Link>
        <Link to="/cases?status=closed"><b>{d.closed}</b><span>Closed cases</span></Link>
        <Link to="/calendar"><b>{d.hearings.length}{d.hearings.length === 6 ? '+' : ''}</b><span>Upcoming hearings</span></Link>
        <Link to="/calendar#tasks"><b>{d.open_tasks}</b><span className={d.overdue_tasks ? 'legal' : ''}>Pending tasks{d.overdue_tasks ? `, ${d.overdue_tasks} overdue` : ''}</span></Link>
      </div>
      <div className="split">
        <div className="stack" style={{ gap: 22 }}>
          <form className="row" onSubmit={(e) => { e.preventDefault(); if (q.trim().length > 2) nav('/research?q=' + encodeURIComponent(q.trim())) }}><input className="grow" aria-label="Research question" placeholder="Ask a legal question, or type a case name or citation" value={q} onChange={(e) => setQ(e.target.value)} /><button className="btn primary">Research</button></form>
          <Panel title="Upcoming hearings" aside={<Link to="/calendar">Calendar</Link>}>
            {d.hearings.length ? <div className="scroll"><table><thead><tr><th>Date</th><th>Case</th><th>Purpose</th><th>Court</th></tr></thead><tbody>{d.hearings.map((h) => <tr key={h.id}><td className="num" style={{ whiteSpace: 'nowrap' }}>{day(h.scheduled_at)}<div className="small muted">{clock(h.scheduled_at)}</div></td><td><Link to={`/cases/${h.case_id}`}>{h.case}</Link>{h.reminder_due && <div><Tag tone="red">Reminder due</Tag></div>}</td><td>{h.purpose}</td><td className="muted">{h.court}</td></tr>)}</tbody></table></div> : <p className="empty">Nothing listed. Add a hearing from the calendar.</p>}
          </Panel>
          <Panel title="Pending tasks" aside={<Link to="/calendar#tasks">All tasks</Link>}>
            <Err>{act.error}</Err>
            {d.tasks.length ? <ul className="list">{d.tasks.map((t) => <li key={t.id} className="row"><input type="checkbox" aria-label={`Complete: ${t.title}`} disabled={act.busy} checked={false} onChange={() => finish(t)} /><div className="grow">{t.title}<div className="small muted">{[t.assignee, t.case].filter(Boolean).join(' · ')}</div></div>{t.priority === 'high' && <Tag tone="red">High</Tag>}<span className={`small num ${t.due_on && t.due_on < new Date().toLocaleDateString('en-CA') ? 'legal' : 'muted'}`}>{day(t.due_on)}</span></li>)}</ul> : <p className="empty">No open tasks.</p>}
          </Panel>
          <div className="halves">
            <Panel title="Hearings by week"><div className="pad" style={{ height: 190 }}><ResponsiveContainer><BarChart data={d.workload.map((w) => ({ ...w, label: new Date(w.week).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' }) }))} margin={{ left: -30, right: 4, top: 6, bottom: 0 }}><CartesianGrid vertical={false} stroke="#e2dfd8" /><XAxis dataKey="label" tick={{ fontSize: 11, fill: '#565d66' }} tickLine={false} axisLine={{ stroke: '#c9c5bb' }} interval={1} /><YAxis allowDecimals={false} tick={{ fontSize: 11, fill: '#565d66' }} tickLine={false} axisLine={false} /><Tooltip {...tip} labelFormatter={(l) => `Week of ${l}`} /><Bar dataKey="hearings" name="Hearings" fill="#1b2c45" maxBarSize={22} radius={[3, 3, 0, 0]} isAnimationActive={false} /></BarChart></ResponsiveContainer></div></Panel>
            <Panel title="Open cases by category"><div className="pad" style={{ height: 190 }}>{d.categories.length ? <ResponsiveContainer><BarChart layout="vertical" data={d.categories.slice(0, 6)} margin={{ left: 0, right: 26, top: 0, bottom: 0 }}><XAxis type="number" hide allowDecimals={false} /><YAxis type="category" dataKey="name" width={112} tick={{ fontSize: 12, fill: '#1c2126' }} tickLine={false} axisLine={{ stroke: '#c9c5bb' }} /><Tooltip {...tip} /><Bar dataKey="count" name="Cases" fill="#1b2c45" maxBarSize={18} radius={[0, 3, 3, 0]} label={{ position: 'right', fontSize: 12, fill: '#1c2126' }} isAnimationActive={false} /></BarChart></ResponsiveContainer> : <p className="muted">No open cases yet.</p>}</div></Panel>
          </div>
        </div>
        <div className="stack" style={{ gap: 22 }}>
          {d.limitation.length > 0 && <Panel title="Limitation dates in 60 days"><ul className="list">{d.limitation.map((c) => <li key={c.id}><Link to={`/cases/${c.id}`}>{c.title}</Link><div className="legal num">{day(c.date)}</div></li>)}</ul></Panel>}
          <Panel title="Recently opened documents"><Docs rows={d.accessed} none="Documents you open will be listed here." /></Panel>
          <Panel title="Recent uploads"><Docs rows={d.uploads} none="No uploads yet." /></Panel>
          <Panel title="Recent AI activity"><Acts rows={d.ai_activity} none="Research, analysis and drafting will be listed here." /></Panel>
          <Panel title="Recent activity"><Acts rows={d.activity.slice(0, 6)} none="No activity yet." /></Panel>
        </div>
      </div>
    </>
  }}</Load>
}
const Docs = ({ rows, none }) => rows.length ? <ul className="list">{rows.map((x) => <li key={x.id}><Link className="wrap" to={`/documents/${x.id}`}>{x.title || x.name}</Link><div className="small muted">{x.doc_type || 'Document'} · {when(x.at || x.created_at)}</div></li>)}</ul> : <p className="empty">{none}</p>
const Acts = ({ rows, none }) => rows.length ? <ul className="list">{rows.map((a, i) => <li key={i}><Activity a={a} /><div className="small muted">{when(a.at)}</div></li>)}</ul> : <p className="empty">{none}</p>
