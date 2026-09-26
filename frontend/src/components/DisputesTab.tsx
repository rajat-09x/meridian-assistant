import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { label, money, secondsBetween, shortId, when } from '../format'
import { usePolling } from '../hooks'
import type { Customer, DisputeJob, JobStatus, Transaction } from '../types'
import { Button, Empty, RiskBadge, StatusPill } from './ui'
import './DisputesTab.css'

const FILTERS: (JobStatus | 'ALL')[] = ['ALL', 'QUEUED', 'RUNNING', 'DONE', 'FAILED']
const REASONS = [
  "I didn't make this purchase",
  'I was charged twice for the same order',
  'The package never arrived',
]

interface Props {
  customer: Customer | null
  active: boolean
  preselect: string | null
  onPreselectUsed: () => void
}

interface Notice {
  tone: 'ok' | 'info' | 'error'
  text: string
}

export function DisputesTab({ customer, ...rest }: Props) {
  if (!customer) {
    return (
      <section className="card">
        <Empty>Pick a customer first. Disputes are filed against their card payments.</Empty>
      </section>
    )
  }
  return <Disputes key={customer.customer_id} customer={customer} {...rest} />
}

function Disputes({ customer, active, preselect, onPreselectUsed }: Props & { customer: Customer }) {
  const customerId = customer.customer_id
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [jobs, setJobs] = useState<DisputeJob[]>([])
  const [filter, setFilter] = useState<JobStatus | 'ALL'>('ALL')
  const [transactionId, setTransactionId] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState<Notice | null>(null)
  const [inspected, setInspected] = useState<DisputeJob | null>(null)

  const loadJobs = useCallback(() => {
    api.disputes(customerId).then(
      ({ data }) => setJobs(data),
      () => {},
    )
  }, [customerId])

  // Payments may have been added on the Customers tab, so reload whenever this tab is shown.
  useEffect(() => {
    if (!active) return
    api.transactions(customerId).then(
      ({ data }) => {
        setTransactions(data)
        setTransactionId((current) => current || data[0]?.transaction_id || '')
      },
      () => {},
    )
  }, [active, customerId])

  useEffect(() => {
    if (!preselect) return
    setTransactionId(preselect)
    onPreselectUsed()
  }, [preselect, onPreselectUsed])

  const inFlight = jobs.some((j) => j.status === 'QUEUED' || j.status === 'RUNNING')
  usePolling(loadJobs, inFlight ? 1000 : 4000, active)

  const selected = transactions.find((t) => t.transaction_id === transactionId)
  const merchants = useMemo(
    () => new Map(transactions.map((t) => [t.transaction_id, t.merchant])),
    [transactions],
  )
  const visible = filter === 'ALL' ? jobs : jobs.filter((j) => j.status === filter)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!selected) return
    setBusy(true)
    setNotice(null)
    try {
      const { data, status } = await api.submitDispute({
        customer_id: customerId,
        transaction_id: selected.transaction_id,
        amount: selected.amount,
        dispute_reason: reason,
      })
      setNotice(
        status === 202
          ? { tone: 'ok', text: `202 Accepted. Job ${shortId(data.job_id)} is queued for the workers.` }
          : {
              tone: 'info',
              text: `200 OK. This payment already has a dispute, so job ${shortId(data.job_id)} came back and nothing was queued again.`,
            },
      )
      setReason('')
      loadJobs()
    } catch (err) {
      setNotice({ tone: 'error', text: errorText(err) })
    } finally {
      setBusy(false)
    }
  }

  async function retry(jobId: string) {
    try {
      await api.retryDispute(jobId)
      setNotice({ tone: 'ok', text: `202 Accepted. Job ${shortId(jobId)} is queued again with fresh attempts.` })
      loadJobs()
    } catch (err) {
      setNotice({ tone: 'error', text: errorText(err) })
    }
  }

  async function inspect(jobId: string) {
    try {
      setInspected((await api.dispute(jobId)).data)
    } catch (err) {
      setNotice({ tone: 'error', text: errorText(err) })
    }
  }

  return (
    <div className="stack">
      <section className="card">
        <h2>File a dispute</h2>
        {transactions.length === 0 ? (
          <Empty>{customer.name} has no card payments yet. Post one on the Customers tab first.</Empty>
        ) : (
          <form className="dispute-form" onSubmit={submit}>
            <label className="field">
              <span>Card payment</span>
              <select
                id="dispute-transaction"
                value={transactionId}
                onChange={(e) => setTransactionId(e.target.value)}
              >
                {transactions.map((t) => (
                  <option key={t.transaction_id} value={t.transaction_id}>
                    {t.merchant} · {money(t.amount)} · {when(t.created_at)}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>What went wrong?</span>
              <textarea
                id="dispute-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                minLength={3}
                maxLength={1000}
                placeholder="Describe the problem in the customer's words"
                required
              />
            </label>
            <div className="chips" aria-label="Example reasons">
              {REASONS.map((r) => (
                <button key={r} type="button" className="chip" onClick={() => setReason(r)}>
                  {r}
                </button>
              ))}
            </div>
            <div className="form-foot">
              <span className="muted small">
                Sends <code>POST /disputes</code> for <span className="mono">{transactionId}</span>{' '}
                with its amount. Send the same payment twice to see idempotency.
              </span>
              <Button type="submit" busy={busy} disabled={!selected}>
                Submit dispute
              </Button>
            </div>
          </form>
        )}
        {notice && (
          <p className={`notice notice-${notice.tone}`} role="status">
            {notice.text}
          </p>
        )}
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Disputes for {customer.name}</h2>
          <div className="chips" role="group" aria-label="Filter by status">
            {FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                className={filter === f ? 'chip chip-on' : 'chip'}
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
              >
                {f === 'ALL' ? 'All' : f}
              </button>
            ))}
          </div>
        </div>
        <p className="muted small">
          The mock model fails about 20% of calls on purpose, so some jobs need a second or third
          attempt. Start the API with <code>MOCK_FAILURE_RATE=0.8</code> to see jobs fail and try
          the Retry button.
        </p>
        {visible.length === 0 ? (
          <Empty>{jobs.length === 0 ? 'No disputes yet.' : 'No disputes with this status.'}</Empty>
        ) : (
          <ul className="jobs">
            {visible.map((job) => (
              <JobRow
                key={job.job_id}
                job={job}
                merchant={merchants.get(job.transaction_id)}
                onRetry={retry}
                onInspect={inspect}
              />
            ))}
          </ul>
        )}
      </section>

      {inspected && (
        <section className="card">
          <div className="card-head">
            <h2>
              <code>GET /disputes/{shortId(inspected.job_id)}…</code>
            </h2>
            <Button variant="secondary" size="sm" onClick={() => setInspected(null)}>
              Close
            </Button>
          </div>
          <pre className="json">{JSON.stringify(inspected, null, 2)}</pre>
        </section>
      )}
    </div>
  )
}

