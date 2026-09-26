import {
  Braces,
  CircleAlert,
  CircleCheck,
  CircleX,
  Copy,
  Hourglass,
  Lightbulb,
  Receipt,
  RotateCw,
  Send,
  ShieldAlert,
  Users,
} from 'lucide-react'
import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { firstName, label, money, secondsBetween, shortId, when } from '../format'
import { usePolling } from '../hooks'
import { notify } from '../toast'
import type { Customer, DisputeJob, JobStatus, Transaction } from '../types'
import {
  Avatar,
  Button,
  Callout,
  copyText,
  Empty,
  Json,
  Modal,
  RiskBadge,
  STATUS_META,
  Segmented,
  StatTile,
  StatusPill,
} from './ui'
import './DisputesTab.css'

type Filter = JobStatus | 'ALL'

const FILTERS: Filter[] = ['ALL', 'QUEUED', 'RUNNING', 'DONE', 'FAILED']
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
  onSetup: () => void
}

export function DisputesTab({ customer, onSetup, ...rest }: Props) {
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
          Disputes are filed against a customer's card payments, so create one first.
        </Empty>
      </section>
    )
  }
  return <Disputes key={customer.customer_id} customer={customer} onSetup={onSetup} {...rest} />
}

function Disputes({
  customer,
  active,
  preselect,
  onPreselectUsed,
  onSetup,
}: Props & { customer: Customer }) {
  const customerId = customer.customer_id
  const [transactions, setTransactions] = useState<Transaction[]>([])
  const [jobs, setJobs] = useState<DisputeJob[]>([])
  const [filter, setFilter] = useState<Filter>('ALL')
  const [transactionId, setTransactionId] = useState('')
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)
  const [retrying, setRetrying] = useState<string | null>(null)
  const [highlight, setHighlight] = useState<string | null>(null)
  const [inspected, setInspected] = useState<DisputeJob | null>(null)
  const scrolledTo = useRef<string | null>(null)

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
    requestAnimationFrame(() => {
      document.querySelector('.pay-option.on')?.scrollIntoView({ block: 'nearest' })
      document.getElementById('dispute-reason')?.focus()
    })
  }, [preselect, onPreselectUsed])

  // Briefly outline the job the API just returned, so a 200 replay points at the existing one.
  useEffect(() => {
    if (!highlight) return
    const id = window.setTimeout(() => setHighlight(null), 2600)
    return () => window.clearTimeout(id)
  }, [highlight])

  // The row may only appear after the next poll, so scroll once it exists.
  useEffect(() => {
    if (!highlight || scrolledTo.current === highlight) return
    const row = document.getElementById(`job-${highlight}`)
    if (!row) return
    scrolledTo.current = highlight
    row.scrollIntoView({ block: 'nearest', behavior: 'smooth' })
  }, [highlight, jobs])

  function point(jobId: string) {
    scrolledTo.current = null
    setHighlight(jobId)
  }

  const inFlight = jobs.some((j) => j.status === 'QUEUED' || j.status === 'RUNNING')
  usePolling(loadJobs, inFlight ? 1000 : 4000, active)

  const selected = transactions.find((t) => t.transaction_id === transactionId)
  const merchants = useMemo(
    () => new Map(transactions.map((t) => [t.transaction_id, t.merchant])),
    [transactions],
  )
  const disputed = new Set(jobs.map((j) => j.transaction_id))
  const count = (status: JobStatus) => jobs.filter((j) => j.status === status).length
  const visible = filter === 'ALL' ? jobs : jobs.filter((j) => j.status === filter)

  async function submit(e: FormEvent) {
    e.preventDefault()
    if (!selected) return
    setBusy(true)
    try {
      const { data, status } = await api.submitDispute({
        customer_id: customerId,
        transaction_id: selected.transaction_id,
        amount: selected.amount,
        dispute_reason: reason,
      })
      if (status === 202) {
        notify('success', '202 Accepted', `Job ${shortId(data.job_id)} is queued for the workers.`)
      } else {
        notify(
          'info',
          '200 OK, nothing new queued',
          `This payment already has job ${shortId(data.job_id)}, so the API returned it again.`,
        )
      }
      setReason('')
      setFilter('ALL')
      point(data.job_id)
      loadJobs()
    } catch (err) {
      notify('error', 'Dispute not accepted', errorText(err))
    } finally {
      setBusy(false)
    }
  }

  async function retry(jobId: string) {
    setRetrying(jobId)
    try {
      await api.retryDispute(jobId)
      notify('success', '202 Accepted', `Job ${shortId(jobId)} is queued again with fresh attempts.`)
      point(jobId)
      loadJobs()
    } catch (err) {
      notify('error', 'Retry failed', errorText(err))
    } finally {
      setRetrying(null)
    }
  }

  async function inspect(jobId: string) {
    try {
      setInspected((await api.dispute(jobId)).data)
    } catch (err) {
      notify('error', 'Could not load the job', errorText(err))
    }
  }

  async function copyJob(job: DisputeJob) {
    if (await copyText(JSON.stringify(job, null, 2))) {
      notify('success', 'Copied', 'The job JSON is on your clipboard.')
    }
  }

  return (
    <div className="stack">
      <div className="stats-row">
        <StatTile
          icon={ShieldAlert}
          tone="accent"
          label="Disputes"
          value={jobs.length}
          hint={`filed for ${firstName(customer.name)}`}
        />
        <StatTile
          icon={Hourglass}
          tone="info"
          label="In progress"
          value={count('QUEUED') + count('RUNNING')}
          hint="queued or running"
        />
        <StatTile
          icon={CircleCheck}
          tone="good"
          label="Enriched"
          value={count('DONE')}
          hint="risk, category and summary"
        />
        <StatTile
          icon={CircleX}
          tone="bad"
          label="Failed"
          value={count('FAILED')}
          hint="out of attempts, can retry"
        />
      </div>

      <div className="disputes-grid">
        <section className="card file-card">
          <div>
            <h2>File a dispute</h2>
            <p className="card-sub">
              <code>POST /disputes</code> answers 202 with a job id straight away.
            </p>
          </div>
          {transactions.length === 0 ? (
            <Empty
              icon={Receipt}
              title="No card payments yet"
              action={
                <Button variant="secondary" icon={Users} onClick={onSetup}>
                  Post a payment
                </Button>
              }
            >
              {customer.name} needs a card payment before anything can be disputed.
            </Empty>
          ) : (
            <form className="dispute-form" onSubmit={submit}>
              <fieldset className="pay-field">
                <legend>Card payment</legend>
                <div className="pay-options">
                  {transactions.map((t) => (
                    <label
                      key={t.transaction_id}
                      className={t.transaction_id === transactionId ? 'pay-option on' : 'pay-option'}
                    >
                      <input
                        type="radio"
                        name="dispute-transaction"
                        value={t.transaction_id}
                        checked={t.transaction_id === transactionId}
                        onChange={() => setTransactionId(t.transaction_id)}
                      />
                      <Avatar name={t.merchant} size="sm" square />
                      <span className="pay-text">
                        <strong>{t.merchant}</strong>
                        <small className="mono">
                          {t.transaction_id} · {when(t.created_at)}
                        </small>
                      </span>
                      {disputed.has(t.transaction_id) && <span className="pay-flag">disputed</span>}
                      <span className="pay-amount">{money(t.amount)}</span>
                    </label>
                  ))}
                </div>
              </fieldset>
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
                  <button
                    key={r}
                    type="button"
                    className={reason === r ? 'chip chip-on' : 'chip'}
                    onClick={() => setReason(r)}
                  >
                    {r}
                  </button>
                ))}
              </div>
              <div className="form-foot">
                <p>
                  {selected && disputed.has(selected.transaction_id)
                    ? 'This payment already has a dispute. Sending it again returns the same job with a 200.'
                    : 'Sends the payment id and amount. Send the same payment twice to see idempotency.'}
                </p>
                <Button type="submit" busy={busy} disabled={!selected} icon={Send}>
                  Submit dispute
                </Button>
              </div>
            </form>
          )}
        </section>

        <section className="card">
          <div className="card-head">
            <div>
              <h2>Disputes for {customer.name}</h2>
              <p className="card-sub">
                Refreshes every second while a job is queued or running.
              </p>
            </div>
          </div>
          <Segmented
            name="Filter by status"
            options={FILTERS.map((f) => ({
              value: f,
              label: f === 'ALL' ? 'All' : label(f),
              count: f === 'ALL' ? jobs.length : count(f),
            }))}
            value={filter}
            onChange={setFilter}
          />
          <Callout icon={Lightbulb}>
            The mock model fails about 20% of calls on purpose, so some jobs need a second or
            third attempt. Start the API with <code>MOCK_FAILURE_RATE=0.8</code> to see jobs fail
            and try Retry.
          </Callout>
          {visible.length === 0 ? (
            <Empty icon={ShieldAlert} title={jobs.length === 0 ? 'No disputes yet' : 'Nothing here'}>
              {jobs.length === 0
                ? 'File one and watch it move from QUEUED to DONE.'
                : 'No disputes with this status. Pick another filter.'}
            </Empty>
          ) : (
            <ul className="jobs">
              {visible.map((job) => (
                <JobRow
                  key={job.job_id}
                  job={job}
                  merchant={merchants.get(job.transaction_id)}
                  highlight={highlight === job.job_id}
                  retrying={retrying === job.job_id}
                  onRetry={retry}
                  onInspect={inspect}
                />
              ))}
            </ul>
          )}
        </section>
      </div>

      {inspected && (
        <Modal
          title={<span className="mono">GET /disputes/{inspected.job_id}</span>}
          onClose={() => setInspected(null)}
          actions={
            <Button variant="secondary" icon={Copy} onClick={() => void copyJob(inspected)}>
              Copy JSON
            </Button>
          }
        >
          <Json value={inspected} />
        </Modal>
      )}
    </div>
  )
}

