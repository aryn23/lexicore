import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { del, download, patch, post } from '../api'
import { ACCESS, DOC_STATUS, Err, F, Head, Kind, Legend, Load, Loading, Panel, Tabs, Tag, day, highlight, nice, useAction, useAuth, useLoad } from '../ui'
import { CiteRow } from './Research'

const busy = (d) => d.status === 'queued' || d.status === 'processing'
export function usePoll(state, rows) {
  const waiting = rows?.some(busy)
  useEffect(() => { if (!waiting) return; const t = setInterval(() => state.reload(true), 1500); return () => clearInterval(t) }, [waiting, state.reload]) // eslint-disable-line react-hooks/exhaustive-deps
}

export function Upload({ caseId = '', onDone, kind = 'document' }) {
  const [access, setAccess] = useState('firm'), [note, setNote] = useState(null), act = useAction(), ref = useRef()
  const cases = useLoad(caseId || kind === 'judgment' ? null : '/cases'), [c, setC] = useState('')
  const send = (files) => files.length && act.run(async () => {
    const f = new FormData(); [...files].forEach((x) => f.append('files', x)); f.append('case_id', caseId || c); f.append('access_level', access); f.append('kind', kind)
    const r = await post('/documents', f); setNote(r); onDone?.(r)
  }).finally(() => { ref.current.value = '' })
  return <div className="stack" onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); send(e.dataTransfer.files) }}>
    <div className="filters" style={{ alignItems: 'end' }}>
      {!caseId && kind !== 'judgment' && <F label="Case"><select value={c} onChange={(e) => { setC(e.target.value); if (!e.target.value && access === 'case_team') setAccess('firm') }}><option value="">No case</option>{cases.data?.map((x) => <option key={x.id} value={x.id}>{x.title}</option>)}</select></F>}
      <F label="Who can read it"><select value={access} onChange={(e) => setAccess(e.target.value)}>{ACCESS.filter(([k]) => k !== 'case_team' || caseId || c).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></F>
      <button className="btn primary" disabled={act.busy} onClick={() => ref.current.click()}>{act.busy ? 'Uploading…' : 'Choose files'}</button>
    </div>
    <input ref={ref} type="file" multiple hidden accept=".pdf,.docx,.txt" onChange={(e) => send(e.target.files)} />
    <p className="small muted">PDF, DOCX or TXT, up to 40 MB each. You can also drop files here. Scanned pages are read with OCR.</p>
    <Err>{act.error}</Err>{note?.rejected.map((r, i) => <div key={i} className="note err">{r.name}: {r.reason} {r.document_id && <Link to={`/documents/${r.document_id}`}>Open it</Link>}</div>)}
  </div>
}

export const DocTable = ({ rows, pick, picked }) => <div className="scroll"><table><thead><tr>{pick && <th><span className="small">Select</span></th>}<th>Document</th><th>Type</th><th>Pages</th><th>Access</th><th>Added</th><th>Status</th></tr></thead><tbody>{rows.map((d) => <tr key={d.id}>
  {pick && <td><input type="checkbox" aria-label={`Select ${d.name}`} disabled={d.status !== 'ready'} checked={picked.includes(d.id)} onChange={() => pick(d.id)} /></td>}
  <td className="wrap"><Link to={`/documents/${d.id}`}>{d.title || d.name}</Link>{d.citation && <div className="small muted">{d.citation}</div>}{d.duplicate_of && <div className="small legal">Same text as <Link to={`/documents/${d.duplicate_of}`}>another document</Link></div>}{d.error && <div className="small legal">{d.error}</div>}</td><td>{d.doc_type}</td><td className="num">{d.page_count || ''}{d.ocr_pages > 0 && <div className="small muted">{d.ocr_pages} by OCR</div>}</td><td className="small">{ACCESS.find(([k]) => k === d.access_level)[1]}</td><td className="num" style={{ whiteSpace: 'nowrap' }}>{day(d.created_at)}</td><td><Tag tone={DOC_STATUS[d.status][0]}>{DOC_STATUS[d.status][1]}</Tag></td></tr>)}</tbody></table></div>

