import {
  ArrowRight,
  CircleAlert,
  MessagesSquare,
  RotateCw,
  SendHorizontal,
  Sparkles,
  TriangleAlert,
  Users,
  Wrench,
} from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { firstName, label, money, newSessionId } from '../format'
import type { ChatReply, Customer, Intent } from '../types'
import { Avatar, Button, Empty, INTENT_META, IntentBadge } from './ui'
import './ChatTab.css'

const EXAMPLES: { text: string; intent: Intent }[] = [
  { text: "What's my balance?", intent: 'BALANCE_INQUIRY' },
  { text: 'How much is the overdraft fee?', intent: 'FEE_INQUIRY' },
  { text: "I don't recognize a charge on my card", intent: 'DISPUTE_INITIATION' },
  { text: 'What are your opening hours?', intent: 'GENERAL_FAQ' },
  { text: 'I want to speak to a person', intent: 'ESCALATE_HUMAN' },
]

const INTENTS = Object.keys(INTENT_META) as Intent[]

const TOOLS = [
  { name: 'get_account_balance', text: "Balances of the customer's accounts" },
  { name: 'get_recent_transactions', text: 'Their latest card payments' },
  { name: 'get_fee_schedule', text: "The bank's fee table" },
]

interface Turn {
  id: number
  message: string
  reply?: ChatReply
  error?: string
  ms?: number
}

interface Props {
  customer: Customer | null
  onSetup: () => void
}

