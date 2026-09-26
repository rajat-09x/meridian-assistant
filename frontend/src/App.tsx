import {
  Activity,
  ArrowUpRight,
  BookOpen,
  Landmark,
  MessagesSquare,
  Moon,
  ShieldAlert,
  SquareTerminal,
  Sun,
  Users,
} from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { api } from './api'
import { ApiLog } from './components/ApiLog'
import { ChatTab } from './components/ChatTab'
import { CustomerSwitcher } from './components/CustomerSwitcher'
import { CustomersTab } from './components/CustomersTab'
import { DisputesTab } from './components/DisputesTab'
import { StatsTab } from './components/StatsTab'
import { Toaster } from './components/Toaster'
import { useApiLog, usePolling, useStoredState } from './hooks'
import type { Customer } from './types'

const PAGES = [
  {
    id: 'customers',
    label: 'Customers',
    icon: Users,
    blurb: 'Create customers, open accounts and post card payments. It all lands in SQLite.',
  },
  {
    id: 'chat',
    label: 'Chat',
    icon: MessagesSquare,
    blurb: 'Talk to the assistant as the selected customer and see which intent it picks.',
  },
  {
    id: 'disputes',
    label: 'Disputes',
    icon: ShieldAlert,
    blurb: 'File disputes on card payments and watch the worker pool enrich them.',
  },
  {
    id: 'stats',
    label: 'Stats',
    icon: Activity,
    blurb: 'Live numbers from GET /stats, across every customer.',
  },
] as const

type Tab = (typeof PAGES)[number]['id']
type Theme = 'light' | 'dark'

// Wide screens keep the API console docked as a third column.
const WIDE = '(min-width: 1600px)'

export default function App() {
  const [tab, setTab] = useState<Tab>('customers')
  const [customers, setCustomers] = useState<Customer[]>([])
  const [customerId, setCustomerId] = useState<string | null>(null)
  const [disputeTarget, setDisputeTarget] = useState<string | null>(null)
  const [online, setOnline] = useState<boolean | null>(null)
  const [consoleOpen, setConsoleOpen] = useState(() => window.matchMedia(WIDE).matches)
  const [theme, setTheme] = useStoredState<Theme>('meridian-theme', () => 'light')
  const calls = useApiLog()

  useEffect(() => {
    document.documentElement.dataset.theme = theme
  }, [theme])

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

  function openDisputes(transactionId?: string) {
    if (transactionId) setDisputeTarget(transactionId)
    setTab('disputes')
  }

  function newCustomer() {
    setTab('customers')
    requestAnimationFrame(() => document.getElementById('customer-name')?.focus())
  }

  return (
    <div className={consoleOpen ? 'app console-open' : 'app'}>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark">
            <Landmark size={20} aria-hidden />
          </span>
          <span className="brand-text">
            <strong>Meridian</strong>
            <small>Assistant console</small>
          </span>
        </div>

        <nav className="nav" aria-label="Sections">
          <p className="nav-label">Demo</p>
          {PAGES.map((p) => {
            const Icon = p.icon
            return (
              <button
                key={p.id}
                type="button"
                className={tab === p.id ? 'nav-item active' : 'nav-item'}
                aria-current={tab === p.id ? 'page' : undefined}
                title={p.label}
                onClick={() => setTab(p.id)}
              >
                <Icon size={19} aria-hidden />
                <span className="nav-text">{p.label}</span>
                {p.id === 'customers' && customers.length > 0 && (
                  <span className="nav-badge">{customers.length}</span>
                )}
              </button>
            )
          })}
        </nav>

        <div className="sidebar-foot">
          <span className={`health ${online === null ? '' : online ? 'up' : 'down'}`}>
            <span className="health-dot" />
            <span className="nav-text">
              {online === null ? 'Checking API' : online ? 'API online' : 'API offline'}
            </span>
          </span>
          <a className="nav-item" href="/docs" target="_blank" rel="noreferrer" title="API docs">
            <BookOpen size={19} aria-hidden />
            <span className="nav-text">API docs</span>
            <ArrowUpRight size={14} className="nav-ext" aria-hidden />
          </a>
          <button
            type="button"
            className="nav-item"
            title="Switch theme"
            onClick={() => setTheme(theme === 'dark' ? 'light' : 'dark')}
          >
            {theme === 'dark' ? <Sun size={19} aria-hidden /> : <Moon size={19} aria-hidden />}
            <span className="nav-text">{theme === 'dark' ? 'Light mode' : 'Dark mode'}</span>
          </button>
        </div>
      </aside>

      <div className="main">
        <header className="topbar">
          <span className="brand-mark topbar-brand">
            <Landmark size={17} aria-hidden />
          </span>
          <div className="page-title">
            <h1>{page.label}</h1>
            <p>{page.blurb}</p>
          </div>
          <div className="topbar-actions">
            <CustomerSwitcher
              customers={customers}
              selected={customer}
              onSelect={setCustomerId}
              onNew={newCustomer}
            />
            <button
              type="button"
              className={consoleOpen ? 'console-toggle on' : 'console-toggle'}
              aria-pressed={consoleOpen}
              title="API console"
              onClick={() => setConsoleOpen(!consoleOpen)}
            >
              <SquareTerminal size={18} aria-hidden />
              <span className="console-toggle-text">API console</span>
              {calls.length > 0 && <span className="console-toggle-count">{calls.length}</span>}
            </button>
          </div>
        </header>

        <main className="content">
          {/* Pages stay mounted so a chat or a half-filled form survives switching tabs. */}
          <div className="page" hidden={tab !== 'customers'}>
            <CustomersTab
              customers={customers}
              selected={customer}
              onSelect={setCustomerId}
              onChanged={loadCustomers}
              onChat={() => setTab('chat')}
              onDispute={openDisputes}
            />
          </div>
          <div className="page" hidden={tab !== 'chat'}>
            <ChatTab customer={customer} onSetup={() => setTab('customers')} />
          </div>
          <div className="page" hidden={tab !== 'disputes'}>
            <DisputesTab
              customer={customer}
              active={tab === 'disputes'}
              preselect={disputeTarget}
              onPreselectUsed={clearDisputeTarget}
              onSetup={() => setTab('customers')}
            />
          </div>
          <div className="page" hidden={tab !== 'stats'}>
            <StatsTab active={tab === 'stats'} />
          </div>
        </main>
      </div>

      {consoleOpen && <ApiLog onClose={() => setConsoleOpen(false)} />}
      <Toaster />
    </div>
  )
}
