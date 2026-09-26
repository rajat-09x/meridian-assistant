import {
  Check,
  CircleAlert,
  CircleCheck,
  CircleQuestionMark,
  CircleX,
  Clock,
  Copy,
  Headset,
  Inbox,
  Info,
  LoaderCircle,
  Receipt,
  ShieldAlert,
  ShieldCheck,
  TriangleAlert,
  Wallet,
  X,
  type LucideIcon,
} from 'lucide-react'
import {
  useEffect,
  useRef,
  useState,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type ReactNode,
} from 'react'
import { hue, initials, label } from '../format'
import { notify } from '../toast'
import type { Intent, JobStatus, RiskLevel } from '../types'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: 'primary' | 'secondary' | 'ghost' | 'danger'
  size?: 'sm' | 'md' | 'lg'
  icon?: LucideIcon
  busy?: boolean
}

export function Button({
  variant = 'primary',
  size = 'md',
  icon: Icon,
  busy = false,
  className,
  children,
  disabled,
  type = 'button',
  ...rest
}: ButtonProps) {
  const classes = ['btn', `btn-${variant}`, `btn-${size}`, className].filter(Boolean).join(' ')
  const iconSize = size === 'sm' ? 15 : 17
  return (
    <button
      type={type}
      className={classes}
      disabled={disabled || busy}
      aria-busy={busy || undefined}
      {...rest}
    >
      {busy ? (
        <LoaderCircle size={iconSize} className="spin" aria-hidden />
      ) : (
        Icon && <Icon size={iconSize} aria-hidden />
      )}
      {children}
    </button>
  )
}

export async function copyText(value: string) {
  try {
    await navigator.clipboard.writeText(value)
    return true
  } catch {
    notify('error', 'Could not copy', 'The browser blocked clipboard access.')
    return false
  }
}

export function CopyButton({ value }: { value: string }) {
  const [copied, setCopied] = useState(false)

  async function copy() {
    if (!(await copyText(value))) return
    setCopied(true)
    window.setTimeout(() => setCopied(false), 1500)
  }

  return (
    <button
      type="button"
      className="icon-btn icon-btn-sm"
      onClick={copy}
      aria-label={`Copy ${value}`}
      title={copied ? 'Copied' : 'Copy'}
    >
      {copied ? <Check size={14} aria-hidden /> : <Copy size={14} aria-hidden />}
    </button>
  )
}

interface AvatarProps {
  name: string
  size?: 'sm' | 'md' | 'lg' | 'xl'
  square?: boolean
}

export function Avatar({ name, size = 'md', square = false }: AvatarProps) {
  return (
    <span
      className={`avatar avatar-${size}${square ? ' avatar-square' : ''}`}
      style={{ '--hue': hue(name) } as CSSProperties}
      aria-hidden
    >
      {initials(name)}
    </span>
  )
}

export const STATUS_META: Record<JobStatus, { icon: LucideIcon; text: string }> = {
  QUEUED: { icon: Clock, text: 'Waiting for a worker' },
  RUNNING: { icon: LoaderCircle, text: 'A worker is enriching it' },
  DONE: { icon: CircleCheck, text: 'Enriched by the model' },
  FAILED: { icon: CircleX, text: 'Ran out of attempts' },
}

export function StatusPill({ status }: { status: JobStatus }) {
  const Icon = STATUS_META[status].icon
  return (
    <span className={`pill pill-${status.toLowerCase()}`}>
      <Icon size={13} className={status === 'RUNNING' ? 'spin' : undefined} aria-hidden />
      {status}
    </span>
  )
}

export const INTENT_META: Record<Intent, { icon: LucideIcon; hint: string }> = {
  BALANCE_INQUIRY: { icon: Wallet, hint: 'Balances and available funds' },
  DISPUTE_INITIATION: { icon: ShieldAlert, hint: 'A charge the customer wants to contest' },
  FEE_INQUIRY: { icon: Receipt, hint: 'Fees and charges' },
  GENERAL_FAQ: { icon: CircleQuestionMark, hint: 'Anything else about the bank' },
  ESCALATE_HUMAN: { icon: Headset, hint: 'Hand the customer to a person' },
}

export function IntentBadge({ intent }: { intent: Intent }) {
  const Icon = INTENT_META[intent].icon
  return (
    <span className={`badge intent-${intent.toLowerCase()}`}>
      <Icon size={13} aria-hidden />
      {intent}
    </span>
  )
}

const RISK_ICONS: Record<RiskLevel, LucideIcon> = {
  LOW: ShieldCheck,
  MEDIUM: ShieldAlert,
  HIGH: TriangleAlert,
}

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  const Icon = RISK_ICONS[risk]
  return (
    <span className={`badge risk-${risk.toLowerCase()}`}>
      <Icon size={13} aria-hidden />
      {label(risk)} risk
    </span>
  )
}

