export type Health = { llm_configured: boolean; model: string; a2a_configured: boolean }
export type Source = { type: 'source'; id: number; title: string; url: string; snippet: string }
export type Progress = {
  type: 'progress'
  stage: string
  content: string
  query?: string
  analyst?: number
  status?: 'started' | 'completed'
  source_ids?: number[]
  notes?: string
  feedback?: string
}
export type BriefInput = { message: string; team: boolean }
type Frame =
  | Progress
  | Source
  | { type: 'interrupt'; value: { type: 'report'; draft: string; draft_id: string } }
  | { type: 'report'; url: string }
  | { type: 'error'; content: string }
  | { type: 'done' }

async function post(path: string, fields: object, signal: AbortSignal) {
  const response = await fetch(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ graph_id: 'deep_research', ...fields }),
    signal,
  })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(typeof error?.detail === 'string' ? error.detail : `Request failed (${response.status})`)
  }
  return response
}

export async function createThread(signal: AbortSignal): Promise<string> {
  const response = await post('/threads', {}, signal)
  const { thread_id } = await response.json()
  return thread_id
}

export async function run(
  id: string,
  input: BriefInput | { resume: 'approve' | 'reject'; draft_id: string },
  receive: (frame: Frame) => void,
  signal: AbortSignal,
) {
  const response = await post('/runs/stream', { thread_id: id, ...input }, signal)
  if (!response.body) throw new Error('The server returned an empty response.')
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let finished = false
  try {
    for (;;) {
      const { value, done } = await reader.read()
      if (done) break
      const parts = (buffer + value).split(/\r?\n\r?\n/)
      buffer = parts.pop() ?? ''
      for (const part of parts) {
        const data = part.split(/\r?\n/).filter(line => line.startsWith('data:'))
          .map(line => line.slice(5).trimStart()).join('\n')
        if (!data) continue
        const frame: Frame = JSON.parse(data)
        if (frame.type === 'error') throw new Error(frame.content)
        if (frame.type === 'done') finished = true
        receive(frame)
      }
    }
    if (!finished) throw new Error('Connection closed before research finished.')
  } finally {
    await reader.cancel().catch(() => undefined)
  }
}
