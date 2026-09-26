import type { ReactNode } from 'react'
import { label } from '../format'
import type { Intent, JobStatus, RiskLevel } from '../types'

export function StatusPill({ status }: { status: JobStatus }) {
  return <span className={`pill pill-${status.toLowerCase()}`}>{status}</span>
}

export function IntentBadge({ intent }: { intent: Intent }) {
  return <span className={`badge intent-${intent.toLowerCase()}`}>{intent}</span>
}

export function RiskBadge({ risk }: { risk: RiskLevel }) {
  return <span className={`badge risk-${risk.toLowerCase()}`}>{label(risk)} risk</span>
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="empty">{children}</p>
}

export function ErrorText({ error }: { error: string | null }) {
  if (!error) return null
  return (
    <p className="error" role="alert">
      {error}
    </p>
  )
}