interface EmptyProps {
  icon?: LucideIcon
  title?: string
  children?: ReactNode
  action?: ReactNode
}

export function Empty({ icon: Icon = Inbox, title, children, action }: EmptyProps) {
  return (
    <div className="empty">
      <span className="empty-icon">
        <Icon size={22} aria-hidden />
      </span>
      {title && <p className="empty-title">{title}</p>}
      {children && <p className="empty-text">{children}</p>}
      {action}
    </div>
  )
}

export function ErrorText({ error }: { error: string | null }) {
  if (!error) return null
  return (
    <p className="error" role="alert">
      <CircleAlert size={15} aria-hidden />
      {error}
    </p>
  )
}

export function Callout({ icon: Icon = Info, children }: { icon?: LucideIcon; children: ReactNode }) {
  return (
    <div className="callout">
      <Icon size={17} aria-hidden />
      <div>{children}</div>
    </div>
  )
}

export type Tone = 'accent' | 'good' | 'warn' | 'bad' | 'violet' | 'orange' | 'info'

interface StatProps {
  icon: LucideIcon
  tone: Tone
  label: string
  value: ReactNode
  hint?: ReactNode
}

export function StatTile({ icon: Icon, tone, label: title, value, hint }: StatProps) {
  return (
    <div className={`stat tone-${tone}`}>
      <span className="stat-icon">
        <Icon size={19} aria-hidden />
      </span>
      <div className="stat-body">
        <span className="stat-label">{title}</span>
        <span className="stat-value">{value}</span>
        {hint && <span className="stat-hint">{hint}</span>}
      </div>
    </div>
  )
}

interface SegmentedProps<T extends string> {
  name: string
  options: { value: T; label: string; count?: number }[]
  value: T
  onChange: (value: T) => void
}

export function Segmented<T extends string>({ name, options, value, onChange }: SegmentedProps<T>) {
  return (
    <div className="segmented" role="group" aria-label={name}>
      {options.map((option) => (
        <button
          key={option.value}
          type="button"
          className={option.value === value ? 'seg on' : 'seg'}
          aria-pressed={option.value === value}
          onClick={() => onChange(option.value)}
        >
          {option.label}
          {option.count !== undefined && <span className="seg-count">{option.count}</span>}
        </button>
      ))}
    </div>
  )
}

interface ModalProps {
  title: ReactNode
  onClose: () => void
  children: ReactNode
  actions?: ReactNode
}

/** A native <dialog>, so focus trapping and Escape come for free. Mount it to open it. */
export function Modal({ title, onClose, children, actions }: ModalProps) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const dialog = ref.current
    if (dialog && !dialog.open) dialog.showModal()
  }, [])

  return (
    <dialog
      ref={ref}
      className="modal"
      onClose={onClose}
      onClick={(e) => {
        if (e.target === e.currentTarget) ref.current?.close()
      }}
    >
      <div className="modal-card">
        <header className="modal-head">
          <h2>{title}</h2>
          <button
            type="button"
            className="icon-btn"
            aria-label="Close"
            onClick={() => ref.current?.close()}
          >
            <X size={18} aria-hidden />
          </button>
        </header>
        <div className="modal-body">{children}</div>
        {actions && <footer className="modal-foot">{actions}</footer>}
      </div>
    </dialog>
  )
}

const JSON_TOKEN = /("(?:\\.|[^"\\])*")(\s*:)?|\b(true|false|null)\b|(-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)/g

/** Pretty JSON with keys, strings, numbers and literals coloured. */
export function Json({ value }: { value: unknown }) {
  if (value === undefined) return <p className="json-none">No body</p>
  const text = typeof value === 'string' ? value : JSON.stringify(value, null, 2)
  const parts: ReactNode[] = []
  let last = 0
  for (const match of text.matchAll(JSON_TOKEN)) {
    const [whole, str, colon, literal, num] = match
    const index = match.index
    if (index > last) parts.push(text.slice(last, index))
    if (str) {
      parts.push(
        <span key={index} className={colon ? 'j-key' : 'j-str'}>
          {str}
        </span>,
      )
      if (colon) parts.push(colon)
    } else if (literal) {
      parts.push(
        <span key={index} className="j-lit">
          {literal}
        </span>,
      )
    } else if (num) {
      parts.push(
        <span key={index} className="j-num">
          {num}
        </span>,
      )
    }
    last = index + whole.length
  }
  parts.push(text.slice(last))
  return <pre className="json">{parts}</pre>
}
