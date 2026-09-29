import { useState } from 'react'
import { api, errorText } from '../api'
import { usePolling } from '../hooks'
import type { JobStatus, Stats } from '../types'
import { Empty, ErrorText } from './ui'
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
    2000,
    active,
  )

  if (!stats) {
    return (
      <section className="card">
        {error ? <ErrorText error={error} /> : <Empty>Loading stats…</Empty>}
      </section>
    )
  }

  const counts = stats.jobs_by_status
  const total = STATUSES.reduce((sum, s) => sum + counts[s], 0)
  const avg = stats.avg_processing_seconds

  return (
    <section className="card">
      <h2>Pipeline</h2>
      <div className="figures">
        <Figure name="queue_depth" value={stats.queue_depth} />
        <Figure name="avg_processing_seconds" value={avg === null ? '–' : avg.toFixed(2)} />
        <Figure name="total jobs" value={total} />
      </div>
      <h3>jobs_by_status</h3>
      <div className="figures">
        {STATUSES.map((s) => (
          <Figure key={s} name={s} value={counts[s]} />
        ))}
      </div>
      <ErrorText error={error && `Last refresh failed: ${error}`} />
    </section>
  )
}

function Figure({ name, value }: { name: string; value: number | string }) {
  return (
    <div className="figure">
      <span>{name}</span>
      <strong>{value}</strong>
    </div>
  )
}
