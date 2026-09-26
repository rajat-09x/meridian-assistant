import {
  Banknote,
  CreditCard,
  Landmark,
  MessagesSquare,
  Plus,
  Receipt,
  ShieldAlert,
  Sparkles,
  UserPlus,
  Users,
  Wallet,
} from 'lucide-react'
import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { firstName, label, money, totalBalance, when } from '../format'
import { notify } from '../toast'
import type { Account, AccountType, Customer, Transaction } from '../types'
import {
  Avatar,
  Button,
  Callout,
  CopyButton,
  Empty,
  ErrorText,
  Segmented,
  StatTile,
} from './ui'
import './CustomersTab.css'

const MERCHANTS = [
  { name: 'Amazon', amount: '129.99' },
  { name: 'Uber', amount: '23.40' },
  { name: 'Netflix', amount: '15.49' },
  { name: 'Shell', amount: '58.20' },
  { name: 'Starbucks', amount: '6.75' },
  { name: 'Apple Store', amount: '999.00' },
]

const ACCOUNT_TYPES: { value: AccountType; label: string }[] = [
  { value: 'checking', label: 'Checking' },
  { value: 'savings', label: 'Savings' },
]

interface Props {
  customers: Customer[]
  selected: Customer | null
  onSelect: (customerId: string) => void
  onChanged: () => Promise<void>
  onChat: () => void
  onDispute: (transactionId?: string) => void
}

export function CustomersTab({ customers, selected, onSelect, onChanged, onChat, onDispute }: Props) {
  async function created(customerId: string) {
    await onChanged()
    onSelect(customerId)
  }

  if (customers.length === 0) return <Welcome onCreated={created} />

  return (
    <div className="customers">
      <section className="card people-card">
        <div className="card-head">
          <h2>
            Customers <span className="count">{customers.length}</span>
          </h2>
        </div>
        <NewCustomer onCreated={created} />
        <ul className="people">
          {customers.map((c) => {
            const active = c.customer_id === selected?.customer_id
            return (
              <li key={c.customer_id}>
                <button
                  type="button"
                  className={active ? 'person active' : 'person'}
                  aria-current={active || undefined}
                  onClick={() => onSelect(c.customer_id)}
                >
                  <Avatar name={c.name} />
                  <span className="person-text">
                    <span className="person-name">{c.name}</span>
                    <span className="person-id">{c.customer_id}</span>
                  </span>
                  <span className="person-meta">
                    <span className="person-balance">{money(totalBalance(c))}</span>
                    <span>
                      {c.accounts.length} {c.accounts.length === 1 ? 'account' : 'accounts'}
                    </span>
                  </span>
                </button>
              </li>
            )
          })}
        </ul>
      </section>

      {selected ? (
        <CustomerDetail
          key={selected.customer_id}
          customer={selected}
          onChanged={onChanged}
          onChat={onChat}
          onDispute={onDispute}
        />
      ) : (
        <section className="card">
          <Empty icon={Users} title="Pick a customer">
            Choose someone on the left to see their accounts and card payments.
          </Empty>
        </section>
      )}
    </div>
  )
}

function Welcome({ onCreated }: { onCreated: (customerId: string) => Promise<void> }) {
  return (
    <section className="welcome">
      <div className="welcome-hero">
        <span className="welcome-badge">
          <Sparkles size={14} aria-hidden />
          Fresh database
        </span>
        <h2>Set up your first customer</h2>
        <p>
          The demo starts with an empty SQLite file. Create a customer, give them an account and a
          card payment, then try the assistant and disputes against that data.
        </p>
        <NewCustomer onCreated={onCreated} large />
      </div>
      <ol className="welcome-steps">
        <li className="tone-accent">
          <span className="step-icon">
            <UserPlus size={19} aria-hidden />
          </span>
          <strong>Create a customer</strong>
          <span>POST /customers</span>
        </li>
        <li className="tone-violet">
          <span className="step-icon">
            <CreditCard size={19} aria-hidden />
          </span>
          <strong>Open an account and pay by card</strong>
          <span>POST /customers/{'{id}'}/accounts</span>
        </li>
        <li className="tone-orange">
          <span className="step-icon">
            <MessagesSquare size={19} aria-hidden />
          </span>
          <strong>Chat and file disputes</strong>
          <span>POST /assistant/chat · POST /disputes</span>
        </li>
      </ol>
    </section>
  )
}

interface NewCustomerProps {
  onCreated: (customerId: string) => Promise<void>
  large?: boolean
}

