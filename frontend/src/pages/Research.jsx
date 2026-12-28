import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { post } from '../api'
import { Err, F, Head, Kind, Legend, Loading, Panel, Tabs, Tag, day, useAction, useAuth, useLoad, when } from '../ui'

const LEVEL = { strong: ['ok', 'Strong coverage'], partial: ['warn', 'Partial coverage'], insufficient: ['red', 'Not enough evidence'], none: ['red', 'Nothing found'] }
const CITE = { verified: ['ok', 'In library'], secondary: ['warn', 'Second-hand only'], mismatch: ['red', 'Name mismatch'], not_found: ['red', 'Section not found'], unverified: ['red', 'Unverified'] }
export const CiteRow = ({ c }) => <li><div className="row between"><b className="wrap grow">{c.text}</b><Tag tone={CITE[c.status][0]}>{CITE[c.status][1]}</Tag></div><div className="muted">{c.reason} {c.source && <Link to={`/documents/${c.source.document_id}?page=${c.source.page}`}>{c.source.document}, page {c.source.page}</Link>}</div></li>

export default function Research() {
  const { user } = useAuth()
  const [sp, setSp] = useSearchParams()
  const [tab, setTab] = useState('ask')
  const [q, setQ] = useState(sp.get('q') || '')
  const [f, setF] = useState({ scope: 'all', kind: '', court: '', date_from: '', date_to: '' })
  const [r, setR] = useState(null)
  const act = useAction()
  const hist = useLoad('/research/history')
  const ask = (text) => act.run(async () => {
    setR(null)
    setR(await post('/research', { question: text, scope: f.scope, kinds: f.kind ? [f.kind] : null, court: f.court, date_from: f.date_from || null, date_to: f.date_to || null }))
    hist.reload(true)
  })
  const url = sp.get('q'), asked = useRef(null)
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => { if (url && asked.current !== url) { asked.current = url; setQ(url); ask(url) } }, [url])
  const submit = (e) => { e.preventDefault(); const t = q.trim(); if (t === url) ask(t); else setSp({ q: t }) }
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value })
  return <>
    <Head title="Legal Research">Search the indexed judgments and Acts by question, case name, citation, court, provision or keyword. {user.ai.configured ? `Answers are written with ${user.ai.model} and checked against the source.` : 'Local mode is on: answers are passages quoted from the source, with no text written by a model.'}</Head>
    <Tabs value={tab} onChange={setTab} items={[['ask', 'Research'], ['cite', 'Check citations']]} />
    {tab === 'cite' ? <Citations /> : <div className="split">
      <div className="stack" style={{ gap: 18 }}>
        <form className="stack" onSubmit={submit}>
          <textarea aria-label="Question" style={{ minHeight: 64 }} required minLength={3} maxLength={1000} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); e.currentTarget.form.requestSubmit() } }} placeholder="Find judgments relating to breach of contract involving non-payment" />
          <div className="filters">
            <F label="Search in"><select value={f.scope} onChange={set('scope')}><option value="all">Library and firm documents</option><option value="library">Public library</option><option value="firm">Firm documents</option></select></F>
            <F label="Type"><select value={f.kind} onChange={set('kind')}><option value="">All types</option><option value="judgment">Judgments</option><option value="statute">Acts</option><option value="document">Case documents</option></select></F>
            <F label="Court"><input style={{ minWidth: 140 }} value={f.court} onChange={set('court')} placeholder="Any" /></F>
            <F label="Decided from"><input style={{ minWidth: 130 }} type="date" value={f.date_from} onChange={set('date_from')} /></F>
            <F label="To"><input style={{ minWidth: 130 }} type="date" value={f.date_to} onChange={set('date_to')} /></F>
          </div>
          <div><button className="btn primary" disabled={act.busy}>{act.busy ? 'Searching…' : 'Search'}</button></div>
        </form>
        <Err>{act.error}</Err>{act.busy && <Loading what="Reading the library" />}{r && !act.busy && <Answer r={r} />}
      </div>
      <Panel title="Your recent questions">{hist.data?.length ? <ul className="list">{hist.data.map((h) => <li key={h.id}><button className="link" onClick={() => { setQ(h.question); setSp({ q: h.question }) }}>{h.question}</button><div className="small muted">{LEVEL[h.coverage]?.[1]} · {when(h.at)}</div></li>)}</ul> : <p className="empty">Questions you ask are kept here. Only you can see them.</p>}</Panel>
    </div>}
  </>
}

