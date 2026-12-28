import { useEffect, useState } from 'react'
import { Link, useLocation } from 'react-router-dom'
import { patch, post, put } from '../api'
import { Err, Form, Head, Load, Modal, Panel, Tag, clock, isoDay, nice, useLoad, when } from '../ui'
import { TaskList, hearingBody, hearingFields, taskFields } from './Practice'

const pad = (n) => String(n).padStart(2, '0')
const local = (d) => new Date(d).toLocaleString('sv-SE', { timeZone: 'Asia/Kolkata' }).slice(0, 16).replace(' ', 'T')

export default function Calendar() {
  const today = isoDay(new Date()), [ym, setYm] = useState(() => today.slice(0, 7).split('-').map(Number)), { hash } = useLocation()
  const [y, m] = ym, first = new Date(Date.UTC(y, m - 1, 1)), lead = (first.getUTCDay() + 6) % 7
  const days = Array.from({ length: 42 }, (_, i) => new Date(Date.UTC(y, m - 1, 1 - lead + i)).toISOString().slice(0, 10)).filter((_, i, a) => i < 35 || a[35].slice(5, 7) === pad(m))
  const h = useLoad('/hearings', { start: days[0] + 'T00:00:00+05:30', end: days.at(-1) + 'T23:59:59+05:30' }), up = useLoad('/hearings', { start: today + 'T00:00:00+05:30' }), t = useLoad('/tasks'), cases = useLoad('/cases'), team = useLoad('/users'), [modal, setModal] = useState(null)
  useEffect(() => { if (hash === '#tasks' && t.data) document.getElementById('tasks')?.scrollIntoView() }, [hash, t.data])
  const move = (n) => { const d = new Date(Date.UTC(y, m - 1 + n, 1)); setYm([d.getUTCFullYear(), d.getUTCMonth() + 1]) }
  const done = () => { setModal(null); h.reload(true); up.reload(true); t.reload(true) }
  const open = (x) => setModal({ type: 'hearing', row: x })
  return <><Head title="Calendar" actions={<><button className="btn" onClick={() => setModal({ type: 'task' })}>Add task</button><button className="btn primary" disabled={!cases.data?.length} onClick={() => setModal({ type: 'hearing' })}>Add hearing</button></>}>Hearing dates and deadlines for the firm. All times are Indian Standard Time.</Head><Err>{h.error}</Err>
    <div className="row between" style={{ marginBottom: 10 }}><h2>{first.toLocaleDateString('en-IN', { month: 'long', year: 'numeric', timeZone: 'UTC' })}</h2><div className="row"><button className="btn" onClick={() => move(-1)}>Previous</button><button className="btn" onClick={() => setYm(today.slice(0, 7).split('-').map(Number))}>Today</button><button className="btn" onClick={() => move(1)}>Next</button></div></div>
    <div className="cal">{['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((d) => <div key={d} className="dow">{d}</div>)}{days.map((d) => <div key={d} className={`day${d.slice(5, 7) !== pad(m) ? ' out' : ''}${d === today ? ' today' : ''}`}><span className="dn num">{Number(d.slice(8))}</span>{h.data?.filter((x) => isoDay(x.scheduled_at) === d).map((x) => <button key={x.id} className={`ev${x.status !== 'scheduled' ? ' done' : ''}`} title={`${clock(x.scheduled_at)} ${x.case}. ${x.purpose}`} aria-label={`${when(x.scheduled_at)}, ${x.case}`} onClick={() => open(x)}>{clock(x.scheduled_at)} {x.case}</button>)}{t.data?.filter((x) => x.due_on === d && !x.completed_at).map((x) => <button key={x.id} className="ev done" title={`Task: ${x.title}`} onClick={() => setModal({ type: 'task', row: x })}>Task: {x.title}</button>)}</div>)}</div>
    <div className="split" style={{ marginTop: 22 }}><div id="tasks"><Panel title="Tasks"><Load state={t}>{(d) => d.length ? <TaskList rows={d} done={() => t.reload(true)} onEdit={(x) => setModal({ type: 'task', row: x })} /> : <p className="empty">No tasks yet.</p>}</Load></Panel></div>
      <Panel title="Upcoming hearings"><Load state={up}>{(d) => d.length ? <ul className="list">{d.slice(0, 12).map((x) => <li key={x.id}><button className="link num" onClick={() => open(x)}>{when(x.scheduled_at)}</button> {x.reminder_due && <Tag tone="red">Reminder due</Tag>}{x.status !== 'scheduled' && <Tag>{nice(x.status)}</Tag>}<div><Link to={`/cases/${x.case_id}`}>{x.case}</Link></div><div className="small muted">{x.purpose}</div></li>)}</ul> : <p className="empty">No upcoming hearings.</p>}</Load></Panel></div>
    {modal?.type === 'hearing' && cases.data && <Modal title={modal.row ? 'Edit hearing' : 'Add hearing'} onClose={() => setModal(null)}><Form initial={modal.row ? { ...modal.row, at: local(modal.row.scheduled_at) } : { reminder_days: 3 }} fields={hearingFields(cases.data)} submit={(v) => modal.row ? put(`/hearings/${modal.row.id}`, hearingBody(v)) : post('/hearings', hearingBody(v))} onDone={done} /></Modal>}
    {modal?.type === 'task' && cases.data && team.data && <Modal title={modal.row ? 'Edit task' : 'Add task'} onClose={() => setModal(null)}><Form initial={modal.row || {}} fields={taskFields(cases.data, team.data)} submit={(v) => modal.row ? patch(`/tasks/${modal.row.id}`, v) : post('/tasks', v)} onDone={done} /></Modal>}</>
}