export function Analyzer() {
  const [q, setQ] = useState(''), [sel, setSel] = useState([]), nav = useNavigate(), act = useAction(), [found, setFound] = useState(null)
  const s = useLoad('/documents', { q, scope: 'firm' }); usePoll(s, s.data)
  const pick = (id) => setSel(sel.includes(id) ? sel.filter((x) => x !== id) : [...sel, id])
  return <><Head title="Document Analyzer">Open a document for parties, dates, amounts, obligations, risks and missing items. Select two or more to compare them.</Head>
    <div className="stack" style={{ gap: 18 }}><Panel title="Add documents" pad><Upload onDone={() => s.reload(true)} /></Panel>
      <Panel title="Firm documents" aside={<div className="row"><button className="btn" disabled={sel.length !== 2} onClick={() => nav(`/documents/compare?a=${sel[0]}&b=${sel[1]}`)}>Compare two versions</button><button className="btn" disabled={sel.length < 2 || act.busy} onClick={() => act.run(async () => setFound(await post('/inconsistencies', { document_ids: sel })))}>{act.busy ? 'Checking…' : 'Find inconsistencies'}</button></div>}>
        <div className="pad filters"><input aria-label="Filter documents" placeholder="Filter by name" value={q} onChange={(e) => setQ(e.target.value)} /></div>
        <Err>{act.error}</Err><Load state={s}>{(d) => d.length ? <DocTable rows={d} pick={pick} picked={sel} /> : <p className="empty">{q ? 'No document matches that name.' : 'No documents yet. Choose files above to begin.'}</p>}</Load></Panel>
      {found && <Panel title={`Inconsistencies found: ${found.length}`}>{found.length ? <ul className="list">{found.map((f, i) => <li key={i}><Conflict f={f} /></li>)}</ul> : <p className="empty">No conflicting dates, amounts or statements were detected. The check compares similar sentences, so it can miss conflicts that are worded very differently.</p>}</Panel>}
    </div></>
}

const KINDS = { date: 'Different dates', amount: 'Different amounts', statement: 'Affirmed and denied' }
export const Conflict = ({ f }) => <div className="stack" style={{ gap: 8 }}><div className="row"><Tag tone="red">{KINDS[f.kind]}</Tag><span className="small muted">Match strength {Math.round(f.similarity * 100)}%</span></div>
  <div className="pair">{['a', 'b'].map((x) => <div key={x}><div className="row small"><Link to={`/documents/${f['doc_' + x]}?page=${f['page_' + x]}&q=${encodeURIComponent(f['quote_' + x].slice(0, 160))}`}>{f['name_' + x]}</Link><span className="muted">page {f['page_' + x]}</span></div><p style={{ margin: '4px 0' }}><b className="legal">{f['value_' + x]}</b></p><div className="quote">{highlight(f['quote_' + x], f.kind === 'statement' ? '' : f['value_' + x].split(' and ')[0].split(', ')[0])}</div></div>)}</div>
  <p className="muted prose">{f.explanation} LexiCore does not decide which is right.</p></div>

export function Compare() {
  const [sp] = useSearchParams(), a = sp.get('a'), b = sp.get('b'), act = useAction(), [r, setR] = useState(null), [swap, setSwap] = useState(false), [only, setOnly] = useState(''), ran = useRef(null)
  useEffect(() => { const k = `${a}${b}${swap}`; if (ran.current === k) return; ran.current = k; act.run(async () => setR(await post('/compare', { before_id: swap ? b : a, after_id: swap ? a : b }))) }, [a, b, swap]) // eslint-disable-line react-hooks/exhaustive-deps
  const D = ({ t, v }) => v && <div><b>{t}</b>{' '}{v.before.length > 0 && <del>{v.before.join(', ')}</del>} {v.after.length > 0 && <ins>{v.after.join(', ')}</ins>}</div>
  const rows = r?.changes.filter((c) => !only || c.kind === only || c[only] || (only === 'dates' && c.periods))
  return <><Head title="Compare versions" crumb={<Link to="/documents">Document Analyzer</Link>} actions={<button className="btn" onClick={() => setSwap(!swap)}>Swap order</button>}>{r && <>Earlier: <b>{r.before.name}</b>. Later: <b>{r.after.name}</b>.</>}</Head><Err>{act.error}</Err>
    {act.busy && !r ? <Loading what="Comparing" /> : r && <div className="stack"><div className="filters">{[['', `All changes (${r.changes.length})`], ['added', `Added (${r.counts.added})`], ['removed', `Removed (${r.counts.removed})`], ['modified', `Modified (${r.counts.modified})`], ['amounts', `Money (${r.counts.financial})`], ['dates', `Dates and periods (${r.counts.dates})`], ['responsibilities', `Responsibilities (${r.counts.responsibilities})`]].map(([k, l]) => <button key={k} className={`btn${only === k ? ' primary' : ''}`} aria-pressed={only === k} onClick={() => setOnly(k)}>{l}</button>)}</div>
      <p className="small muted">{r.counts.unchanged} passages are unchanged. {r.note}</p>
      {rows.map((c, i) => <Panel key={i} title={c.heading || (c.num_b || c.num_a ? `Clause ${c.num_b || c.num_a}` : 'Unnumbered text')} aside={<Tag tone={c.kind === 'removed' ? 'red' : c.kind === 'added' ? 'ok' : 'warn'}>{nice(c.kind)}</Tag>} pad>
        {(c.amounts || c.dates || c.periods || c.responsibilities) && <div className="stack" style={{ gap: 3 }}><D t="Money" v={c.amounts} /><D t="Dates" v={c.dates} /><D t="Periods and rates" v={c.periods} /><D t="Responsibilities" v={c.responsibilities} /></div>}
        <div className="pair">{[['a', 'Earlier', 'del'], ['b', 'Later', 'ins']].map(([x, l, T]) => <div key={x}><div className="small muted">{l}{c['num_' + x] && `, clause ${c['num_' + x]}`}{c['page_' + x] && `, page ${c['page_' + x]}`}</div><div className="quote">{c['text_' + x] ? c.diff ? c.diff.filter(([o]) => o === 'same' || o === (T === 'del' ? 'del' : 'add')).map(([o, t], j) => o === 'same' ? <span key={j}>{t} </span> : <span key={j}><T>{t}</T> </span>) : c['text_' + x] : <span className="muted">Not present</span>}</div></div>)}</div></Panel>)}</div>}</>
}

