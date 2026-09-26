import { ChevronDown, Eraser, SquareTerminal, X } from 'lucide-react'
import { useState } from 'react'
import { apiLog } from '../api'
import { useApiLog } from '../hooks'
import { Json } from './ui'
import './ApiLog.css'

const tone = (status: number | null) =>
  status === null || status >= 500 ? 'err' : status >= 400 ? 'warn' : 'ok'

export function ApiLog({ onClose }: { onClose: () => void }) {
  const calls = useApiLog()
  const [open, setOpen] = useState<number | null>(null)

  return (
    <>
      <div className="console-backdrop" onClick={onClose} aria-hidden />
      <aside className="console" aria-label="API console">
        <header className="console-head">
          <span className="console-title">
            <SquareTerminal size={18} aria-hidden />
            API console
          </span>
          <div className="console-actions">
            {calls.length > 0 && (
              <button type="button" className="console-btn" onClick={() => apiLog.clear()}>
                <Eraser size={15} aria-hidden />
                Clear
              </button>
            )}
            <button
              type="button"
              className="console-btn console-close"
              aria-label="Close API console"
              onClick={onClose}
            >
              <X size={17} aria-hidden />
            </button>
          </div>
        </header>
        <p className="console-hint">
          Requests this page sends, newest first. Click one to see its bodies. Background polling
          is left out.
        </p>
        {calls.length === 0 ? (
          <div className="console-empty">
            <p>$ waiting for requests…</p>
            <p>Create a customer, send a chat message or file a dispute.</p>
          </div>
        ) : (
          <ul className="calls">
            {calls.map((call) => {
              const expanded = open === call.id
              return (
                <li key={call.id} className={expanded ? 'call open' : 'call'}>
                  <button
                    type="button"
                    className="call-row"
                    aria-expanded={expanded}
                    onClick={() => setOpen(expanded ? null : call.id)}
                  >
                    <span className={`method method-${call.method.toLowerCase()}`}>
                      {call.method}
                    </span>
                    <span className="call-path">{call.path}</span>
                    <span className={`status status-${tone(call.status)}`}>
                      {call.status ?? 'ERR'}
                    </span>
                    <span className="call-ms">{call.ms} ms</span>
                    <ChevronDown size={15} className="call-chevron" aria-hidden />
                  </button>
                  {expanded && (
                    <div className="call-body">
                      {call.request !== undefined && (
                        <>
                          <p className="call-label">Request body</p>
                          <Json value={call.request} />
                        </>
                      )}
                      <p className="call-label">Response</p>
                      <Json value={call.response} />
                    </div>
                  )}
                </li>
              )
            })}
          </ul>
        )}
      </aside>
    </>
  )
}
