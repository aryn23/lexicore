import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { download, post, put } from '../api'
import { Err, F, Head, Load, Modal, Panel, Tag, useAction, useAuth, useLoad, when } from '../ui'
import { CiteRow } from './Research'

export function DraftHome() {
  const t = useLoad('/drafts/templates'), s = useLoad('/drafts'), nav = useNavigate()
  return <><Head title="Legal Drafting">Pick a template, enter the facts, then edit. Anything you leave out appears as a marked blank.</Head><div className="split">
    <Panel title="Saved drafts"><Load state={s}>{(d) => d.length ? <div className="scroll"><table><thead><tr><th>Title</th><th>Type</th><th>Version</th><th>Last saved</th></tr></thead><tbody>{d.map((x) => <tr key={x.id}><td><Link to={`/drafting/${x.id}`}>{x.title}</Link></td><td>{x.category_name}</td><td className="num">{x.version}</td><td className="num">{when(x.updated_at)}</td></tr>)}</tbody></table></div> : <p className="empty">No drafts yet. Choose a template to start.</p>}</Load></Panel>
    <Panel title="Start from a template" pad><Load state={t}>{(d) => <ul className="templates" style={{ columns: 1 }}>{d.map((x) => <li key={x.key}><button onClick={() => nav(`/drafting/new/${x.key}`)}><span>{x.name}</span><span className="small muted">{x.fields.length} fields</span></button></li>)}</ul>}</Load></Panel></div></>
}

export function NewDraft() {
  const { category } = useParams(), [sp] = useSearchParams(), t = useLoad('/drafts/templates'), cases = useLoad('/cases'), nav = useNavigate(), act = useAction()
  const [v, setV] = useState({}), [title, setTitle] = useState(''), [c, setC] = useState(sp.get('case') || '')
  const chosen = cases.data?.find((x) => x.id === c)
  return <Load state={t}>{(all) => { const x = all.find((y) => y.key === category); if (!x) return <Err>This template does not exist.</Err>; const set = (k) => (e) => setV({ ...v, [k]: e.target.value })
    const fill = () => { const n = { ...v }; for (const f of x.fields) { if (n[f.key]) continue; if (['client_name', 'applicant'].includes(f.key) && chosen.client) n[f.key] = chosen.client; if (['recipient_name', 'respondent'].includes(f.key) && chosen.opposing_party) n[f.key] = chosen.opposing_party; if (f.key === 'court' && chosen.court) n[f.key] = chosen.court; if (f.key === 'case_ref' && chosen.case_number) n[f.key] = chosen.case_number; if (f.key === 'matter') n[f.key] = chosen.title } setV(n) }
    return <><Head title={x.name} crumb={<Link to="/drafting">Legal Drafting</Link>}>Enter only what you know. Empty fields become blanks in the draft and are listed for you to complete.</Head><form className="stack" style={{ maxWidth: 820 }} onSubmit={(e) => { e.preventDefault(); act.run(async () => { const d = await post('/drafts', { category, title: title || x.name, fields: v, case_id: c || null }); nav(`/drafting/${d.id}`) }) }}><Err>{act.error}</Err>
      <Panel pad><div className="form"><F label="Draft title"><input value={title} maxLength={300} onChange={(e) => setTitle(e.target.value)} placeholder={x.name} /></F><F label="Case (optional)"><select value={c} onChange={(e) => setC(e.target.value)}><option value="">No case</option>{cases.data?.map((k) => <option key={k.id} value={k.id}>{k.title}</option>)}</select></F></div>{chosen && <div><button type="button" className="link" onClick={fill}>Fill empty fields from the case record</button></div>}</Panel>
      <Panel title="Details" pad><div className="form">{x.fields.map((f) => <F key={f.key} wide={f.type === 'textarea'} label={f.label + (f.hint ? `. ${f.hint}` : '')}>{f.type === 'textarea' ? <textarea value={v[f.key] || ''} onChange={set(f.key)} /> : <input type={f.type} value={v[f.key] || ''} onChange={set(f.key)} />}</F>)}</div></Panel><div><button className="btn primary" disabled={act.busy}>Generate draft</button></div></form></> }}</Load>
}

export function DraftEditor() {
  const { id } = useParams(), s = useLoad(`/drafts/${id}`)
  return <Load state={s}>{(d) => <Editor key={`${d.id}:${d.version}`} d={d} reload={() => s.reload(true)} />}</Load>
}

