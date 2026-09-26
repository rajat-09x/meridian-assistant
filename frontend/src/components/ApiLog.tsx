import { useState } from 'react'
import { apiLog } from '../api'
import { useApiLog } from '../hooks'
import { Empty } from './ui'

const tone = (status: number | null) =>
  status === null || status >= 500 ? 'err' : status >= 400 ? 'warn' : 'ok'

const pretty = (value: unknown) =>
  typeof value === 'string' ? value : JSON.stringify(value, null, 2)

export function ApiLog() {
  const calls = useApiLog()
  const [open, setOpen] = useState<number | null>(null)

  return (
    <aside className="card api-log" aria-label="API calls">
      <div className="card-head">
        <h2>API calls</h2>
        {calls.length > 0 && (
          <button type="button" className="ghost" onClick={() => apiLog.clear()}>
            Clear
          </button>
        )}
      </div>
      {calls.length === 0 ? (
        <Empty>Requests sent from this page show up here with their status and bodies.</Empty>
      ) : (
        <ul className="calls">
          {calls.map((call) => (
            <li key={call.id}>
              <button
                type="button"
                className="call"
                aria-expanded={open === call.id}
                onClick={() => setOpen(open === call.id ? null : call.id)}
              >
                <span className={`code code-${tone(call.status)}`}>{call.status ?? 'ERR'}</span>
                <span className="mono">{call.method}</span>
                <span className="mono path">{call.path}</span>
                <span className="muted small">{call.ms} ms</span>
              </button>
              {open === call.id && (
                <div className="call-body">
                  {call.request !== undefined && (
                    <>
                      <p className="muted small">Request</p>
                      <pre className="json">{pretty(call.request)}</pre>
                    </>
                  )}
                  <p className="muted small">Response</p>
                  <pre className="json">{pretty(call.response)}</pre>
                </div>
              )}
            </li>
          ))}
        </ul>
      )}
    </aside>
  )
}
