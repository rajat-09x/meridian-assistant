import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { newSessionId } from '../format'
import type { ChatReply, Customer } from '../types'
import { Button, Empty, IntentBadge } from './ui'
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
}

export function ChatTab({ customer }: { customer: Customer | null }) {
  const [sessionId, setSessionId] = useState(newSessionId)
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const end = useRef<HTMLDivElement>(null)
  const customerId = customer?.customer_id

  useEffect(() => {
    setTurns([])
    setSessionId(newSessionId())
  }, [customerId])

  useEffect(() => {
    end.current?.scrollIntoView({ block: 'nearest' })
  }, [turns])

  if (!customer) {
    return (
      <section className="card">
        <Empty>Pick a customer first. The assistant answers using that customer's accounts.</Empty>
      </section>
    )
  }

  const current = customer

  async function send(message: string) {
    const trimmed = message.trim()
    if (!trimmed || busy) return
    const id = Date.now()
    const update = (patch: Partial<Turn>) =>
      setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, ...patch } : turn)))

    setTurns((all) => [...all, { id, message: trimmed }])
    setText('')
    setBusy(true)
    try {
      const { data } = await api.chat(current.customer_id, sessionId, trimmed)
      update({ reply: data })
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
    setTurns([])
    setSessionId(newSessionId())
  }

  return (
    <section className="card chat">
      <div className="card-head">
        <div>
          <h2>Chat as {customer.name}</h2>
          <p className="muted small">
            Session <span className="mono">{sessionId}</span>. The last 5 turns go to the model
            as context.
          </p>
        </div>
        <Button variant="secondary" size="sm" onClick={restart}>
          New session
        </Button>
      </div>

      <div className="conversation" aria-live="polite">
        {turns.length === 0 && <Empty>Type a message below or start with one of the examples.</Empty>}
        {turns.map((turn) => (
          <div key={turn.id} className="turn">
            <p className="bubble">{turn.message}</p>
            {turn.reply && <Reply reply={turn.reply} />}
            {turn.error && <p className="error">{turn.error}</p>}
            {!turn.reply && !turn.error && <p className="thinking">Waiting for the model…</p>}
          </div>
        ))}
        <div ref={end} />
      </div>

      <div className="chips" aria-label="Example messages">
        {EXAMPLES.map((example) => (
          <button
            key={example}
            type="button"
            className="chip"
            disabled={busy}
            onClick={() => void send(example)}
          >
            {example}
          </button>
        ))}
      </div>
      <form className="composer" onSubmit={submit}>
        <input
          id="chat-message"
          value={text}
          onChange={(e) => setText(e.target.value)}
          placeholder="Ask about balances, fees, or a charge you don't recognize"
          maxLength={2000}
          autoComplete="off"
        />
        <Button type="submit" busy={busy} disabled={!text.trim()}>
          Send
        </Button>
      </form>
    </section>
  )
}

function Reply({ reply }: { reply: ChatReply }) {
  const percent = Math.round(reply.confidence_score * 100)
  return (
    <div className={reply.fallback ? 'reply reply-fallback' : 'reply'}>
      <div className="reply-meta">
        <IntentBadge intent={reply.intent} />
        <span className="confidence" title="confidence_score">
          <span className="meter">
            <span style={{ width: `${percent}%` }} />
          </span>
          {reply.confidence_score.toFixed(2)}
        </span>
        {reply.fallback && <span className="badge badge-warn">fallback</span>}
      </div>
      <p>{reply.suggested_action}</p>
      {reply.tools_used.length > 0 && (
        <p className="tools small">
          Tools called:{' '}
          {reply.tools_used.map((tool, i) => (
            <code key={i}>{tool}</code>
          ))}
        </p>
      )}
    </div>
  )
}