export function DocumentView() {
  const { id } = useParams(), [sp] = useSearchParams(), nav = useNavigate(), { user } = useAuth(), act = useAction()
  const s = useLoad(`/documents/${id}`), [tab, setTab] = useState(sp.get('page') ? 'text' : 'analysis')
  usePoll(s, s.data && [s.data])
  useEffect(() => { if (sp.get('page')) setTab('text') }, [sp])
  useEffect(() => { if (s.data && tab === 'text') setTimeout(() => (document.getElementById('hit') || document.getElementById(`p${sp.get('page')}`))?.scrollIntoView({ block: 'center' }), 60) }, [s.data, tab, sp])
  return <Load state={s}>{(d) => {
    const lib = !!d.publisher
    const manage = !lib && ['admin', 'partner'].includes(user.role) || d.uploaded_by === user.id
    return <><Head title={d.title || d.name} crumb={lib ? <Link to="/knowledge">Knowledge Base</Link> : <Link to="/documents">Document Analyzer</Link>} actions={<><button className="btn" onClick={() => act.run(() => download(`/documents/${id}/file`))}>Download original</button>{d.source_url && <a className="btn" href={d.source_url} target="_blank" rel="noreferrer">Official source</a>}{!lib && manage && <button className="btn danger" onClick={() => confirm(`Delete “${d.name}”? The file, its index entries and any facts drawn from it are removed permanently.`) && act.run(async () => { await del(`/documents/${id}`); nav('/documents') })}>Delete</button>}</>}>{[d.citation, d.court, day(d.judgment_date), d.doc_type, d.page_count && `${d.page_count} ${d.page_count === 1 ? 'page' : 'pages'}`, d.ocr_pages && `${d.ocr_pages} read by OCR`, d.publisher && `Source: ${d.publisher}`].filter(Boolean).join(' · ')}</Head>
      <Err>{act.error}</Err>
      {d.case_id && <p style={{ marginBottom: 12 }}><Link to={`/cases/${d.case_id}`}>Open the case</Link></p>}
      {!lib && manage && <div className="row small" style={{ marginBottom: 14 }}><label className="row">Who can read it <select style={{ width: 'auto' }} value={d.access_level} onChange={(e) => act.run(async () => { await patch(`/documents/${id}`, { access_level: e.target.value }); s.reload(true) })}>{ACCESS.filter(([k]) => k !== 'case_team' || d.case_id).map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select></label></div>}
      {d.status === 'failed' ? <Err>{d.error} <button className="link" onClick={() => act.run(async () => { await post(`/documents/${id}/retry`); s.reload(true) })}>Try again</button></Err> : busy(d) ? <Loading what="Reading and indexing the document" /> : <>
        <Tabs value={tab} onChange={setTab} items={[['analysis', 'Analysis'], ['brief', 'Case brief'], ['similar', 'Similar judgments'], ['text', 'Text']]} />
        {tab === 'analysis' && <Analysis id={id} />}{tab === 'brief' && <Brief id={id} />}{tab === 'similar' && <Similar url={`/documents/${id}/similar`} />}
        {tab === 'text' && <div className="stack">{d.pages.map((p) => <section className="panel" key={p.page} id={`p${p.page}`}><header><span className="small muted">Page {p.page}</span>{p.ocr && <Tag tone="warn">Read by OCR, check against the original</Tag>}</header><div className="pagetext">{Number(sp.get('page')) === p.page ? highlight(p.text, sp.get('q')) : p.text}</div></section>)}</div>}</>}</>
  }}</Load>
}

function Run({ url, what, children }) {
  const [r, setR] = useState(null), act = useAction()
  const go = (fresh) => act.run(async () => setR(await post(url + (fresh ? '?fresh=true' : ''))))
  const ran = useRef(null)
  useEffect(() => { if (ran.current !== url) { ran.current = url; go() } }, [url]) // eslint-disable-line react-hooks/exhaustive-deps
  return <><Err>{act.error}</Err>{act.busy && !r ? <Loading what={what} /> : r && children(r, go, act.busy)}</>
}

function Analysis({ id }) {
  const act = useAction(), [show, setShow] = useState(false)
  const Src = ({ p, q }) => <Link className="small" to={`/documents/${id}?page=${p}&q=${encodeURIComponent((q || '').slice(0, 140))}`}>page {p}</Link>
  return <Run url={`/documents/${id}/analysis`} what="Analysing">{(r, go, running) => <div className="stack" style={{ gap: 18 }}>
    <div className="row between"><Legend /><div className="row"><button className="btn" disabled={running} onClick={() => go(true)}>{running ? 'Working…' : 'Run again'}</button><button className="btn" onClick={() => act.run(() => download(`/documents/${id}/report`, { format: 'pdf' }))}>Report as PDF</button><button className="btn" onClick={() => act.run(() => download(`/documents/${id}/report`, { format: 'docx' }))}>DOCX</button></div></div><Err>{act.error}</Err>
    <div className="split"><div className="stack" style={{ gap: 18 }}>
      <Panel title="Summary" aside={<Kind k="source_quote" />} pad>{r.summary.length ? r.summary.map((s, i) => <div key={i}><div className="quote">{s.text}</div><Src p={s.page} q={s.text} /></div>) : <p className="muted">Too little continuous text to summarise.</p>}</Panel>
      {r.risk && <Panel title="Clauses to review" aside={<span><b className="num">{r.risk.score}</b> of 100 · <span className={r.risk.band === 'High' ? 'legal' : ''}>{r.risk.band} attention</span></span>}><p className="pad small muted">{r.risk.method}</p>{r.risk.flags.length ? <ul className="list">{r.risk.flags.map((f, i) => <li key={i} className="stack" style={{ gap: 6 }}><div className="row between"><b>{f.title}</b><Tag tone={f.level === 'high' ? 'red' : f.level === 'medium' ? 'warn' : ''}>{nice(f.level)}</Tag></div><div>{f.reason} <span className="muted">{f.question}</span></div><div className="quote">{highlight(f.quote, f.trigger)}</div><div className="row small">{f.clause && <span>Clause {f.clause}</span>}<Src p={f.page} q={f.quote} />{f.provision && <Link to={`/documents/${f.provision.document_id}?page=${f.provision.page}`}>Read {f.provision.text}</Link>}</div></li>)}</ul> : <p className="empty">No rule matched. That is not a finding that the document is free of risk.</p>}</Panel>}
      {r.obligations.length > 0 && <Panel title="Obligations" aside={<Kind k="extracted" />}><div className="scroll"><table><thead><tr><th>Who</th><th>What the text says</th><th>Timing</th><th>Clause</th></tr></thead><tbody>{r.obligations.slice(0, show ? 80 : 12).map((o, i) => <tr key={i}><td>{o.party}{o.type === 'restriction' && <div className="small legal">Restriction</div>}</td><td>{o.text}</td><td>{o.deadline}</td><td>{o.clause}</td></tr>)}</tbody></table></div>{r.obligations.length > 12 && !show && <div className="pad"><button className="link" onClick={() => setShow(true)}>Show all {r.obligations.length}</button></div>}</Panel>}
      {r.citations.length > 0 && <Panel title="Citation check"><ul className="list">{r.citations.slice(0, 30).map((c, i) => <CiteRow key={i} c={c} />)}</ul></Panel>}
    </div><div className="stack" style={{ gap: 18 }}>
      <Panel title="Document type" pad><p><b>{r.document_type.type}</b></p><p className="small muted">{r.document_type.basis}</p></Panel>
      {r.missing.length > 0 && <Panel title="Missing or incomplete"><ul className="list">{r.missing.map((m, i) => <li key={i}><b className="legal">{m.item}</b><div className="small muted">{m.detail} {m.page && `Page ${m.page}.`}</div></li>)}</ul></Panel>}
      <Facts title="Parties" rows={r.parties.map((p) => [p.name, p.role])} /><Facts title="Dates" rows={r.dates.map((d) => [d.text, d.quote, d.page])} /><Facts title="Amounts" rows={r.amounts.map((d) => [d.text, d.quote, d.page])} /><Facts title="Addresses" rows={r.addresses.map((a) => [a.text, ''])} /><Facts title="Names and places" rows={r.people.slice(0, 15).map((p) => [p.name, `${nice(p.kind)}, ${p.count} ${p.count === 1 ? 'mention' : 'mentions'}`])} />
    </div></div></div>}</Run>
}
const Facts = ({ title, rows }) => { const [all, setAll] = useState(false); return rows.length > 0 && <Panel title={title} aside={<Kind k="extracted" />}><ul className="list">{rows.slice(0, all ? 99 : 6).map(([a, b, p], i) => <li key={i}><b className="wrap">{a}</b><div className="small muted wrap">{b}{p && ` (page ${p})`}</div></li>)}</ul>{rows.length > 6 && !all && <div className="pad"><button className="link" onClick={() => setAll(true)}>Show all {rows.length}</button></div>}</Panel> }

function Brief({ id }) {
  return <Run url={`/documents/${id}/brief`} what="Preparing the brief">{(b) => <div className="split"><div className="stack" style={{ gap: 18 }}><p className="muted prose">{b.mode === 'gemini' ? 'Written by Gemini. Each point carries a quote that was matched to the page.' : 'Assembled from the document’s own sentences, picked by wording and position. Read the full text before relying on it.'}{b.dropped_points > 0 && ` ${b.dropped_points} points were removed because they could not be traced.`}</p>
    {b.sections.map((s) => <Panel key={s.key} title={s.title} pad>{s.points.length ? s.points.map((p, i) => <div key={i} className="stack" style={{ gap: 4 }}><div className={`quote${p.kind === 'interpretation' ? ' ai' : ''}`}>{p.text}</div><div className="row small"><Kind k={p.kind} /><Link to={`/documents/${id}?page=${p.page}&q=${encodeURIComponent(p.quote.slice(0, 140))}`}>{p.para && `Paragraph ${p.para}, `}page {p.page}</Link></div></div>) : <p className="muted">Not identified in this document.</p>}</Panel>)}</div>
    <div className="stack" style={{ gap: 18 }}>{b.parties.length > 0 && <Facts title="Parties involved" rows={b.parties.map((p) => [p, ''])} />}<Panel title="Relevant provisions" aside={<Kind k="extracted" />}><ul className="list">{b.provisions.map((p) => <li key={p}>{p}</li>)}{!b.provisions.length && <li className="muted">None recognised.</li>}</ul></Panel><Panel title="Judgments cited" aside={<Kind k="extracted" />}><ul className="list">{b.precedents.map((p, i) => <li key={i}>{p.case_name && <b>{p.case_name}</b>} {p.citation}{p.page && <span className="small muted"> page {p.page}</span>}</li>)}{!b.precedents.length && <li className="muted">None recognised.</li>}</ul></Panel></div></div>}</Run>
}

export function Similar({ url }) {
  const s = useLoad(url)
  return <Load state={s}>{(rows) => <div className="stack"><p className="muted prose">Scores combine passage similarity (60%), shared legal issues (30%) and shared provisions (10%). They rank reading order and do not predict an outcome.</p>{rows.length ? rows.map((r) => <Panel key={r.id} title={<Link to={`/documents/${r.id}`}>{r.title}</Link>} aside={<span className="num"><b>{r.score}</b> of 100</span>} pad><p className="small muted">{[r.citation, r.court, day(r.date)].filter(Boolean).join(' · ')}</p><div className="row">{r.shared_issues.map((x) => <Tag key={x} tone="navy">{x}</Tag>)}{r.shared_provisions.slice(0, 5).map((x) => <Tag key={x}>{x}</Tag>)}{!r.shared_issues.length && !r.shared_provisions.length && <span className="muted">No named issue or provision in common. Matched on wording only.</span>}</div>
    {r.passages.slice(0, 1).map((p, i) => <div key={i} className="pair"><div><div className="small muted">Passage compared</div><div className="quote">{p.your_text}</div></div><div><div className="small muted">Closest passage, <Link to={`/documents/${r.id}?page=${p.page}`}>page {p.page}</Link></div><div className="quote">{p.text.slice(0, 520)}{p.text.length > 520 && '…'}</div></div></div>)}</Panel>) : <p className="empty">No similar judgments in the library.</p>}</div>}</Load>
}