function Answer({ r }) {
  const [tone, label] = LEVEL[r.coverage.level]
  const refused = r.points.length === 0
  return <>
    {r.documents.length > 0 && <Panel title="Matching documents"><ul className="list">{r.documents.map((d) => <li key={d.id}><Link to={`/documents/${d.id}`}>{d.title}</Link> <span className="muted">{[d.citation, d.court, day(d.date)].filter(Boolean).join(' · ')}</span></li>)}</ul></Panel>}
    <Panel title="Answer" aside={<div className="row"><span className="small muted">{r.mode === 'gemini' ? 'Written by Gemini, quotes checked' : 'Quoted from sources'}</span></div>} pad>
      <div className="row"><Tag tone={tone}>{label}</Tag><div className="meter" role="img" aria-label={`Evidence coverage ${r.coverage.score} of 100`}><i style={{ width: `${r.coverage.score}%` }} /></div><span className="num small">{r.coverage.score} of 100</span></div>
      <p className="small muted prose">{r.coverage.reason}</p>
      {r.mode === 'extractive_fallback' && <div className="note">Gemini did not respond, so these are passages quoted from the sources.</div>}
      {refused && <div className="note legal-note"><b>The library does not hold enough on this question.</b> No answer is given. The closest passages are listed below so you can judge them. Adding relevant judgments to the Knowledge Base may help.</div>}
      <ol className="stack">{r.points.map((p, i) => { const s = r.sources[p.source - 1]; return <li key={i} className="stack" style={{ gap: 5 }}><div className={`quote${p.kind === 'interpretation' ? ' ai' : ''}`}>{p.text}</div>{p.kind === 'interpretation' && <div className="quote small">“{p.quote}”</div>}<div className="row small"><Kind k={p.kind} /><Link to={`/documents/${s.document_id}?page=${s.page}&q=${encodeURIComponent(p.quote.slice(0, 160))}`}>{s.document}</Link><span className="muted">{s.citation} {s.kind === 'statute' ? `Section ${s.para}` : s.para && `para ${s.para}`}, page {s.page} · source {s.n}</span></div></li> })}</ol>
      {r.dropped_points > 0 && <p className="small legal">{r.dropped_points} generated {r.dropped_points === 1 ? 'point was' : 'points were'} removed because the quote or authority could not be traced to a source.</p>}
      <Legend /><p className="small muted">{r.disclaimer}</p>
    </Panel>
    {r.provisions.length > 0 && !refused && <Panel title="Provisions in these passages"><ul className="list">{r.provisions.map((p) => <CiteRow key={p.text} c={p} />)}</ul></Panel>}
    {r.sources.length > 0 && <Panel title={refused ? 'Closest passages' : 'Sources'}><ul className="list">{r.sources.map((s) => <li key={s.n} className="stack" style={{ gap: 6 }}>
      <div className="row between"><div className="grow"><span className="num muted">{s.n}. </span><Link to={`/documents/${s.document_id}?page=${s.page}&q=${encodeURIComponent(s.text.split('\n')[0].slice(0, 160))}`}><b>{s.document}</b></Link> <span className="muted">{[s.citation, s.court, day(s.date)].filter(Boolean).join(' · ')}</span></div>{s.private ? <Tag tone="navy">Firm document</Tag> : s.source_url && <a className="small" href={s.source_url} target="_blank" rel="noreferrer">Official source</a>}</div>
      <div className="small muted">{s.kind === 'statute' ? `Section ${s.para || 'n/a'}${s.heading ? `, ${s.heading}` : ''}` : s.para ? `Paragraph ${s.para}` : 'Unnumbered passage'}, page {s.page}</div>
      <details><summary>{s.text.slice(0, 170)}…</summary><div className="quote" style={{ marginTop: 8 }}>{s.text}</div></details><div className="small"><b>Why it is here:</b> <span className="muted">{s.relevance}</span></div></li>)}</ul></Panel>}
  </>
}

function Citations() {
  const [t, setT] = useState(''), [r, setR] = useState(null), act = useAction()
  return <div className="stack"><p className="muted prose">Paste a draft, notice or submission. Each judgment and section is looked up in the library. “Unverified” means it was not found here. It may still exist.</p>
    <form className="stack" onSubmit={(e) => { e.preventDefault(); act.run(async () => setR(await post('/citations/verify', { text: t }))) }}><textarea aria-label="Text to check" required minLength={3} style={{ minHeight: 170 }} value={t} onChange={(e) => setT(e.target.value)} /><div><button className="btn primary" disabled={act.busy}>{act.busy ? 'Checking…' : 'Check citations'}</button></div></form>
    <Err>{act.error}</Err>{r && <Panel title={`${r.length} ${r.length === 1 ? 'reference' : 'references'} found`}>{r.length ? <ul className="list">{r.map((c, i) => <CiteRow key={i} c={c} />)}</ul> : <p className="empty">No judgments or statutory provisions were recognised in this text.</p>}</Panel>}</div>
}