export function ChatTab({ customer, onSetup }: Props) {
  const [sessionId, setSessionId] = useState(newSessionId)
  const [turns, setTurns] = useState<Turn[]>([])
  const [text, setText] = useState('')
  const [busy, setBusy] = useState(false)
  const messages = useRef<HTMLDivElement>(null)
  const customerId = customer?.customer_id

  useEffect(() => {
    setTurns([])
    setSessionId(newSessionId())
  }, [customerId])

  useEffect(() => {
    const el = messages.current
    el?.scrollTo({ top: el.scrollHeight, behavior: 'smooth' })
  }, [turns])

  if (!customer) {
    return (
      <section className="card">
        <Empty
          icon={Users}
          title="No customer selected"
          action={
            <Button icon={Users} onClick={onSetup}>
              Go to customers
            </Button>
          }
        >
          The assistant answers with the selected customer's accounts and payments, so create one
          first.
        </Empty>
      </section>
    )
  }

  const current = customer

  async function send(message: string) {
    const trimmed = message.trim()
    if (!trimmed || busy) return
    const id = Date.now()
    const started = performance.now()
    const update = (patch: Partial<Turn>) =>
      setTurns((all) => all.map((turn) => (turn.id === id ? { ...turn, ...patch } : turn)))

    setTurns((all) => [...all, { id, message: trimmed }])
    setText('')
    setBusy(true)
    try {
      const { data } = await api.chat(current.customer_id, sessionId, trimmed)
      update({ reply: data, ms: performance.now() - started })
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

  const replies = turns.flatMap((turn) => (turn.reply ? [turn.reply] : []))
  const intentCount = (intent: Intent) => replies.filter((r) => r.intent === intent).length
  const toolCount = (tool: string) =>
    replies.reduce((sum, r) => sum + r.tools_used.filter((t) => t === tool).length, 0)

  return (
    <div className="chat-layout">
      <section className="card chat-panel">
        <header className="chat-head">
          <span className="bot-avatar">
            <Sparkles size={20} aria-hidden />
          </span>
          <div className="chat-head-text">
            <h2>Meridian Assistant</h2>
            <p>
              Chatting as <strong>{customer.name}</strong> · session{' '}
              <span className="mono">{sessionId}</span>
            </p>
          </div>
          <Button variant="secondary" size="sm" icon={RotateCw} onClick={restart}>
            New session
          </Button>
        </header>

        <div className="messages" ref={messages} aria-live="polite">
          {turns.length === 0 ? (
            <div className="chat-intro">
              <span className="bot-avatar lg">
                <Sparkles size={28} aria-hidden />
              </span>
              <p className="intro-title">Hi {firstName(customer.name)}, how can I help?</p>
              <p className="intro-text">
                Every reply shows the intent the model picked, how confident it was and which
                tools it called. Try one of these:
              </p>
              <div className="intro-grid">
                {EXAMPLES.map((example) => {
                  const Icon = INTENT_META[example.intent].icon
                  return (
                    <button
                      key={example.text}
                      type="button"
                      className="intro-card"
                      disabled={busy}
                      onClick={() => void send(example.text)}
                    >
                      <span className={`intent-icon intent-${example.intent.toLowerCase()}`}>
                        <Icon size={17} aria-hidden />
                      </span>
                      <span>{example.text}</span>
                      <ArrowRight size={16} className="intro-arrow" aria-hidden />
                    </button>
                  )
                })}
              </div>
            </div>
          ) : (
            turns.map((turn) => (
              <div key={turn.id} className="turn">
                <div className="msg msg-user">
                  <p className="bubble">{turn.message}</p>
                  <Avatar name={customer.name} size="sm" />
                </div>
                <div className="msg msg-bot">
                  <span className="bot-avatar sm">
                    <Sparkles size={15} aria-hidden />
                  </span>
                  {turn.reply ? (
                    <Reply reply={turn.reply} ms={turn.ms} />
                  ) : turn.error ? (
                    <p className="reply reply-error">
                      <CircleAlert size={16} aria-hidden />
                      {turn.error}
                    </p>
                  ) : (
                    <div className="typing" role="status" aria-label="Waiting for the model">
                      <span />
                      <span />
                      <span />
                    </div>
                  )}
                </div>
              </div>
            ))
          )}
        </div>

        <footer className="chat-foot">
          {turns.length > 0 && (
            <div className="chips suggestions" aria-label="Example messages">
              {EXAMPLES.map((example) => (
                <button
                  key={example.text}
                  type="button"
                  className="chip"
                  disabled={busy}
                  onClick={() => void send(example.text)}
                >
                  {example.text}
                </button>
              ))}
            </div>
          )}
          <form className="composer" onSubmit={submit}>
            <MessagesSquare size={18} className="composer-icon" aria-hidden />
            <input
              id="chat-message"
              value={text}
              onChange={(e) => setText(e.target.value)}
              placeholder="Ask about balances, fees or a charge you don't recognize"
              maxLength={2000}
              autoComplete="off"
            />
            <Button type="submit" busy={busy} disabled={!text.trim()} icon={SendHorizontal}>
              Send
            </Button>
          </form>
          <p className="composer-hint">
            <code>POST /assistant/chat</code> · the last 5 turns go to the model as context
          </p>
        </footer>
      </section>

      <aside className="chat-side">
        <section className="card">
          <h3>What the tools can see</h3>
          <div className="side-customer">
            <Avatar name={customer.name} />
            <div>
              <strong>{customer.name}</strong>
              <span className="mono">{customer.customer_id}</span>
            </div>
          </div>
          {customer.accounts.length === 0 ? (
            <p className="side-note">
              No accounts yet, so a balance question gets an offer to open one.
            </p>
          ) : (
            <ul className="side-accounts">
              {customer.accounts.map((a) => (
                <li key={a.account_id}>
                  <span className={`dot dot-${a.type}`} />
                  {label(a.type)}
                  <span className="amount">{money(a.balance)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="card">
          <h3>Intents this session</h3>
          <ul className="side-list">
            {INTENTS.map((intent) => {
              const Icon = INTENT_META[intent].icon
              const count = intentCount(intent)
              return (
                <li key={intent}>
                  <span className={`intent-icon intent-${intent.toLowerCase()}`}>
                    <Icon size={15} aria-hidden />
                  </span>
                  <div>
                    <strong>{intent}</strong>
                    <span>{INTENT_META[intent].hint}</span>
                  </div>
                  <span className={count > 0 ? 'side-count on' : 'side-count'}>{count}</span>
                </li>
              )
            })}
          </ul>
        </section>

        <section className="card">
          <h3>Read-only tools</h3>
          <ul className="side-list">
            {TOOLS.map((tool) => {
              const count = toolCount(tool.name)
              return (
                <li key={tool.name}>
                  <span className="intent-icon tool-icon">
                    <Wrench size={15} aria-hidden />
                  </span>
                  <div>
                    <strong>{tool.name}</strong>
                    <span>{tool.text}</span>
                  </div>
                  <span className={count > 0 ? 'side-count on' : 'side-count'}>{count}</span>
                </li>
              )
            })}
          </ul>
        </section>
      </aside>
    </div>
  )
}

function Reply({ reply, ms }: { reply: ChatReply; ms?: number }) {
  const score = reply.confidence_score
  const level = score >= 0.75 ? 'high' : score >= 0.5 ? 'mid' : 'low'
  return (
    <div className={reply.fallback ? 'reply reply-fallback' : 'reply'}>
      <div className="reply-head">
        <IntentBadge intent={reply.intent} />
        <span className={`confidence conf-${level}`} title="confidence_score">
          <span className="meter">
            <span style={{ width: `${Math.round(score * 100)}%` }} />
          </span>
          {score.toFixed(2)}
        </span>
        {reply.fallback && (
          <span className="badge badge-warn">
            <TriangleAlert size={13} aria-hidden />
            fallback
          </span>
        )}
        {ms !== undefined && <span className="reply-ms">{(ms / 1000).toFixed(2)}s</span>}
      </div>
      <p className="reply-text">{reply.suggested_action}</p>
      {reply.tools_used.length > 0 && (
        <div className="reply-tools">
          <Wrench size={13} aria-hidden />
          Called
          {reply.tools_used.map((tool, i) => (
            <code key={i}>{tool}</code>
          ))}
        </div>
      )}
    </div>
  )
}