function NewCustomer({ onCreated, large = false }: NewCustomerProps) {
  const [name, setName] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.createCustomer(name)
      setName('')
      notify('success', `${data.name} created`, `${data.customer_id} is ready for an account.`)
      await onCreated(data.customer_id)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className={large ? 'new-customer large' : 'new-customer'} onSubmit={submit}>
      <label className="sr-only" htmlFor="customer-name">
        Customer name
      </label>
      <input
        id="customer-name"
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder={large ? 'Full name, e.g. Asha Rao' : 'New customer name'}
        maxLength={80}
        autoComplete="off"
        required
      />
      <Button type="submit" busy={busy} icon={UserPlus} size={large ? 'lg' : 'md'}>
        {large ? 'Create customer' : 'Add'}
      </Button>
      <ErrorText error={error} />
    </form>
  )
}

interface DetailProps {
  customer: Customer
  onChanged: () => Promise<void>
  onChat: () => void
  onDispute: (transactionId?: string) => void
}

function CustomerDetail({ customer, onChanged, onChat, onDispute }: DetailProps) {
  const [transactions, setTransactions] = useState<Transaction[]>([])

  const loadTransactions = useCallback(async () => {
    try {
      setTransactions((await api.transactions(customer.customer_id)).data)
    } catch {
      // keep what we have; the sidebar shows when the API is down
    }
  }, [customer.customer_id])

  useEffect(() => {
    void loadTransactions()
  }, [loadTransactions])

  async function paymentPosted() {
    await Promise.all([onChanged(), loadTransactions()])
  }

  const spent = transactions.reduce((sum, t) => sum + Number(t.amount), 0)
  const accountType = (id: string) =>
    customer.accounts.find((a) => a.account_id === id)?.type ?? 'checking'

  return (
    <div className="stack">
      <section className="card profile">
        <Avatar name={customer.name} size="xl" />
        <div className="profile-main">
          <h2>{customer.name}</h2>
          <p className="profile-meta">
            <span className="id-chip">
              <span className="mono">{customer.customer_id}</span>
              <CopyButton value={customer.customer_id} />
            </span>
            <span>Customer since {when(customer.created_at)}</span>
          </p>
        </div>
        <div className="profile-actions">
          <Button variant="secondary" icon={ShieldAlert} onClick={() => onDispute()}>
            Disputes
          </Button>
          <Button icon={MessagesSquare} onClick={onChat}>
            Chat as {firstName(customer.name)}
          </Button>
        </div>
      </section>

      <div className="stats-row">
        <StatTile
          icon={Wallet}
          tone="accent"
          label="Total balance"
          value={money(totalBalance(customer))}
          hint="across all accounts"
        />
        <StatTile
          icon={CreditCard}
          tone="violet"
          label="Accounts"
          value={customer.accounts.length}
          hint="checking and savings"
        />
        <StatTile
          icon={Receipt}
          tone="orange"
          label="Card payments"
          value={transactions.length}
          hint="latest 50 shown"
        />
        <StatTile
          icon={Banknote}
          tone="good"
          label="Spent by card"
          value={money(spent)}
          hint="taken from balances"
        />
      </div>

      <section className="card">
        <div className="card-head">
          <div>
            <h2>Accounts</h2>
            <p className="card-sub">
              The assistant reads these through the <code>get_account_balance</code> tool.
            </p>
          </div>
        </div>
        <div className="bank-cards">
          {customer.accounts.map((a) => (
            <BankCard key={a.account_id} account={a} holder={customer.name} />
          ))}
          <OpenAccount
            customerId={customer.customer_id}
            first={customer.accounts.length === 0}
            onOpened={onChanged}
          />
        </div>
      </section>

      <section className="card">
        <div className="card-head">
          <div>
            <h2>Card payments</h2>
            <p className="card-sub">
              Each payment is debited from its account. Dispute one to send it to the workers.
            </p>
          </div>
        </div>
        {customer.accounts.length > 0 ? (
          <NewPayment customer={customer} onPosted={paymentPosted} />
        ) : (
          <Callout icon={CreditCard}>
            Open an account first. Card payments are taken from an account balance.
          </Callout>
        )}
        {transactions.length === 0 ? (
          <Empty icon={Receipt} title="No card payments yet">
            Post one above, then dispute it or ask the assistant about it.
          </Empty>
        ) : (
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Merchant</th>
                  <th>Account</th>
                  <th>Date</th>
                  <th className="num">Amount</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((t) => {
                  const type = accountType(t.account_id)
                  return (
                    <tr key={t.transaction_id}>
                      <td>
                        <div className="merchant">
                          <Avatar name={t.merchant} square />
                          <div>
                            <div className="merchant-name">{t.merchant}</div>
                            <div className="mono muted small">{t.transaction_id}</div>
                          </div>
                        </div>
                      </td>
                      <td>
                        <span className={`acct-tag acct-${type}`}>{type}</span>
                      </td>
                      <td className="nowrap muted">{when(t.created_at)}</td>
                      <td className="num amount">−{money(t.amount)}</td>
                      <td className="actions">
                        <Button
                          variant="secondary"
                          size="sm"
                          icon={ShieldAlert}
                          onClick={() => onDispute(t.transaction_id)}
                        >
                          Dispute
                        </Button>
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}

function BankCard({ account, holder }: { account: Account; holder: string }) {
  return (
    <article className={`bank-card bank-card-${account.type}`}>
      <div className="bank-card-top">
        <span className="bank-card-brand">
          <Landmark size={16} aria-hidden />
          Meridian
        </span>
        <span className="bank-card-type">{account.type}</span>
      </div>
      <span className="bank-card-chip" aria-hidden />
      <div className="bank-card-balance">
        <span>Available balance</span>
        <strong>{money(account.balance)}</strong>
      </div>
      <div className="bank-card-foot">
        <span>{holder}</span>
        <span className="mono">{account.account_id}</span>
      </div>
    </article>
  )
}

interface OpenAccountProps {
  customerId: string
  first: boolean
  onOpened: () => Promise<void>
}

function OpenAccount({ customerId, first, onOpened }: OpenAccountProps) {
  const [type, setType] = useState<AccountType>('checking')
  const [balance, setBalance] = useState('2500')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.openAccount(customerId, type, balance)
      notify(
        'success',
        `${label(type)} account opened`,
        `${data.account_id} starts at ${money(data.balance)}.`,
      )
      await onOpened()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="bank-card bank-card-new" onSubmit={submit}>
      <div className="new-head">
        <span className="new-icon">
          <Plus size={18} aria-hidden />
        </span>
        <div>
          <strong>{first ? 'Open the first account' : 'Open another account'}</strong>
          <span>POST /customers/{'{id}'}/accounts</span>
        </div>
      </div>
      <Segmented name="Account type" options={ACCOUNT_TYPES} value={type} onChange={setType} />
      <label className="field">
        <span>Opening balance</span>
        <span className="affix">
          <span>$</span>
          <input
            id="opening-balance"
            type="number"
            min="0"
            step="0.01"
            value={balance}
            onChange={(e) => setBalance(e.target.value)}
            required
          />
        </span>
      </label>
      <Button type="submit" busy={busy} icon={Plus}>
        Open account
      </Button>
      <ErrorText error={error} />
    </form>
  )
}

function NewPayment({ customer, onPosted }: { customer: Customer; onPosted: () => Promise<void> }) {
  const [accountId, setAccountId] = useState(customer.accounts[0].account_id)
  const [merchant, setMerchant] = useState('Amazon')
  const [amount, setAmount] = useState('129.99')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const { data } = await api.postTransaction(customer.customer_id, accountId, merchant, amount)
      notify('success', 'Payment posted', `${data.merchant} −${money(data.amount)}, ${data.transaction_id}`)
      await onPosted()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="payment-form" onSubmit={submit}>
      <div className="payment-fields">
        <label className="field">
          <span>From account</span>
          <select id="payment-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
            {customer.accounts.map((a) => (
              <option key={a.account_id} value={a.account_id}>
                {label(a.type)} · {money(a.balance)}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span>Merchant</span>
          <input
            id="payment-merchant"
            list="merchants"
            value={merchant}
            onChange={(e) => setMerchant(e.target.value)}
            maxLength={80}
            required
          />
          <datalist id="merchants">
            {MERCHANTS.map((m) => (
              <option key={m.name} value={m.name} />
            ))}
          </datalist>
        </label>
        <label className="field">
          <span>Amount</span>
          <span className="affix">
            <span>$</span>
            <input
              id="payment-amount"
              type="number"
              min="0.01"
              step="0.01"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
              required
            />
          </span>
        </label>
        <Button type="submit" busy={busy} icon={CreditCard}>
          Post payment
        </Button>
      </div>
      <div className="chips" aria-label="Quick merchants">
        <span className="chips-label">Quick pick</span>
        {MERCHANTS.map((m) => (
          <button
            key={m.name}
            type="button"
            className={merchant === m.name && amount === m.amount ? 'chip chip-on' : 'chip'}
            onClick={() => {
              setMerchant(m.name)
              setAmount(m.amount)
            }}
          >
            {m.name} · ${m.amount}
          </button>
        ))}
      </div>
      <ErrorText error={error} />
    </form>
  )
}
