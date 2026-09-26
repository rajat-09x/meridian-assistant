import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { ApiLog } from './components/ApiLog'
import { ChatTab } from './components/ChatTab'
import { CustomersTab } from './components/CustomersTab'
import { DisputesTab } from './components/DisputesTab'
import { StatsTab } from './components/StatsTab'
import { usePolling } from './hooks'
import type { Customer } from './types'

const TABS = [
  { id: 'customers', label: 'Customers' },
  { id: 'chat', label: 'Chat' },
  { id: 'disputes', label: 'Disputes' },
  { id: 'stats', label: 'Stats' },
] as const

type Tab = (typeof TABS)[number]['id']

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

  function disputePayment(transactionId: string) {
    setDisputeTarget(transactionId)
    setTab('disputes')
  }

  return (
    <div className="shell">
      <header className="topbar">
        <div className="brand">
          <strong>Meridian Assistant</strong>
          <span>demo console</span>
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
        <span className={`health ${online === null ? '' : online ? 'up' : 'down'}`}>
          {online === null ? 'Checking API' : online ? 'API online' : 'API offline'}
        </span>
      </header>

      <nav className="tabs" aria-label="Sections">
        {TABS.map((t) => (
          <button
            key={t.id}
            type="button"
            className={tab === t.id ? 'tab active' : 'tab'}
            aria-current={tab === t.id ? 'page' : undefined}
            onClick={() => setTab(t.id)}
          >
            {t.label}
          </button>
        ))}
      </nav>

      <div className="layout">
        <main>
          {/* Tabs stay mounted so a chat or a half-filled form survives switching tabs. */}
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
        <ApiLog />
      </div>
    </div>
  )
}
