import { FormEvent, useEffect, useRef, useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import { createThread, run, type Health, type Progress, type Source } from './api'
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
        'Search and save source excerpts. To generate a report, set OPENAI_API_KEY in backend/.env and restart the server.') :
        'Check that the research server is running and the Vite proxy points to it.'}</p>
      <button onClick={refresh}>Check connection</button>
    </div>
  </details>
}

function Brief({ start, health }: { start: (text: string) => void; health?: Health | null }) {
  const [question, setQuestion] = useState('')
  const field = useRef<HTMLTextAreaElement>(null)
  function submit(event: FormEvent) {
    event.preventDefault()
    if (question.trim()) start(question.trim())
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
        <span className="mode"><Icon name={health?.a2a_configured ? 'team' : 'search'} />
          {health && !health.llm_configured ? 'Source digest' : 'Deep research'}
          {health?.a2a_configured && ' · A2A'}
        </span>
        <button className="primary" disabled={!question.trim() || !health}>Start research <Icon name="arrow" /></button>
      </div>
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
  const [question, setQuestion] = useState('')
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

  function reset() {
    active.current?.abort()
    active.current = undefined
    if (location.hash) history.replaceState(null, '', location.pathname + location.search)
    window.scrollTo(0, 0)
    setLog([])
    setSources([])
    setDraft('')
    setError('')
    setPhase('ready')
    check()
  }

  async function research(input: { message: string } | { resume: 'approve' | 'reject' }) {
    if (active.current) return
    const controller = new AbortController()
    active.current = controller
    const { signal } = controller
    setError('')
    setPhase('running')
    try {
      if ('message' in input) {
        setQuestion(input.message)
        thread.current = await createThread(signal)
      }
      let outcome: Phase | undefined
      await run(thread.current, 'resume' in input ? { ...input, draft_id: draftId.current } : input, frame => {
        if (signal.aborted) return
        switch (frame.type) {
          case 'progress':
            setLog(items => [...items, frame])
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
        {phase !== 'ready' && <button className="secondary" onClick={reset} disabled={busy && !!draft}>
          <Icon name="plus" size={16} /> New research</button>}
      </div>
    </header>
    {phase === 'ready' ? <Brief start={message => research({ message })} health={health} /> :
      <main className="workspace">
        <div className="eyebrow">Research question</div>
        <h1>{question}</h1>
        <div className="columns">
          <aside>
            <h2>Activity</h2>
            <ol className={busy ? 'running' : ''} aria-live="polite">
              {log.length === 0 && busy && <li>Starting research…</li>}
              {log.map((item, i) => <li key={i}>{item.content}
                {item.query && !item.content.includes(item.query) && <p>{item.query}</p>}
              </li>)}
            </ol>
            {sources.length > 0 && <Sources sources={sources} />}
          </aside>
          <div className="paper">
            {error && <div role="alert">{error}</div>}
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
            </> : busy && <div className="waiting">
              <Icon name="file" size={30} />
              <h3>{log[log.length - 1]?.content || 'Starting research…'}</h3>
              <p>{sources.length} {sources.length === 1 ? 'source' : 'sources'} collected</p>
            </div>}
          </div>
        </div>
      </main>}
  </>
}
