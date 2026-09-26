import {
  Activity,
  ArrowRight,
  Cpu,
  Gauge,
  Inbox,
  Layers,
  Send,
  Timer,
  type LucideIcon,
} from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { api, errorText } from '../api'
import { usePolling } from '../hooks'
import type { JobStatus, Stats } from '../types'
import { Empty, ErrorText, STATUS_META, StatTile, StatusPill, type Tone } from './ui'
import './StatsTab.css'

const STATUSES: JobStatus[] = ['QUEUED', 'RUNNING', 'DONE', 'FAILED']

export function StatsTab({ active }: { active: boolean }) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [hover, setHover] = useState<JobStatus | null>(null)

  usePolling(
    () => {
      api.stats().then(
        ({ data }) => {
          setStats(data)
          setError(null)
        },
        (err: unknown) => setError(errorText(err)),
      )
    },
    1500,
    active,
  )

  if (!stats) {
    return (
      <section className="card">
        {error ? (
          <ErrorText error={error} />
        ) : (
          <Empty icon={Activity} title="Loading stats">
            Asking <code>GET /stats</code> for the numbers.
          </Empty>
        )}
      </section>
    )
  }

  const counts = stats.jobs_by_status
  const total = STATUSES.reduce((sum, s) => sum + counts[s], 0)
  const finished = counts.DONE + counts.FAILED
  const avg = stats.avg_processing_seconds
  const share = (s: JobStatus) => (total ? Math.round((counts[s] / total) * 100) : 0)

  return (
    <div className="stack">
      <p className="live-row">
        <span className="live-dot" />
        Live · <code>GET /stats</code> every 1.5 seconds, across all customers
        {error && <span className="live-error">Last refresh failed: {error}</span>}
      </p>

      <div className="stats-row">
        <StatTile
          icon={Inbox}
          tone="violet"
          label="Queue depth"
          value={stats.queue_depth}
          hint="ids waiting for a worker"
        />
        <StatTile
          icon={Cpu}
          tone="accent"
          label="Running"
          value={counts.RUNNING}
          hint="being enriched right now"
        />
        <StatTile
          icon={Timer}
          tone="info"
          label="Average processing"
          value={avg === null ? '–' : `${avg.toFixed(2)}s`}
          hint="first pickup to DONE"
        />
        <StatTile
          icon={Gauge}
          tone="good"
          label="Success rate"
          value={finished ? `${Math.round((counts.DONE / finished) * 100)}%` : '–'}
          hint={`${counts.DONE} of ${finished} finished jobs`}
        />
      </div>

      <section className="card">
        <div>
          <h2>How a dispute moves</h2>
          <p className="card-sub">Live counts at each step. Failed jobs go back to the queue on retry.</p>
        </div>
        <div className="flow">
          <Stage
            icon={Send}
            tone="accent"
            title="POST /disputes"
            text="Answers 202 with a job id"
            count={total}
            note={<span className="flow-note">jobs filed</span>}
          />
          <FlowArrow />
          <Stage
            icon={Layers}
            tone="violet"
            title="Queue"
            text="asyncio.Queue of job ids"
            count={counts.QUEUED}
            note={<StatusPill status="QUEUED" />}
            busy={counts.QUEUED > 0}
          />
          <FlowArrow />
          <Stage
            icon={Cpu}
            tone="info"
            title="Worker pool"
            text="LLM enrichment, 3 tries with backoff"
            count={counts.RUNNING}
            note={<StatusPill status="RUNNING" />}
            busy={counts.RUNNING > 0}
          />
          <FlowArrow />
          <div className="flow-outcomes">
            <Outcome status="DONE" count={counts.DONE} text="Risk, category and summary saved" />
            <Outcome status="FAILED" count={counts.FAILED} text="POST /disputes/{id}/retry" />
          </div>
        </div>
      </section>

      <section className="card">
        <div>
          <h2>Jobs by status</h2>
          <p className="card-sub">
            {total} {total === 1 ? 'job' : 'jobs'} in SQLite. Hover a segment for its share.
          </p>
        </div>
        <div className="status-bar" role="group" aria-label="Share of jobs in each status">
          {total === 0 ? (
            <span className="bar-empty">No jobs yet</span>
          ) : (
            STATUSES.filter((s) => counts[s] > 0).map((s) => (
              <span
                key={s}
                role="img"
                tabIndex={0}
                aria-label={`${s}: ${counts[s]} jobs, ${share(s)}%`}
                className={`bar bar-${s.toLowerCase()}${hover && hover !== s ? ' dim' : ''}`}
                style={{ flexGrow: counts[s] }}
                onPointerEnter={() => setHover(s)}
                onPointerLeave={() => setHover(null)}
                onFocus={() => setHover(s)}
                onBlur={() => setHover(null)}
              >
                {hover === s && (
                  <span className="bar-tip">
                    <strong>
                      {counts[s]} {counts[s] === 1 ? 'job' : 'jobs'}
                    </strong>
                    <span>
                      {s} · {share(s)}%
                    </span>
                  </span>
                )}
              </span>
            ))
          )}
        </div>
        <ul className="legend">
          {STATUSES.map((s) => {
            const Icon = STATUS_META[s].icon
            return (
              <li key={s} className={hover && hover !== s ? 'dim' : undefined}>
                <span className={`swatch bar-${s.toLowerCase()}`} />
                <Icon size={15} className="legend-icon" aria-hidden />
                <span className="legend-name">{s}</span>
                <span className="legend-value">{counts[s]}</span>
                <span className="legend-share">{share(s)}%</span>
              </li>
            )
          })}
        </ul>
      </section>
    </div>
  )
}

interface StageProps {
  icon: LucideIcon
  tone: Tone
  title: string
  text: string
  count: number
  note: ReactNode
  busy?: boolean
}

function Stage({ icon: Icon, tone, title, text, count, note, busy = false }: StageProps) {
  return (
    <div className={`flow-stage tone-${tone}${busy ? ' busy' : ''}`}>
      <span className="flow-icon">
        <Icon size={18} aria-hidden />
      </span>
      <strong className="flow-title">{title}</strong>
      <span className="flow-text">{text}</span>
      <span className="flow-count">
        {count}
        {note}
      </span>
    </div>
  )
}

function FlowArrow() {
  return (
    <span className="flow-arrow" aria-hidden>
      <ArrowRight size={18} />
    </span>
  )
}

function Outcome({ status, count, text }: { status: JobStatus; count: number; text: string }) {
  const Icon = STATUS_META[status].icon
  return (
    <div className={`flow-outcome outcome-${status.toLowerCase()}`}>
      <Icon size={18} aria-hidden />
      <div>
        <strong>{status}</strong>
        <span>{text}</span>
      </div>
      <span className="outcome-count">{count}</span>
    </div>
  )
}