interface RowProps {
  job: DisputeJob
  merchant?: string
  onRetry: (jobId: string) => void
  onInspect: (jobId: string) => void
}

function JobRow({ job, merchant, onRetry, onInspect }: RowProps) {
  const took = secondsBetween(job.started_at, job.finished_at)
  return (
    <li className="job">
      <div className="job-main">
        <div className="job-title">
          <StatusPill status={job.status} />
          <span className="list-title">{merchant ?? job.transaction_id}</span>
          <span className="amount">{money(job.amount)}</span>
        </div>
        <p className="mono muted small">
          {job.transaction_id} · job {shortId(job.job_id)} · attempts {job.attempts}
          {took !== null && ` · ${took.toFixed(2)}s`}
        </p>
        {job.enrichment ? (
          <div className="enrichment">
            <RiskBadge risk={job.enrichment.risk_level} />
            <span className="badge">{label(job.enrichment.dispute_category)}</span>
            <span>{job.enrichment.summary}</span>
          </div>
        ) : (
          <p className="muted small">“{job.dispute_reason}”</p>
        )}
        {job.last_error && <p className="small warn-text">Last error: {job.last_error}</p>}
      </div>
      <div className="job-actions">
        {job.status === 'FAILED' && (
          <Button size="sm" onClick={() => onRetry(job.job_id)}>
            Retry
          </Button>
        )}
        <Button variant="secondary" size="sm" onClick={() => onInspect(job.job_id)}>
          JSON
        </Button>
      </div>
    </li>
  )
}
