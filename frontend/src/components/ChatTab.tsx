import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { newSessionId, when } from '../format'
import type { ChatReply, ChatSession, ChatTurn, Customer } from '../types'
import { Button, Empty, ErrorText } from './ui'
import './ChatTab.css'

const EXAMPLES = [
  "What's my balance?",
  'How much is the overdraft fee?',
  "I don't recognize a charge on my card",
  'What are your opening hours?',
  'I want to speak to a person',
]

interface Turn {
  id: number
  message: string
  reply?: ChatReply
  error?: string
  status?: ChatTurn['status']
}

const displayTurns = (turns: ChatTurn[]): Turn[] => turns.map((turn) => ({
  id: turn.turn_id,
  message: turn.message,
  reply: turn.reply ?? undefined,
  status: turn.status,
}))

export function ChatTab({ customer }: { customer: Customer | null }) {
  if (!customer) {
    return <section className="card"><Empty>Pick a customer first to view their conversations.</Empty></section>
  }
  // A customer switch unmounts the previous conversation and isolates its pending requests.
  return <Conversation key={customer.customer_id} customer={customer} />
}

function Conversation({ customer }: { customer: Customer }) {
  const customerId = customer.customer_id
  const [sessionId, setSessionId] = useState(newSessionId)
  const [sessions, setSessions] = useState<ChatSession[]>([])
  const [moreSessions, setMoreSessions] = useState(false)
  const [turns, setTurns] = useState<Turn[]>([])
  const [moreTurns, setMoreTurns] = useState(false)
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const [loading, setLoading] = useState(true)
  const [historyError, setHistoryError] = useState<string | null>(null)
  const messages = useRef<HTMLDivElement>(null)
  const revision = useRef(0)
  const skipScroll = useRef(false)

  useEffect(() => {
    let cancelled = false
    async function restore() {
      try {
        const { data } = await api.chatSessions(customerId)
        if (cancelled) return
        setSessions(data)
        setMoreSessions(data.length === 50)
        if (data[0]) {
          const saved = (await api.chatSession(customerId, data[0].session_id)).data
          if (cancelled) return
          setSessionId(saved.session.session_id)
          setTurns(displayTurns(saved.turns))
          setMoreTurns(saved.has_more)
        }
      } catch (err) {
        if (!cancelled) setHistoryError(errorText(err))
      } finally {
        if (!cancelled) setLoading(false)
      }
    }
    void restore()
    return () => { cancelled = true }
  }, [customerId])

  useEffect(() => {
    if (skipScroll.current) {
      skipScroll.current = false
      return
    }
    const el = messages.current
    el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [turns])

  async function openSession(id: string) {
    const token = ++revision.current
    setLoading(true)
    setHistoryError(null)
    try {
      const { data } = await api.chatSession(customerId, id)
      if (revision.current !== token) return
      setSessionId(id)
      setTurns(displayTurns(data.turns))
      setMoreTurns(data.has_more)
      setText('')
    } catch (err) {
      if (revision.current === token) setHistoryError(errorText(err))
    } finally {
      if (revision.current === token) setLoading(false)
    }
  }

  async function loadOlder() {
    const first = turns.find((turn) => turn.id > 0)
    if (!first) return
    setLoading(true)
    setHistoryError(null)
    try {
      const { data } = await api.chatSession(customerId, sessionId, first.id)
      skipScroll.current = true
      setTurns((all) => [...displayTurns(data.turns), ...all])
      setMoreTurns(data.has_more)
    } catch (err) {
      setHistoryError(errorText(err))
    } finally {
      setLoading(false)
    }
  }

  async function loadMoreSessions() {
    setLoading(true)
    setHistoryError(null)
    try {
      const { data } = await api.chatSessions(customerId, sessions.length)
      setSessions((all) => [...all, ...data.filter((s) => !all.some((a) => a.session_id === s.session_id))])
      setMoreSessions(data.length === 50)
    } catch (err) {
      setHistoryError(errorText(err))
    } finally {
      setLoading(false)
    }
  }

  async function send(message: string) {
    const trimmed = message.trim()
    if (!trimmed || busy || loading) return
    const id = -Date.now()
    const update = (patch: Partial<Turn>) =>
      setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, ...patch } : turn)))

    setTurns((all) => [...all, { id, message: trimmed }])
    setText('')
    setBusy(true)
    setHistoryError(null)
    try {
      const { data } = await api.chat(customerId, sessionId, trimmed)
      update({ reply: data })
      try {
        const saved = (await api.chatSession(customerId, sessionId)).data
        setTurns((all) => [
          ...all.filter((turn) => turn.id > 0 && turn.id < saved.turns[0].turn_id),
          ...displayTurns(saved.turns),
        ])
        setSessions((all) => [saved.session, ...all.filter((s) => s.session_id !== sessionId)])
      } catch (err) {
        setHistoryError(`Reply received, but history could not refresh: ${errorText(err)}`)
      }
    } catch (err) {
      update({ error: errorText(err) })
    } finally {
      setBusy(false)
    }
  }

  function submit(e: FormEvent) {
    e.preventDefault()
    void send(text)
  }

  function restart() {
    revision.current += 1
    setTurns([])
    setSessionId(newSessionId())
    setMoreTurns(false)
    setText('')
    setHistoryError(null)
  }

  return (
    <div className="chat-layout">
      <aside className="card session-history" aria-label="Saved conversations">
        <div>
          <h2>Conversations</h2>
          <p className="muted small">Saved for {customer.name}</p>
        </div>
        <div className="session-list">
          {sessions.length === 0 && <Empty>{loading ? 'Loading conversations…' : 'Your conversations will appear here after you send a message.'}</Empty>}
          {sessions.map((session) => (
            <button
              key={session.session_id}
              type="button"
              className={`session-item ${session.session_id === sessionId ? 'selected' : ''}`}
              aria-pressed={session.session_id === sessionId}
              disabled={busy || loading}
              onClick={() => void openSession(session.session_id)}
            >
              <span className="session-title">{session.title}</span>
              <span className="muted small">{session.turn_count} {session.turn_count === 1 ? 'message' : 'messages'} · {when(session.updated_at)}</span>
            </button>
          ))}
        </div>
        {moreSessions && <Button variant="secondary" small disabled={busy || loading} onClick={() => void loadMoreSessions()}>More conversations</Button>}
      </aside>

      <section className="card chat">
        <div className="card-head">
          <div>
            <h2>Chat as {customer.name}</h2>
            <p className="muted small">Session <span className="mono">{sessionId}</span></p>
            <p className="muted small">History is saved. The last 5 successful turns provide context.</p>
            <ErrorText error={historyError} />
          </div>
          <Button variant="secondary" small disabled={busy || loading} onClick={restart}>New session</Button>
        </div>

        <div className="messages" ref={messages} aria-live="polite" aria-busy={loading}>
          {moreTurns && <Button variant="secondary" small disabled={busy || loading} onClick={() => void loadOlder()}>Load earlier messages</Button>}
          {turns.length === 0 && <Empty>{loading ? 'Loading conversation…' : 'Type a message below or start with an example.'}</Empty>}
          {turns.map((turn) => (
            <div key={turn.id} className="turn">
              <p className="bubble">{turn.message}</p>
              {turn.reply ? <Reply reply={turn.reply} /> : turn.error ? (
                <p className="error">{turn.error}</p>
              ) : turn.status === 'INTERRUPTED' ? (
                <p className="muted small">This request was interrupted before a reply was saved. You can send it again.</p>
              ) : (
                <p className="thinking">{turn.status === 'PENDING' ? 'Request in progress. Reopen this conversation to refresh.' : 'Waiting for the model…'}</p>
              )}
            </div>
          ))}
        </div>

        <div className="chips" aria-label="Example messages">
          {EXAMPLES.map((example) => (
            <button key={example} type="button" className="chip" disabled={busy || loading} onClick={() => void send(example)}>{example}</button>
          ))}
        </div>
        <form className="composer" onSubmit={submit}>
          <input id="chat-message" aria-label="Message" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ask about balances, fees, or a charge" maxLength={2000} autoComplete="off" disabled={loading} />
          <Button type="submit" busy={busy} disabled={loading || !text.trim()}>Send</Button>
        </form>
      </section>
    </div>
  )
}

// The same fields the API returns, so the reply reads like the response body.
function Reply({ reply }: { reply: ChatReply }) {
  return (
    <dl className="reply">
      <dt>intent</dt>
      <dd>
        <span className="tag">{reply.intent}</span>
        {reply.fallback && <span className="tag tag-outline">fallback</span>}
      </dd>
      <dt>confidence_score</dt>
      <dd className="mono">{reply.confidence_score.toFixed(2)}</dd>
      <dt>suggested_action</dt>
      <dd>{reply.suggested_action}</dd>
      {reply.tools_used.length > 0 && (
        <>
          <dt>tools_used</dt>
          <dd className="mono">{reply.tools_used.join(', ')}</dd>
        </>
      )}
    </dl>
  )
}
