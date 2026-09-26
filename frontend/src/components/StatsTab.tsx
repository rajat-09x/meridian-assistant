import { useState } from 'react'
import { api, errorText } from '../api'
import { usePolling } from '../hooks'
import type { JobStatus, Stats } from '../types'
import { Empty, ErrorText, StatusPill } from './ui'
import './StatsTab.css'

const STATUSES: JobStatus[] = ['QUEUED', 'RUNNING', 'DONE', 'FAILED']

export function StatsTab({ active }: { active: boolean }) {
  const [stats, setStats] = useState<Stats | null>(null)
  const [error, setError] = useState<string | null>(null)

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
    return <section className="card">{error ? <ErrorText error={error} /> : <Empty>Loading stats…</Empty>}</section>
  }

  const counts = stats.jobs_by_status
  const total = STATUSES.reduce((sum, s) => sum + counts[s], 0)
  const avg = stats.avg_processing_seconds

  return (
    <section className="card">
      <div className="card-head">
        <h2>Pipeline stats</h2>
        <span className="muted small">
          <code>GET /stats</code> every 1.5s, across all customers
        </span>
      </div>
      <div className="tiles">
        <div className="tile">
          <span className="tile-label">Queue depth</span>
          <span className="tile-value">{stats.queue_depth}</span>
          <span className="muted small">ids waiting for a worker</span>
        </div>
        <div className="tile">
          <span className="tile-label">Average processing</span>
          <span className="tile-value">{avg === null ? '–' : `${avg.toFixed(2)}s`}</span>
          <span className="muted small">first pickup to DONE</span>
        </div>
        <div className="tile">
          <span className="tile-label">Jobs</span>
          <span className="tile-value">{total}</span>
          <span className="muted small">all statuses</span>
        </div>
      </div>
      {total > 0 && (
        <div className="status-bar" role="img" aria-label="Share of jobs in each status">
          {STATUSES.filter((s) => counts[s] > 0).map((s) => (
            <span key={s} className={`bar bar-${s.toLowerCase()}`} style={{ flexGrow: counts[s] }} />
          ))}
        </div>
      )}
      <ul className="legend">
        {STATUSES.map((s) => (
          <li key={s}>
            <StatusPill status={s} />
            <span className="num">{counts[s]}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}