function Editor({ d, reload }) {
  const { user } = useAuth(), sug = useLoad(`/drafts/suggestions/${d.category}`), act = useAction(), ref = useRef()
  const [text, setText] = useState(d.content), [title, setTitle] = useState(d.title), [ask, setAsk] = useState(null), [checks, setChecks] = useState(null), [old, setOld] = useState(null)
  const dirty = text !== d.content || title !== d.title
  useEffect(() => { if (!dirty) return; const f = (e) => e.preventDefault(); addEventListener('beforeunload', f); return () => removeEventListener('beforeunload', f) }, [dirty])
  const blanks = [...new Set(text.match(/\[[^\]\n]{2,80}\]/g) || [])]
  const save = async () => { await put(`/drafts/${d.id}`, { title, content: text, version: d.version }); await reload() }
  const out = (format) => act.run(async () => { if (dirty) await put(`/drafts/${d.id}`, { title, content: text, version: d.version }); await download(`/drafts/${d.id}/export`, { format }); if (dirty) await reload() })
  const goto = (b) => { const i = text.indexOf(b), t = ref.current; t.focus(); t.setSelectionRange(i, i + b.length); t.scrollTop = (text.slice(0, i).split('\n').length - 4) * 26 }
  const insert = (c) => { const i = ref.current.selectionEnd || text.length; const at = text.indexOf('\n\n', i); const p = at < 0 ? text.length : at; const block = `\n\n${c.title}. ${c.text}`; setText(text.slice(0, p) + block + text.slice(p)); setTimeout(() => { ref.current.focus(); ref.current.setSelectionRange(p + 2, p + block.length) }) }
  return <><Head title={title || 'Untitled draft'} crumb={<Link to="/drafting" onClick={(e) => { if (dirty && !confirm('Leave without saving your changes?')) e.preventDefault() }}>Legal Drafting</Link>} actions={<><button className="btn" disabled={act.busy} onClick={() => out('docx')}>Export DOCX</button><button className="btn" disabled={act.busy} onClick={() => out('pdf')}>Export PDF</button><button className="btn primary" disabled={!dirty || act.busy} onClick={() => act.run(save)}>{dirty ? 'Save' : 'Saved'}</button></>}>{d.category_name}, version {d.version}. Last saved {when(d.updated_at)}.</Head><Err>{act.error}</Err>
    <div className="split"><div className="stack"><F label="Title"><input value={title} onChange={(e) => setTitle(e.target.value)} /></F><div className="sheet"><div className="mark">{d.notice}</div><textarea ref={ref} aria-label="Draft text" value={text} onChange={(e) => setText(e.target.value)} spellCheck /></div></div>
      <div className="stack" style={{ gap: 18 }}>
        <Panel title={`Blanks to complete (${blanks.length})`}>{blanks.length ? <ul className="list">{blanks.map((b) => <li key={b}><button className="link legal" onClick={() => goto(b)}>{b.slice(1, -1).replace(': to be supplied', '')}</button></li>)}</ul> : <p className="empty">No blanks remain.</p>}</Panel>
        <Panel title="Clause suggestions"><ul className="list">{sug.data?.clauses.map((c) => <li key={c.key}><details><summary><b>{c.title}</b></summary><p style={{ margin: '6px 0' }}>{c.text}</p>{c.provision && <p className="small">Related: <Link to={`/documents/${c.provision.document_id}?page=${c.provision.page}`} target="_blank">{c.provision.text}</Link>, {c.provision.heading}</p>}</details><button className="link" onClick={() => insert(c)}>Insert after cursor</button></li>)}</ul></Panel>
        {sug.data?.provisions.length > 0 && <Panel title="Provisions to consider"><ul className="list">{sug.data.provisions.map((p) => <li key={p.text}><Link to={`/documents/${p.document_id}?page=${p.page}`} target="_blank">{p.text}</Link><div className="small muted">{p.heading}</div></li>)}</ul></Panel>}
        <Panel title="Checks" pad><button className="btn" disabled={act.busy} onClick={() => act.run(async () => setChecks(await post('/citations/verify', { text })))}>Check citations in this draft</button>{checks && (checks.length ? <ul className="stack">{checks.map((c, i) => <CiteRow key={i} c={c} />)}</ul> : <p className="muted">No citations were recognised.</p>)}
          <button className="btn" disabled={!user.ai.configured} onClick={() => { const t = ref.current, x = text.slice(t.selectionStart, t.selectionEnd); x.trim().length < 5 ? act.setError('Select a passage in the draft first, then ask for new wording.') : setAsk({ start: t.selectionStart, end: t.selectionEnd, passage: x }) }}>Rewrite selected passage with AI</button>{!user.ai.configured && <p className="small muted">AI rewriting is off because no Gemini API key is set. Templates and clauses work without it.</p>}</Panel>
        {d.versions.length > 1 && <Panel title="Earlier versions"><ul className="list">{d.versions.slice(1, 9).map((v) => <li key={v.version} className="row between"><span>Version {v.version} <span className="small muted">{when(v.at)}</span></span><button className="link" onClick={() => setOld(v)}>View</button></li>)}</ul></Panel>}
      </div></div>
    {ask && <Rewrite id={d.id} ask={ask} onClose={() => setAsk(null)} apply={(t) => { setText(text.slice(0, ask.start) + t + text.slice(ask.end)); setAsk(null) }} />}
    {old && <Modal title={`Version ${old.version}`} onClose={() => setOld(null)}><div className="body"><div className="pagetext">{old.content}</div><div><button className="btn" onClick={() => { setText(old.content); setOld(null) }}>Restore into the editor</button></div></div></Modal>}</>
}

function Rewrite({ id, ask, onClose, apply }) {
  const [i, setI] = useState(''), [r, setR] = useState(null), act = useAction()
  return <Modal title="Rewrite passage" onClose={onClose}><form onSubmit={(e) => { e.preventDefault(); act.run(async () => setR(await post(`/drafts/${id}/rewrite`, { passage: ask.passage, instruction: i }))) }}><div className="quote">{ask.passage}</div><F label="What should change?"><input required minLength={3} value={i} onChange={(e) => setI(e.target.value)} placeholder="Make the notice period mutual" /></F><Err>{act.error}</Err><div><button className="btn primary" disabled={act.busy}>{act.busy ? 'Writing…' : 'Suggest wording'}</button></div>{r && <><div className="quote ai">{r.text}</div>{r.new_numbers.length > 0 && <p className="legal">New figures to check: {r.new_numbers.join(', ')}</p>}{r.citations.length > 0 && <ul className="stack">{r.citations.map((c, k) => <CiteRow key={k} c={c} />)}</ul>}<div className="row"><Tag tone="red">AI interpretation</Tag><button type="button" className="btn" onClick={() => apply(r.text)}>Replace passage</button></div></>}</form></Modal>
}
