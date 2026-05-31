import { FormEvent, useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { createThread, run, type BriefInput, type Health, type Progress, type Source } from './api'
import { Icon, Landscape, Mark } from './Artwork'

const examples = [
  { icon: 'grid', text: 'How do solar panels generate electricity?' },
  { icon: 'leaf', text: 'Which urban trees are most effective at reducing summer heat?' },
  { icon: 'books', text: 'How does sleep affect long-term memory formation?' },
] as const

function Connection({ health, refresh }: { health?: Health | null; refresh: () => void }) {
  return <details className="connection" onBlur={event => {
    if (!event.currentTarget.contains(event.relatedTarget)) event.currentTarget.open = false
  }}>
    <summary><span className={health ? 'dot live' : 'dot'} />
      {health ? (health.llm_configured ? health.model : 'Connected') :
        health === null ? 'Offline' : 'Connecting'} <Icon name="chevron" size={14} />
    </summary>
    <div className="details">
      <strong>{health?.a2a_configured ? 'A2A researcher' : 'Local researcher'}</strong>
      <p>{health ? (health.llm_configured ? 'Your model plans the search, writes a report and reviews its claims.' :
        'Search and save source excerpts. For reports, start with --claude-code or set OPENAI_API_KEY in backend/.env and restart.') :
        'Check that the research server is running and the Vite proxy points to it.'}</p>
      <button onClick={refresh}>Check connection</button>
    </div>
  </details>
}

function Brief({ start, health, initial }: {
  start: (input: BriefInput) => void
  health?: Health | null
  initial: BriefInput
}) {
  const [question, setQuestion] = useState(initial.message)
  const [team, setTeam] = useState(initial.team)
  const field = useRef<HTMLTextAreaElement>(null)
  function submit(event: FormEvent) {
    event.preventDefault()
    if (question.trim() && health) start({ message: question.trim(), team: team && health.llm_configured })
  }
  return <main className="intro">
    <Landscape />
    <h1>What should we <em>research?</em></h1>
    <form onSubmit={submit} className="brief">
      <textarea ref={field} aria-label="Research question" placeholder="Ask a question or describe a topic…"
        value={question} rows={3} required onChange={e => setQuestion(e.target.value)}
        onKeyDown={e => {
          if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) e.currentTarget.form?.requestSubmit()
        }} />
      <div className="bar">
        {health?.llm_configured ? <div className="modes" role="group" aria-label="Research mode">
          <button type="button" aria-pressed={!team} onClick={() => setTeam(false)}>
            <Icon name="search" size={16} /> Deep research</button>
          <button type="button" aria-pressed={team} onClick={() => setTeam(true)}>
            <Icon name="team" size={16} /> Multi-agent</button>
        </div> : <span className="mode"><Icon name="search" />Source digest</span>}
        <button className="primary" disabled={!question.trim() || !health}>Start research <Icon name="arrow" /></button>
      </div>
      {health && <p className="route">
        {health.a2a_configured ? 'A2A worker' : 'Local search'} · {health.llm_configured ?
          (team ? 'Parallel analysts compare sources before writing and review.' : 'Plan, search, write and review a cited report.') :
          'Collect source excerpts without a language model.'}
      </p>}
    </form>
    {health === null && <p role="alert">Start the research server, then use the Offline menu to reconnect.</p>}
    <section className="examples" aria-label="Example questions">
      <h2>Try a question</h2>
      {examples.map(({ icon, text }) =>
        <button key={icon} onClick={() => { setQuestion(text); field.current?.focus() }}>
          <Icon name={icon} /><span>{text}</span><Icon name="upRight" size={16} />
        </button>)}
    </section>
  </main>
}

function Sources({ sources }: { sources: Source[] }) {
  return <section className="sources">
    <h2>Sources <span>{sources.length}</span></h2>
    {sources.map(s => <article key={s.id} id={`source-${s.id}`}>
      <a href={s.url} target="_blank" rel="noreferrer"><small>[{s.id}]</small> {s.title} <Icon name="upRight" size={14} /></a>
      <p>{s.snippet}</p>
    </article>)}
  </section>
}

type Phase = 'ready' | 'running' | 'approval' | 'rejected' | 'saved' | 'error'

function Waiting({ events, count }: { events: Progress[]; count: number }) {
  const [seconds, setSeconds] = useState(0)
  useEffect(() => {
    const started = Date.now()
    const timer = setInterval(() => setSeconds(Math.floor((Date.now() - started) / 1000)), 1000)
    return () => clearInterval(timer)
  }, [])
  const reading = events.filter(item => item.status === 'started').length
  return <div className="waiting">
    <Icon name="file" size={30} />
    <h3>{reading ? `${reading} ${reading === 1 ? 'analyst is' : 'analysts are'} reading…` :
      events[events.length - 1]?.content || 'Starting research…'}</h3>
    <p>{count} {count === 1 ? 'source' : 'sources'} collected · {Math.floor(seconds / 60)}m {seconds % 60}s elapsed</p>
  </div>
}

function Activity({ events, busy }: { events: Progress[]; busy: boolean }) {
  return <>
    <h2>Activity</h2>
    <ol className={busy ? 'running' : ''} aria-live="polite">
      {events.length === 0 && busy && <li>Starting research…</li>}
      {events.map((item, i) => <li key={i}>
        {item.analyst ? <>
          <strong>Analyst {item.analyst}</strong> · {item.status === 'completed' ?
            (item.notes ? 'Notes ready' : 'Insufficient evidence') : 'Reading'}
          <p>{item.query}</p>
          {item.notes && <details className="notes">
            <summary>View notes <Icon name="chevron" size={14} /></summary>
            <p>{item.notes.split(/(\[\d+\])/).map((part, j) => {
              const id = Number(part.slice(1, -1))
              return part.startsWith('[') && item.source_ids?.includes(id) ?
                <a className="citation" key={j} href={`#source-${id}`}>{part}</a> : part
            })}</p>
          </details>}
        </> : item.content}
        {item.feedback && <details className="notes">
          <summary>Review comments <Icon name="chevron" size={14} /></summary>
          <p>{item.feedback}</p>
        </details>}
      </li>)}
    </ol>
  </>
}

