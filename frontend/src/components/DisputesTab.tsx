import { Fragment, useCallback, useEffect, useMemo, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { money, secondsBetween, shortId, when } from '../format'
import { usePolling } from '../hooks'
import type { Customer, DisputeJob, JobStatus, Transaction } from '../types'
import { Button, Empty, ErrorText, StatusPill } from './ui'
import './DisputesTab.css'

type Filter = JobStatus | 'ALL'

const FILTERS: Filter[] = ['ALL', 'QUEUED', 'RUNNING', 'DONE', 'FAILED']

interface Props {
  customer: Customer | null
  active: boolean
  preselect: string | null
  onPreselectUsed: () => void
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
  const [filter, setFilter] = useState<Filter>('ALL')
  const [transactionId, setTransactionId] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [retrying, setRetrying] = useState<string | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [opened, setOpened] = useState<DisputeJob | null>(null)

  // FAILED and the other filters use the API's own ?status= filter.
  const loadJobs = useCallback(() => {
    api.disputes(customerId, filter === 'ALL' ? undefined : filter).then(
      ({ data }) => setJobs(data),
      () => {},
    )
  }, [customerId, filter])

  useEffect(() => {
    loadJobs()
  }, [loadJobs])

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
  usePolling(loadJobs, inFlight ? 1000 : 3000, active)

  const selected = transactions.find((t) => t.transaction_id === transactionId)
  const merchants = useMemo(
    () => new Map(transactions.map((t) => [t.transaction_id, t.merchant])),
    [transactions],
  )

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!selected) return
    setBusy(true)
    setNotice(null)
    setError(null)
    try {
      const { data, status } = await api.submitDispute({
        customer_id: customerId,
        transaction_id: selected.transaction_id,
        amount: selected.amount,
        dispute_reason: reason,
      })
      setNotice(
        status === 202
          ? `202 Accepted. Job ${data.job_id} is ${data.status}.`
          : `200 OK. This payment already has job ${data.job_id}, so the API returned it instead of queuing another.`,
      )
      setReason('')
      loadJobs()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  async function retry(jobId: string) {
    setRetrying(jobId)
    setNotice(null)
    setError(null)
    try {
      await api.retryDispute(jobId)
      setNotice(`202 Accepted. Job ${jobId} is QUEUED again with fresh attempts.`)
      loadJobs()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setRetrying(null)
    }
  }

  async function toggleJson(jobId: string) {
    if (opened?.job_id === jobId) {
      setOpened(null)
      return
    }
    try {
      setOpened((await api.dispute(jobId)).data)
    } catch (err) {
      setError(errorText(err))
    }
  }

  return (
    <div className="disputes">
      <section className="card">
        <h2>File a dispute</h2>
        {transactions.length === 0 ? (
          <Empty>{customer.name} has no card payments yet. Post one on the Customers tab.</Empty>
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
                    {t.merchant} · {money(t.amount)} · {t.transaction_id}
                  </option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Reason</span>
              <textarea
                id="dispute-reason"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
                rows={3}
                minLength={3}
                maxLength={1000}
                placeholder="I didn't make this purchase"
                required
              />
            </label>
            <Button type="submit" busy={busy} disabled={!selected}>
              Submit dispute
            </Button>
          </form>
        )}
        {notice && (
          <p className="notice" role="status">
            {notice}
          </p>
        )}
        <ErrorText error={error} />
      </section>

      <section className="card">
        <div className="card-head">
          <h2>Disputes for {customer.name}</h2>
          <div className="filters" role="group" aria-label="Filter by status">
            {FILTERS.map((f) => (
              <button
                key={f}
                type="button"
                className={filter === f ? 'filter on' : 'filter'}
                aria-pressed={filter === f}
                onClick={() => setFilter(f)}
              >
                {f === 'ALL' ? 'All' : f}
              </button>
            ))}
          </div>
        </div>
        {jobs.length === 0 ? (
          <Empty>
            {filter === 'ALL' ? 'No disputes yet.' : `No ${filter} disputes for ${customer.name}.`}
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table jobs">
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Payment</th>
                  <th className="num">Amount</th>
                  <th className="num">Attempts</th>
                  <th>Result</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {jobs.map((job) => (
                  <Fragment key={job.job_id}>
                    <tr>
                      <td>
                        <StatusPill status={job.status} />
                      </td>
                      <td>
                        {merchants.get(job.transaction_id) ?? job.transaction_id}
                        <div className="mono muted small">
                          job {shortId(job.job_id)} · {when(job.created_at)}
                        </div>
                      </td>
                      <td className="num">{money(job.amount)}</td>
                      <td className="num">{job.attempts}</td>
                      <td>
                        <Result job={job} />
                      </td>
                      <td className="actions">
                        {job.status === 'FAILED' && (
                          <Button small busy={retrying === job.job_id} onClick={() => void retry(job.job_id)}>
                            Retry
                          </Button>
                        )}
                        <Button variant="secondary" small onClick={() => void toggleJson(job.job_id)}>
                          {opened?.job_id === job.job_id ? 'Hide' : 'JSON'}
                        </Button>
                      </td>
                    </tr>
                    {opened?.job_id === job.job_id && (
                      <tr className="json-row">
                        <td colSpan={6}>
                          <p className="muted small mono">GET /disputes/{job.job_id}</p>
                          <pre className="json">{JSON.stringify(opened, null, 2)}</pre>
                        </td>
                      </tr>
                    )}
                  </Fragment>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function Result({ job }: { job: DisputeJob }) {
  const took = secondsBetween(job.started_at, job.finished_at)
  if (job.enrichment) {
    return (
      <div className="result">
        <p className="mono small">
          risk_level {job.enrichment.risk_level} · dispute_category{' '}
          {job.enrichment.dispute_category}
        </p>
        <p>{job.enrichment.summary}</p>
        {took !== null && <p className="muted small">Enriched in {took.toFixed(2)}s</p>}
      </div>
    )
  }
  return (
    <div className="result">
      <p className="muted">“{job.dispute_reason}”</p>
      {job.last_error && <p className="small">last_error: {job.last_error}</p>}
    </div>
  )
}
