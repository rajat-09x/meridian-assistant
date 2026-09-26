import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { ChatTab } from './components/ChatTab'
import { CustomersTab } from './components/CustomersTab'
import { DisputesTab } from './components/DisputesTab'
import { StatsTab } from './components/StatsTab'
import { usePolling } from './hooks'
import type { Customer } from './types'

const PAGES = [
  {
    id: 'customers',
    label: 'Customers',
    blurb: 'Create customers, accounts and card payments. Stored in SQLite.',
  },
  {
    id: 'chat',
    label: 'Chat',
    blurb: 'POST /assistant/chat as the selected customer.',
  },
  {
    id: 'disputes',
    label: 'Disputes',
    blurb: 'POST /disputes, track each job and retry the failed ones.',
  },
  {
    id: 'stats',
    label: 'Stats',
    blurb: 'GET /stats across all customers, refreshed every 2 seconds.',
  },
] as const

type Tab = (typeof PAGES)[number]['id']

export default function App() {
  const [tab, setTab] = useState<Tab>('customers')
  const [customers, setCustomers] = useState<Customer[]>([])
  const [customerId, setCustomerId] = useState<string | null>(null)
  const [disputeTarget, setDisputeTarget] = useState<string | null>(null)
  const [online, setOnline] = useState<boolean | null>(null)

  const loadCustomers = useCallback(async () => {
    try {
      setCustomers((await api.customers()).data)
      setOnline(true)
    } catch {
      setOnline(false)
    }
  }, [])

  useEffect(() => {
    void loadCustomers()
  }, [loadCustomers])

  usePolling(() => {
    api.health().then(
      () => setOnline(true),
      () => setOnline(false),
    )
  }, 10_000)

  useEffect(() => {
    if (!customerId && customers.length > 0) setCustomerId(customers[0].customer_id)
  }, [customers, customerId])

  const clearDisputeTarget = useCallback(() => setDisputeTarget(null), [])
  const customer = customers.find((c) => c.customer_id === customerId) ?? null
  const page = PAGES.find((p) => p.id === tab) ?? PAGES[0]

  function disputePayment(transactionId: string) {
    setDisputeTarget(transactionId)
    setTab('disputes')
  }

  return (
    <div className="app">
      <aside className="sidebar">
        <p className="brand">
          Meridian
          <span>Assistant demo</span>
        </p>
        <nav className="nav" aria-label="Sections">
          {PAGES.map((p) => (
            <button
              key={p.id}
              type="button"
              className={tab === p.id ? 'nav-item active' : 'nav-item'}
              aria-current={tab === p.id ? 'page' : undefined}
              onClick={() => setTab(p.id)}
            >
              {p.label}
            </button>
          ))}
        </nav>
        <div className="sidebar-foot">
          <span className={`health ${online === null ? '' : online ? 'up' : 'down'}`}>
            {online === null ? 'Checking API' : online ? 'API online' : 'API offline'}
          </span>
          <a href="/docs" target="_blank" rel="noreferrer">
            API docs ↗
          </a>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <div className="page-title">
            <h1>{page.label}</h1>
            <p>{page.blurb}</p>
          </div>
          <label className="picker">
            <span>Customer</span>
            <select
              id="customer-picker"
              value={customerId ?? ''}
              onChange={(e) => setCustomerId(e.target.value || null)}
              disabled={customers.length === 0}
            >
              {customers.length === 0 && <option value="">No customers yet</option>}
              {customers.map((c) => (
                <option key={c.customer_id} value={c.customer_id}>
                  {c.name} ({c.customer_id})
                </option>
              ))}
            </select>
          </label>
        </header>

        <main className="content">
          {/* Pages stay mounted so a chat or a half-filled form survives switching tabs. */}
          <div hidden={tab !== 'customers'}>
            <CustomersTab
              customers={customers}
              selected={customer}
              onSelect={setCustomerId}
              onChanged={loadCustomers}
              onDispute={disputePayment}
            />
          </div>
          <div hidden={tab !== 'chat'}>
            <ChatTab customer={customer} />
          </div>
          <div hidden={tab !== 'disputes'}>
            <DisputesTab
              customer={customer}
              active={tab === 'disputes'}
              preselect={disputeTarget}
              onPreselectUsed={clearDisputeTarget}
            />
          </div>
          <div hidden={tab !== 'stats'}>
            <StatsTab active={tab === 'stats'} />
          </div>
        </main>
      </div>
    </div>
  )
}