function Report({ draft, sources }: { draft: string; sources: Source[] }) {
  // Resolve numeric citations without rewriting the Markdown saved on disk.
  const references = sources.map(s => `[${s.id}]: #source-${s.id}`).join('\n')
  return <article className="report">
    <Markdown remarkPlugins={[remarkGfm]} components={{
      img: ({ alt }) => alt || null,
      a: ({ href, children }) => {
        if (href?.startsWith('#source-')) {
          return <a className="citation" href={href}>[{children}]</a>
        }
        return href && /^https?:\/\//i.test(href) ?
          <a href={href} target="_blank" rel="noreferrer">{children}</a> : <>{children}</>
      },
    }}>{references + '\n\n' + draft}</Markdown>
  </article>
}

export default function App() {
  const [health, setHealth] = useState<Health | null>()
  const [phase, setPhase] = useState<Phase>('ready')
  const [brief, setBrief] = useState<BriefInput>({ message: '', team: false })
  const [log, setLog] = useState<Progress[]>([])
  const [sources, setSources] = useState<Source[]>([])
  const [draft, setDraft] = useState('')
  const [error, setError] = useState('')
  const thread = useRef('')
  const draftId = useRef('')
  const active = useRef<AbortController>()
  const busy = phase === 'running'

  function check() {
    fetch('/health').then(response => {
      if (!response.ok) throw new Error()
      return response.json()
    }).then(setHealth).catch(() => setHealth(null))
  }

  useEffect(() => {
    check()
    return () => active.current?.abort()
  }, [])

  function reset(edit = false) {
    active.current?.abort()
    active.current = undefined
    if (location.hash) history.replaceState(null, '', location.pathname + location.search)
    window.scrollTo(0, 0)
    setLog([])
    setSources([])
    setDraft('')
    setError('')
    if (!edit) setBrief({ message: '', team: false })
    setPhase('ready')
    check()
  }

  async function research(input: BriefInput | { resume: 'approve' | 'reject' }) {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    const { signal } = controller
    setError('')
    setPhase('running')
    try {
      if ('message' in input) {
        setBrief(input)
        thread.current = await createThread(signal)
      }
      let outcome: Phase | undefined
      await run(thread.current, 'resume' in input ? { ...input, draft_id: draftId.current } : input, frame => {
        if (signal.aborted) return
        switch (frame.type) {
          case 'progress':
            setLog(items => frame.analyst && frame.status === 'completed' ?
              [...items.filter(item => item.analyst !== frame.analyst), frame] : [...items, frame])
            if (frame.stage === 'rejected') outcome = 'rejected'
            break
          case 'source':
            setSources(items => [...items.filter(s => s.id !== frame.id), frame])
            break
          case 'interrupt':
            setDraft(frame.value.draft)
            draftId.current = frame.value.draft_id
            outcome = 'approval'
            break
          case 'report':
            outcome = 'saved'
        }
      }, signal)
      if (!outcome) throw new Error('The run ended without a report or decision.')
      if (!signal.aborted) setPhase(outcome)
    } catch (err) {
      if (signal.aborted) return
      setError(err instanceof Error ? err.message : 'Could not finish research.')
      setPhase('error')
    } finally {
      if (active.current === controller) active.current = undefined
    }
  }

  return <>
    <header>
      <div className="brand"><Mark />LG Research</div>
      <div className="controls">
        <Connection health={health} refresh={check} />
        {phase !== 'ready' && <button className="secondary" onClick={() => reset()} disabled={busy && !!draft}>
          <Icon name="plus" size={16} /> New research</button>}
      </div>
    </header>
    {phase === 'ready' ? <Brief start={research} initial={brief} health={health} /> :
      <main className="workspace">
        <div className="eyebrow">{brief.team ? 'Multi-agent research' : 'Research question'}
          {health?.a2a_configured && ' · A2A'}</div>
        <h1>{brief.message}</h1>
        <div className="columns">
          <aside>
            <Activity events={log} busy={busy} />
            {sources.length > 0 && <Sources sources={sources} />}
          </aside>
          <div className="paper">
            {error && <div role="alert"><p>{error}</p>
              <button className="secondary" onClick={() => reset(true)}>Edit question</button>
            </div>}
            {draft ? <>
              <div className="decision" role="status">
                {phase === 'approval' && <>
                  <strong>Review draft</strong>
                  <button className="secondary" onClick={() => research({ resume: 'reject' })}>Reject</button>
                  <button className="primary" onClick={() => research({ resume: 'approve' })}><Icon name="check" /> Approve &amp; save</button>
                </>}
                {busy && <strong>Recording decision…</strong>}
                {phase === 'rejected' && <strong>Draft rejected</strong>}
                {phase === 'saved' && <>
                  <strong><Icon name="check" /> Report saved</strong>
                  <a className="primary" download="report.md" href={`/threads/${thread.current}/report`}>
                    <Icon name="down" /> Markdown</a>
                </>}
              </div>
              <Report draft={draft} sources={sources} />
            </> : busy && <Waiting events={log} count={sources.length} />}
          </div>
        </div>
      </main>}
  </>
}
