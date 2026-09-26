import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { api, errorText } from '../api'
import { money, when } from '../format'
import type { AccountType, Customer, Transaction } from '../types'
import { Button, Empty, ErrorText } from './ui'
import './CustomersTab.css'

const MERCHANTS = ['Amazon', 'Uber', 'Netflix', 'Shell', 'Starbucks', 'Apple Store']

interface Props {
  customers: Customer[]
  selected: Customer | null
  onSelect: (customerId: string) => void
  onChanged: () => Promise<void>
  onDispute: (transactionId: string) => void
}

export function CustomersTab({ customers, selected, onSelect, onChanged, onDispute }: Props) {
  async function created(customerId: string) {
    await onChanged()
    onSelect(customerId)
  }

  return (
    <div className="split">
      <section className="card">
        <h2>Customers</h2>
        <NewCustomer onCreated={created} />
        {customers.length === 0 ? (
          <Empty>No customers yet. Create one to start the demo.</Empty>
        ) : (
          <ul className="list">
            {customers.map((c) => (
              <li key={c.customer_id}>
                <button
                  type="button"
                  className={c.customer_id === selected?.customer_id ? 'list-item active' : 'list-item'}
                  onClick={() => onSelect(c.customer_id)}
                >
                  <span className="list-title">{c.name}</span>
                  <span className="mono muted small">{c.customer_id}</span>
                  <span className="muted small">
                    {c.accounts.length} {c.accounts.length === 1 ? 'account' : 'accounts'} ·{' '}
                    {money(c.accounts.reduce((sum, a) => sum + Number(a.balance), 0))}
                  </span>
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      {selected ? (
        <CustomerDetail
          key={selected.customer_id}
          customer={selected}
          onChanged={onChanged}
          onDispute={onDispute}
        />
      ) : (
        <section className="card">
          <Empty>Create or select a customer to open accounts and post card payments.</Empty>
        </section>
      )}
    </div>
  )
}

function NewCustomer({ onCreated }: { onCreated: (customerId: string) => Promise<void> }) {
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
      await onCreated(data.customer_id)
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-row" onSubmit={submit}>
      <label className="field grow">
        <span>Name</span>
        <input
          id="customer-name"
          value={name}
          onChange={(e) => setName(e.target.value)}
          placeholder="Asha Rao"
          maxLength={80}
          required
        />
      </label>
      <Button type="submit" busy={busy}>
        Create customer
      </Button>
      <ErrorText error={error} />
    </form>
  )
}

interface DetailProps {
  customer: Customer
  onChanged: () => Promise<void>
  onDispute: (transactionId: string) => void
}

function CustomerDetail({ customer, onChanged, onDispute }: DetailProps) {
  const [transactions, setTransactions] = useState<Transaction[]>([])

  const loadTransactions = useCallback(async () => {
    try {
      setTransactions((await api.transactions(customer.customer_id)).data)
    } catch {
      // keep what we have; the header shows when the API is down
    }
  }, [customer.customer_id])

  useEffect(() => {
    void loadTransactions()
  }, [loadTransactions])

  async function paymentPosted() {
    await Promise.all([onChanged(), loadTransactions()])
  }

  const accountType = (id: string) =>
    customer.accounts.find((a) => a.account_id === id)?.type ?? 'account'

  return (
    <section className="card detail">
      <div>
        <h2>{customer.name}</h2>
        <p className="muted small">
          <span className="mono">{customer.customer_id}</span> · customer since{' '}
          {when(customer.created_at)}
        </p>
      </div>

      <div className="block">
        <h3>Accounts</h3>
        {customer.accounts.length === 0 ? (
          <Empty>No accounts yet. Open one below.</Empty>
        ) : (
          <ul className="accounts">
            {customer.accounts.map((a) => (
              <li key={a.account_id} className="account">
                <span className="account-type">{a.type}</span>
                <span className="mono muted small">{a.account_id}</span>
                <span className="amount">{money(a.balance)}</span>
              </li>
            ))}
          </ul>
        )}
        <OpenAccount customerId={customer.customer_id} onOpened={onChanged} />
      </div>

      <div className="block">
        <h3>Card payments</h3>
        {customer.accounts.length > 0 ? (
          <NewPayment customer={customer} onPosted={paymentPosted} />
        ) : (
          <p className="muted small">Open an account to post card payments.</p>
        )}
        {transactions.length === 0 ? (
          <Empty>No card payments yet.</Empty>
        ) : (
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>When</th>
                  <th>Merchant</th>
                  <th>Account</th>
                  <th className="num">Amount</th>
                  <th>
                    <span className="sr-only">Actions</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {transactions.map((t) => (
                  <tr key={t.transaction_id}>
                    <td className="nowrap">{when(t.created_at)}</td>
                    <td>
                      {t.merchant}
                      <div className="mono muted small">{t.transaction_id}</div>
                    </td>
                    <td className="muted">{accountType(t.account_id)}</td>
                    <td className="num">{money(t.amount)}</td>
                    <td className="actions">
                      <Button variant="secondary" size="sm" onClick={() => onDispute(t.transaction_id)}>
                        Dispute
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </section>
  )
}

function OpenAccount({ customerId, onOpened }: { customerId: string; onOpened: () => Promise<void> }) {
  const [type, setType] = useState<AccountType>('checking')
  const [balance, setBalance] = useState('2500')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await api.openAccount(customerId, type, balance)
      await onOpened()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-row" onSubmit={submit}>
      <label className="field">
        <span>Type</span>
        <select id="account-type" value={type} onChange={(e) => setType(e.target.value as AccountType)}>
          <option value="checking">Checking</option>
          <option value="savings">Savings</option>
        </select>
      </label>
      <label className="field">
        <span>Opening balance (USD)</span>
        <input
          id="opening-balance"
          type="number"
          min="0"
          step="0.01"
          value={balance}
          onChange={(e) => setBalance(e.target.value)}
          required
        />
      </label>
      <Button type="submit" busy={busy}>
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
      await api.postTransaction(customer.customer_id, accountId, merchant, amount)
      await onPosted()
    } catch (err) {
      setError(errorText(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <form className="form-row" onSubmit={submit}>
      <label className="field">
        <span>From account</span>
        <select id="payment-account" value={accountId} onChange={(e) => setAccountId(e.target.value)}>
          {customer.accounts.map((a) => (
            <option key={a.account_id} value={a.account_id}>
              {a.type} · {money(a.balance)}
            </option>
          ))}
        </select>
      </label>
      <label className="field grow">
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
            <option key={m} value={m} />
          ))}
        </datalist>
      </label>
      <label className="field">
        <span>Amount (USD)</span>
        <input
          id="payment-amount"
          type="number"
          min="0.01"
          step="0.01"
          value={amount}
          onChange={(e) => setAmount(e.target.value)}
          required
        />
      </label>
      <Button type="submit" busy={busy}>
        Post payment
      </Button>
      <ErrorText error={error} />
    </form>
  )
}