interface RowProps {
  job: DisputeJob
  merchant?: string
  highlight: boolean
  retrying: boolean
  onRetry: (jobId: string) => void
  onInspect: (jobId: string) => void
}

function JobRow({ job, merchant, highlight, retrying, onRetry, onInspect }: RowProps) {
  const took = secondsBetween(job.started_at, job.finished_at)
  const Icon = STATUS_META[job.status].icon
  const status = job.status.toLowerCase()
  return (
    <li id={`job-${job.job_id}`} className={`job job-${status}${highlight ? ' flash' : ''}`}>
      <span className="job-icon" title={STATUS_META[job.status].text}>
        <Icon size={19} className={job.status === 'RUNNING' ? 'spin' : undefined} aria-hidden />
      </span>
      <div className="job-main">
        <div className="job-title">
          <strong>{merchant ?? job.transaction_id}</strong>
          <span className="amount">{money(job.amount)}</span>
          <StatusPill status={job.status} />
          <div className="job-actions">
            {job.status === 'FAILED' && (
              <Button size="sm" icon={RotateCw} busy={retrying} onClick={() => onRetry(job.job_id)}>
                Retry
              </Button>
            )}
            <Button
              variant="secondary"
              size="sm"
              icon={Braces}
              onClick={() => onInspect(job.job_id)}
            >
              JSON
            </Button>
          </div>
        </div>
        <p className="job-meta">
          <span className="mono">{job.transaction_id}</span>
          <span>
            job <span className="mono">{shortId(job.job_id)}</span>
          </span>
          <span>
            {job.attempts} {job.attempts === 1 ? 'attempt' : 'attempts'}
          </span>
          {took !== null && (
            <span>
              {took.toFixed(2)}s {job.status === 'DONE' ? 'to enrich' : 'before giving up'}
            </span>
          )}
          <span>{when(job.created_at)}</span>
        </p>
        {job.enrichment ? (
          <div className="enrichment">
            <div className="enrichment-tags">
              <RiskBadge risk={job.enrichment.risk_level} />
              <span className="badge badge-category">{label(job.enrichment.dispute_category)}</span>
            </div>
            <p>{job.enrichment.summary}</p>
          </div>
        ) : (
          <p className="job-reason">“{job.dispute_reason}”</p>
        )}
        {job.last_error &&
          (job.status === 'DONE' ? (
            <p className="job-recovered">
              <RotateCw size={14} aria-hidden />
              Recovered after a retry. Earlier attempt: {job.last_error}
            </p>
          ) : (
            <p className="job-error">
              <CircleAlert size={14} aria-hidden />
              Last error: {job.last_error}
            </p>
          ))}
      </div>
    </li>
  )
}
